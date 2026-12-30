"""Validate native per-device TRES updates without probing a cluster write."""

import re
from typing import Sequence

import click


def update_args(selectors: Sequence[str]) -> list[str]:
    """Build one explicit TRES update; leave device existence checks to Slurm."""
    values = {}
    for position, selector in enumerate(selectors):
        if position == 0 and "=" not in selector:
            selector = "TresName=" + selector
        key, sep, value = selector.partition("=")
        key = key.lower()
        if (
            not sep
            or not value.strip()
            or key
            not in {
                "tresname",
                "nodename",
                "action",
                "index",
                "uuid",
                "count",
                "reason",
            }
            or key in values
        ):
            raise click.BadParameter(f"Invalid or duplicate TRES selector: {selector}")
        values[key] = value
    if not {"tresname", "nodename", "action"} <= values.keys():
        raise click.BadParameter("TresName, NodeName, and Action are required")
    tres = values["tresname"]
    if tres.lower() in {"cpu", "mem", "memory"}:
        tres = "mem" if tres.lower() == "memory" else tres.lower()
    elif not re.fullmatch(r"gres/[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)?", tres):
        raise click.BadParameter("TresName must be cpu, mem, or gres/NAME[:TYPE]")
    if tres.split(":")[0].lower() in {"gres/mps", "gres/shard"}:
        raise click.BadParameter("Drain the backing GRES instead of shared mps/shard")
    if re.search(r"\s|=", values["nodename"]):
        raise click.BadParameter("NodeName must be a native node name or hostlist")
    action = {"drain": "Drain", "resume": "Resume", "setdrain": "SetDrain"}.get(
        values["action"].lower()
    )
    if action is None:
        raise click.BadParameter("Action must be Drain, Resume, or SetDrain")
    if action == "Resume" and "reason" in values:
        raise click.BadParameter("Resume rejects Reason")
    if action != "Resume" and "reason" not in values:
        raise click.BadParameter("Drain/SetDrain require Reason")
    selected = values.keys() & {"index", "uuid", "count"}
    if not selected or ("count" in selected and len(selected) > 1):
        raise click.BadParameter("Use Index and/or Uuid, or Count alone")
    if tres == "cpu" and selected != {"index"}:
        raise click.BadParameter("CPU updates require Index")
    if tres == "mem" and selected != {"count"}:
        raise click.BadParameter("Memory updates require Count (MiB)")
    for key in selected:
        value = values[key]
        if value.upper() == "ALL":
            if len(selected) > 1:
                raise click.BadParameter("ALL cannot be combined with another selector")
            values[key] = "ALL"
            continue
        if key == "index":
            for part in value.split(","):
                match = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", part)
                if not match or (
                    match[2] is not None and int(match[2]) < int(match[1])
                ):
                    raise click.BadParameter(
                        "Index must be nonnegative indexes/ranges or ALL"
                    )
        elif key == "uuid":
            if any(
                not part or part.upper() == "ALL" or re.search(r"\s", part)
                for part in value.split(",")
            ):
                raise click.BadParameter("Uuid must be comma-separated UUIDs or ALL")
        elif not re.fullmatch(r"[0-9]+", value):
            raise click.BadParameter("Count must be a nonnegative integer or ALL")
    args = [
        "scontrol",
        "update",
        f"TresName={tres}",
        f"NodeName={values['nodename']}",
        f"Action={action}",
    ]
    for name in ("Index", "Uuid", "Count", "Reason"):
        if name.lower() in values:
            args.append(f"{name}={values[name.lower()]}")
    return args
