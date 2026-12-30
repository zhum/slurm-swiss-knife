#!/usr/bin/env python3
"""Compare Slurm audit snapshots offline and optionally check slurm-cli coverage."""

import argparse
import json
from pathlib import Path

# Explicit associations between upstream paths and wrappers, including CLI aliases.
WRAPPED_SCONTROL = {
    "tasknode",
    "show drainedtres",
    "show topoconf",
    "getent",
    "listjobs",
    "liststeps",
    "cancel_reboot",
    "create",
    "delete",
    "hold",
    "ping",
    "reboot",
    "reboot_nodes",
    "reconfigure",
    "release",
    "requeue",
    "schedloglevel",
    "setdebug",
    "setdebugflags",
    "show assoc_mgr",
    "show bbstat",
    "show burstbuffer",
    "show config",
    "show daemons",
    "show dwstat",
    "show job",
    "show node",
    "show partition",
    "show reservation",
    "show topology",
    "suspend",
    "takeover",
    "token",
    "top",
    "update",
    "version",
    "write batch_script",
    "write config",
}
PROFILE_RECORDS = {
    "scontrol show job --json": ("jobs", "$/jobs/[]/"),
    "scontrol show nodes --json": ("nodes", "$/nodes/[]/"),
    "scontrol show partitions --details": ("partitions", "$/"),
    "scontrol show reservations --json": ("reservations", "$/reservations/[]/"),
    "sacctmgr show users --json": ("users", "$/users/[]/"),
    "sacctmgr show accounts --json": ("accounts", "$/accounts/[]/"),
    "sacctmgr show associations --json": ("associations", "$/associations/[]/"),
    "sacctmgr show qos --json": ("qos", "$/qos/[]/"),
    "sacctmgr show coordinators --json": ("coordinators", "$/coordinators/[]/"),
    "sacctmgr list event --json": ("events", "$/events/[]/"),
}


def compare(before, after):
    """Report observed drift. An unavailable probe cannot prove field removal."""
    old_commands, new_commands = before["commands"], after["commands"]
    commands = {}
    if old_commands["status"] == new_commands["status"] == "ok":
        old, new = set(old_commands["paths"]), set(new_commands["paths"])
        if old != new:
            commands = {"added": sorted(new - old), "missing": sorted(old - new)}
    else:
        commands = {"before": old_commands["status"], "after": new_commands["status"]}

    probes = {}
    for name in sorted(before["probes"].keys() | after["probes"].keys()):
        old = before["probes"].get(name, {"status": "not_collected"})
        new = after["probes"].get(name, {"status": "not_collected"})
        if old["status"] != "ok" or new["status"] != "ok":
            probes[name] = {"before": old["status"], "after": new["status"]}
            continue
        previous, current = old["fields"], new["fields"]
        changes = {}
        if current.keys() - previous.keys():
            changes["added"] = sorted(current.keys() - previous.keys())
        for path in sorted(previous.keys() - current.keys()):
            # Empty arrays and null containers leave descendants unobserved.
            parent = path.rpartition("/")[0]
            while parent and parent not in current:
                parent = parent.rpartition("/")[0]
            relative = path[len(parent) :]
            types = current.get(parent, [])
            unobserved = types == ["null"] or (
                types == ["array"] and relative.startswith("/[]")
            )
            key = "unobserved" if unobserved else "missing"
            changes.setdefault(key, []).append(path)
        changed_types = {
            path: {"before": previous[path], "after": current[path]}
            for path in sorted(previous.keys() & current.keys())
            if previous[path] != current[path]
        }
        if changed_types:
            changes["changed_types"] = changed_types
        if old.get("parser") != new.get("parser"):
            changes["parser"] = {
                "before": old.get("parser"),
                "after": new.get("parser"),
            }
        if changes:
            probes[name] = changes
    result = {"commands": commands, "probes": probes}
    inventories = {}
    for tool in sorted(
        before.get("inventories", {}).keys() | after.get("inventories", {}).keys()
    ):
        old = before.get("inventories", {}).get(tool, {"status": "not_collected"})
        new = after.get("inventories", {}).get(tool, {"status": "not_collected"})
        if old["status"] != "ok" or new["status"] != "ok":
            inventories[tool] = {"before": old["status"], "after": new["status"]}
            continue
        changes = {}
        for key in ("options", "paths"):
            previous, current = set(old[key]), set(new[key])
            if previous != current:
                changes[key] = {
                    "added": sorted(current - previous),
                    "missing": sorted(previous - current),
                }
        if changes:
            inventories[tool] = changes
    if before.get("inventories") is not None or after.get("inventories") is not None:
        result["inventories"] = inventories
    return result


