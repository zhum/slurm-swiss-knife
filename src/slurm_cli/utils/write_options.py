"""Validate newer native setters without converting their units or values."""

import json
import re
from typing import Sequence

import click


def validate_metadata(name: str, value: str) -> None:
    """Validate JSON and patch syntax; the server applies patches to current state."""
    if name == "kv" and value == "":
        return
    try:
        document = json.loads(value)
        compact = json.dumps(
            document, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
        if len(compact.encode("utf-8")) > 1024 * 1024:
            raise ValueError("metadata exceeds 1 MiB of compact JSON")
        if name == "kv":
            if not isinstance(document, dict):
                raise ValueError(
                    "KV requires a JSON object, or an empty value to clear"
                )
        else:
            if not isinstance(document, list):
                raise ValueError("KVPatch requires an array of JSON Patch operations")
            for operation in document:
                if not isinstance(operation, dict):
                    raise ValueError("each patch operation must be an object")
                op = operation.get("op")
                if op not in ("add", "remove", "replace", "move", "copy", "test"):
                    raise ValueError("invalid JSON Patch operation")
                for key in ("path", "from") if op in ("move", "copy") else ("path",):
                    pointer = operation.get(key)
                    if (
                        not isinstance(pointer, str)
                        or (pointer and not pointer.startswith("/"))
                        or re.search(r"~(?![01])", pointer)
                    ):
                        raise ValueError(f"{key} must be a valid JSON Pointer")
                if op in ("add", "replace", "test") and "value" not in operation:
                    raise ValueError(f"{op} requires value")
    except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
        raise click.BadParameter(f"Invalid {name}: {exc}") from exc


def validate(tool: str, options: Sequence[str]) -> set[str]:
    """Return recognized new setters after validating their complete assignments."""
    if tool == "sbatch" and "--" in options:
        options = options[: options.index("--")]
    found = set()
    for option in options:
        key, sep, value = option.partition("=")
        if tool == "sbatch" and key.startswith("--"):
            key = key[2:]
        name = key.rstrip("+-").lower()
        if (tool, name) not in {
            ("sacctmgr", "tresdecayhalflife"),
            ("scontrol", "defsegmentsize"),
            ("scontrol", "exclusive"),
            ("scontrol", "kv"),
            ("scontrol", "kvpatch"),
            ("sacctmgr", "kv"),
            ("sacctmgr", "kvpatch"),
            ("sbatch", "kv"),
        }:
            continue
        if not sep or key.endswith(("+", "-")):
            raise click.BadParameter(f"{key} requires an absolute assignment")
        if name in {"kv", "kvpatch"}:
            if tool == "sacctmgr" and name == "kvpatch":
                raise click.BadParameter(
                    "Accounting job metadata supports KV replacement/clearing, not KVPatch"
                )
            if name in found or ({"kv", "kvpatch"} - {name}) & found:
                raise click.BadParameter("Specify only one of KV or KVPatch, once")
            if name == "kvpatch" and "create" in options:
                raise click.BadParameter("KVPatch is only supported for updates")
            validate_metadata(name, value)
        elif name == "exclusive":
            if value.lower() not in {"no", "none", "node", "user", "topo"}:
                raise click.BadParameter(
                    "Exclusive must be no, none, node, user, or topo"
                )
        elif name == "defsegmentsize":
            if not re.fullmatch(r"[0-9]+", value) or not 0 <= int(value) <= 65534:
                raise click.BadParameter(
                    "DefSegmentSize must be an integer from 0 to 65534"
                )
        else:
            for entry in value.split(","):
                tres, equal, duration = entry.partition("=")
                if (
                    not equal
                    or tres.endswith(("+", "-"))
                    or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./:-]*", tres)
                    or not re.fullmatch(
                        r"-1|[0-9]+(?::[0-9]+(?::[0-9]+)?)?|[0-9]+-[0-9]+(?::[0-9]+:[0-9]+)?",
                        duration,
                    )
                ):
                    raise click.BadParameter(
                        "TresDecayHalfLife requires TRES=SECONDS or native time values; "
                        "use 0 for no decay or -1 to remove an override"
                    )
        found.add(name)
    return found
