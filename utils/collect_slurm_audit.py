#!/usr/bin/env python3
"""Collect Slurm command and field inventories using only the standard library."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from datetime import datetime, timezone

# Keep this allowlist independent of slurm-cli so the collector can run on its own.
JSON_PROBES = (
    ("scontrol", "show", "job"),
    ("scontrol", "show", "nodes"),
    ("scontrol", "show", "reservations"),
    ("scontrol", "show", "config"),
    ("sacctmgr", "show", "users"),
    ("sacctmgr", "show", "accounts"),
    ("sacctmgr", "show", "accounts", "withcoord"),
    ("sacctmgr", "show", "associations"),
    ("sacctmgr", "show", "qos"),
    ("sacctmgr", "show", "coordinators"),
    ("sacctmgr", "list", "event"),
    ("sinfo",),
    ("squeue",),
    ("sacct",),
)
TEXT_PROBES = {
    ("scontrol", "show", "partitions", "--details"): (
        r"(?:^|\s)([A-Za-z][A-Za-z0-9_]*)=",
        "string",
    ),
    ("scontrol", "show", "config"): (r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*=", "string"),
    ("sacct", "--helpformat"): (r"\b[A-Za-z][A-Za-z0-9_]*\b", "format"),
}


def probe(argv, timeout):
    """Return status and transient stdout. Stderr can contain cluster details."""
    try:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env={**os.environ, "LC_ALL": "C"},
        )
    except FileNotFoundError:
        return {"status": "not_installed"}, ""
    except subprocess.TimeoutExpired:
        return {"status": "timeout"}, ""
    except OSError:
        return {"status": "execution_failed"}, ""
    if result.returncode:
        return {"status": "command_failed", "exit_code": result.returncode}, ""
    return {"status": "ok"}, result.stdout


def command_paths(help_text):
    """Extract commands and documented show entities from scontrol's help."""
    _, header, section = help_text.partition("Valid <COMMAND> values are:")
    section, entities_heading, entities = section.partition("<ENTITY> may be")
    if not header or not entities_heading:
        return []
    rows = [line for line in section.expandtabs().splitlines() if line.strip()]
    if not rows:
        return []
    indent = min(len(line) - len(line.lstrip()) for line in rows)
    paths = set()
    previous = ""
    for line in rows:
        tokens = line.split()
        if len(line) - len(line.lstrip()) == indent:
            previous = tokens[0]
            if previous != "show":
                size = 2 if previous in {"write", "power"} else 1
                paths.add(" ".join(tokens[:size]).lower())
        elif previous == "power" and tokens[0] == "up":
            paths.add("power up")
    entities = re.split(r"\n\s*\n|\n\s*<ID>", entities, maxsplit=1)[0]
    show_paths = re.findall(r'"([A-Za-z][\w-]*)"', entities)
    if not show_paths:
        return []
    return sorted(paths | {"show " + name.lower() for name in show_paths})


def json_fields(payload):
    """Record the union of observed types at each path, across all records."""
    names = {
        dict: "object",
        list: "array",
        str: "string",
        int: "integer",
        float: "number",
        bool: "boolean",
        type(None): "null",
    }
    fields = {}

    def visit(path, value):
        fields.setdefault(path, set()).add(names[type(value)])
        if isinstance(value, dict):
            for key, item in value.items():
                segment = key.replace("~", "~0").replace("/", "~1")
                visit(path + "/" + ("~2" if segment == "[]" else segment), item)
        elif isinstance(value, list):
            for item in value:
                visit(path + "/[]", item)

    visit("$", payload)
    return {path: sorted(types) for path, types in fields.items()}


def inventory(tool, output):
    """Inventory only advertised syntax; do not execute discovered commands."""
    option_text = output.partition("Valid <COMMAND> values are:")[0]
    options = set()
    for line in option_text.splitlines():
        if line.lstrip().startswith("-"):
            options.update(
                re.findall(
                    r"(?<![\w-])--[A-Za-z][\w-]*|(?<![\w-])-[A-Za-z](?![\w-])", line
                )
            )
    paths = command_paths(output) if tool == "scontrol" else []
    if tool == "sacctmgr":
        paths = {
            " ".join(pair).lower()
            for pair in re.findall(
                r"(?m)^\s+(list|add|modify|delete|archive)\s+(\w+)\s+-", output
            )
        }
        section = output.partition("Valid <COMMAND> values are:")[2].partition(
            "<ENTITY> may be"
        )[0]
        rows = [line for line in section.expandtabs().splitlines() if line.strip()]
        if rows:
            indent = min(len(line) - len(line.lstrip()) for line in rows)
            paths.update(
                line.split()[0].lower()
                for line in rows
                if len(line) - len(line.lstrip()) == indent
            )
        paths = sorted(paths)
    return {
        "status": "ok" if options or paths else "unrecognized_help",
        "options": sorted(options),
        "paths": paths,
    }