def project_coverage(snapshot, profile_fields):
    """Find unclassified commands and exact-name profile field candidates."""
    commands = snapshot["commands"]
    fields = {}
    for probe, (resource, prefix) in PROFILE_RECORDS.items():
        fields_by_path = snapshot["probes"].get(probe, {}).get("fields", {})
        observed = {
            path[len(prefix) :].replace("~1", "/").replace("~0", "~")
            for path in fields_by_path
            if path.startswith(prefix) and "/" not in path[len(prefix) :]
        }
        registered = {name.casefold() for name in profile_fields.get(resource, ())}
        gaps = sorted(name for name in observed if name.casefold() not in registered)
        if gaps:
            fields[resource] = gaps
    return {
        "commands_without_mapped_wrapper": (
            sorted(set(commands["paths"]) - WRAPPED_SCONTROL)
            if commands["status"] == "ok"
            else None
        ),
        "observed_fields_without_same_name_profile_entry": fields,
    }


def load(path):
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    if snapshot["schema"] != 1:
        raise ValueError(f"{path}: unsupported snapshot schema")
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument(
        "--project-coverage",
        action="store_true",
        help="Compare against the importable slurm-cli project",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 on snapshot drift or incomplete comparisons",
    )
    args = parser.parse_args()
    if args.check and not args.baseline:
        parser.error("--check requires --baseline")
    try:
        snapshot = load(args.snapshot)
        report = {
            "tools": snapshot["tools"],
            "commands": snapshot["commands"],
            "probes": {
                name: {
                    **{key: value for key, value in probe.items() if key != "fields"},
                    "field_count": len(probe.get("fields", {})),
                }
                for name, probe in snapshot["probes"].items()
            },
        }
        report["inventories"] = snapshot.get("inventories", {})
        report["inventory_gaps"] = (
            {
                tool: info["status"]
                for tool, info in report["inventories"].items()
                if info["status"] != "ok"
            }
            if "inventories" in snapshot
            else {"all": "not_collected"}
        )
        report["collection_gaps"] = {
            name: {
                "status": probe["status"],
                "record_counts_status": (
                    "ok" if "record_counts" in probe else "not_collected"
                ),
                "empty_records": [
                    key
                    for key, count in probe.get("record_counts", {}).items()
                    if count == 0
                ],
            }
            for name, probe in snapshot["probes"].items()
            if probe["status"] != "ok"
            or any(count == 0 for count in probe.get("record_counts", {}).values())
            or (name.endswith("--json") and "record_counts" not in probe)
        }
        if args.baseline:
            baseline = load(args.baseline)
            report["baseline_tools"] = baseline["tools"]
            report["diff"] = compare(baseline, snapshot)
        if args.project_coverage:
            from slurm_cli.utils.profiles import get_resource_fields

            report["project_coverage"] = project_coverage(
                snapshot, get_resource_fields()
            )
    except ImportError as exc:
        parser.error(f"project coverage requires slurm-cli and its dependencies: {exc}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"cannot read audit snapshot: {exc}")
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(
        args.check
        and (
            any(report["diff"].values())
            or bool(report["collection_gaps"])
            or bool(report["inventory_gaps"])
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