def representative(value, limit):
    """Bound each array, preferring records with additional observed field shapes."""
    if isinstance(value, dict):
        return {key: representative(item, limit) for key, item in value.items()}
    if isinstance(value, list):
        remaining = list(value)
        selected, seen = [], set()
        while remaining and len(selected) < limit:

            def signature(record):
                return {
                    (path, kind)
                    for path, kinds in json_fields(record).items()
                    for kind in kinds
                }

            index = max(
                range(len(remaining)), key=lambda i: len(signature(remaining[i]) - seen)
            )
            item = remaining.pop(index)
            seen.update(signature(item))
            selected.append(representative(item, limit))
        return selected
    return value


def write_private(path, data):
    """Create a private capture without overwriting an earlier collection."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")


def collect(timeout, samples_dir=None, sample_limit=3):
    """Collect one snapshot, with a separate status for every failed probe."""
    if timeout <= 0 or sample_limit <= 0:
        raise ValueError("timeout and sample limit must be positive")
    if samples_dir is not None:
        samples_dir = Path(samples_dir)
        samples_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    tools = {}
    for tool in ("scontrol", "sacctmgr", "sinfo", "squeue", "sacct", "scancel", "swait", "sbatch"):
        result, output = probe((tool, "--version"), timeout)
        match = re.fullmatch(r"\s*slurm\s+([\w.+-]+)\s*", output, re.IGNORECASE)
        if match:
            tools[tool] = match[1]
        else:
            tools[tool] = (
                "unrecognized_version" if result["status"] == "ok" else result["status"]
            )
    commands, output = probe(("scontrol", "--help"), timeout)
    if commands["status"] == "ok":
        paths = command_paths(output)
        commands = (
            {"status": "ok", "paths": paths}
            if paths
            else {"status": "unrecognized_help"}
        )

    inventories = {}
    for tool in tools:
        if tool == "scontrol":
            inventories[tool] = (
                inventory(tool, output)
                if commands["status"] == "ok"
                else dict(commands)
            )
        else:
            result, help_text = probe((tool, "--help"), timeout)
            inventories[tool] = (
                inventory(tool, help_text) if result["status"] == "ok" else result
            )
    probes = {}
    for argv in JSON_PROBES:
        argv += ("--json",)
        result, output = probe(argv, timeout)
        probes[" ".join(argv)] = result
        if result["status"] != "ok":
            continue
        try:
            payload = json.loads(output)
        except ValueError:
            result["status"] = "invalid_json"
            continue
        if not isinstance(payload, dict):
            result["status"] = "unexpected_json"
            continue
        if payload.get("errors"):
            result["status"] = "slurm_reported_errors"
            continue
        meta = payload.get("meta")
        plugin = meta.get("plugin") if isinstance(meta, dict) else None
        parser = plugin.get("data_parser") if isinstance(plugin, dict) else None
        if isinstance(parser, str) and re.fullmatch(
            r"(?:data_parser/)?v\d+\.\d+\.\d+", parser
        ):
            result["parser"] = parser
        records = {
            key: value
            for key, value in payload.items()
            if key not in {"meta", "errors", "warnings"}
        }
        result["fields"] = json_fields(records)
        result["record_counts"] = {
            key: len(value) for key, value in records.items() if isinstance(value, list)
        }
        if samples_dir is not None:
            write_private(
                samples_dir / ("-".join(argv[:-1]) + ".json"),
                representative(records, sample_limit),
            )

    for argv, (pattern, kind) in TEXT_PROBES.items():
        result, output = probe(argv, timeout)
        probes[" ".join(argv)] = result
        if result["status"] == "ok":
            fields = re.findall(pattern, output, flags=re.MULTILINE)
            if fields:
                result["fields"] = {"$/" + name: [kind] for name in fields}
            else:
                result["status"] = "no_fields_observed"
    return {
        "schema": 1,
        "tools": tools,
        "commands": commands,
        "probes": probes,
        "inventories": inventories,
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=20, help="Seconds per probe")
    parser.add_argument(
        "--output", type=Path, help="Create a private snapshot file (must not exist)"
    )
    parser.add_argument(
        "--samples-dir",
        type=Path,
        help="Create a private directory containing RAW representative JSON records; "
        "review before sharing",
    )
    parser.add_argument(
        "--sample-limit",
        type=int,
        default=3,
        help="Maximum sample entries per array (default: 3)",
    )
    args = parser.parse_args()
    if args.timeout <= 0 or args.sample_limit <= 0:
        parser.error("--timeout and --sample-limit must be positive")
    if args.output and args.output.exists():
        parser.error("--output already exists; choose a new capture path")
    try:
        snapshot = collect(args.timeout, args.samples_dir, args.sample_limit)
        if args.output:
            write_private(args.output, snapshot)
        else:
            print(json.dumps(snapshot, indent=2, sort_keys=True))
    except (OSError, ValueError) as exc:
        parser.error(f"cannot collect snapshot: {exc}")


if __name__ == "__main__":
    main()
