"""Persist read-only Slurm capability checks for the current client/cluster context."""

import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
from contextlib import ExitStack
from typing import Any, Dict, List, Optional, Sequence, Tuple

import click

from .utils import cache_dir, console, write_json_atomic
from .write_options import validate as validate_write_options

TOOLS = (
    "scontrol",
    "sacctmgr",
    "squeue",
    "sinfo",
    "scancel",
    "sacct",
    "swait",
    "sbatch",
)
JSON_READS = {
    ("scontrol", "show", "job"): "jobs",
    ("scontrol", "show", "nodes"): "nodes",
    ("scontrol", "show", "partitions"): "partitions",
    ("scontrol", "show", "reservation"): "reservations",
    ("scontrol", "show", "config"): "slurm_conf",
    ("sacctmgr", "show", "accounts"): "accounts",
    ("sacctmgr", "show", "associations"): "associations",
    ("sacctmgr", "show", "users"): "users",
    ("sacctmgr", "show", "qos"): "qos",
    ("sacctmgr", "show", "coordinators"): "coordinators",
    ("sacctmgr", "list", "event"): "events",
    ("squeue",): "jobs",
    ("sinfo",): "sinfo",
}
_memory: Dict[str, Dict[str, Any]] = {}
_ENTITIES = {
    "accounts": "account",
    "associations": "association",
    "clusters": "cluster",
    "coordinators": "coordinator",
    "events": "event",
    "jobs": "job",
    "nodes": "node",
    "partitions": "partition",
    "reservations": "reservation",
    "resources": "resource",
    "steps": "step",
    "transactions": "transaction",
    "users": "user",
    "wckeys": "wckey",
}
# Values are skipped when locating the command after global options.
_VALUE_FLAGS = {
    "scontrol": {"-M", "--cluster", "--clusters", "-u", "--uid"},
    "sacctmgr": set(),
    "squeue": {
        "-M",
        "--clusters",
        "-u",
        "--user",
        "-o",
        "--format",
        "-O",
        "--Format",
        "-t",
        "--states",
        "-p",
        "--partition",
        "-A",
        "--account",
        "-n",
        "--name",
        "-w",
        "--nodelist",
        "-R",
        "--reservation",
    },
}


class UnsupportedFeature(click.ClickException):
    """A failed capability check must not become an empty filter result."""


def _fingerprint(path: Optional[str]) -> List[Any]:
    if path is None:
        return [None]
    try:
        stat = os.stat(path)
        return [os.path.realpath(path), stat.st_mtime_ns, stat.st_size, stat.st_ino]
    except OSError:
        return [path]


def _identity() -> Dict[str, Any]:
    return {
        "host": socket.gethostname(),
        "clients": {tool: _fingerprint(shutil.which(tool)) for tool in TOOLS},
        "environment": {
            key: os.environ.get(key, "")
            for key in (
                "SLURM_CONF",
                "SLURM_CONF_SERVER",
                "SLURM_CLUSTERS",
                "SLURM_CLUSTER_NAME",
                "SLURM_DB_CONF",
                "SLURM_FEDERATION",
                "SLURM_BITSTR_LEN",
            )
        },
        "config": _fingerprint(os.environ.get("SLURM_CONF", "/etc/slurm/slurm.conf")),
    }


def _path(tool: str, words: Sequence[str]) -> str:
    words = [word.lower() for word in words]
    if not words:
        return ""
    if tool == "sacctmgr":
        words[0] = {"show": "list", "create": "add", "remove": "delete"}.get(
            words[0], words[0]
        )
    size = (
        2 if words[0] in {"show", "list", "write", "power", "archive", "clear"} else 1
    )
    if tool == "sacctmgr" and words[0] in {"add", "modify", "delete"}:
        size = 2
    if len(words) > 1:
        words[1] = _ENTITIES.get(words[1], words[1])
    return " ".join(words[:size])


def _arguments(argv: Sequence[str]) -> Tuple[str, str, List[str]]:
    tool = os.path.basename(argv[0])
    words: List[str] = []
    options: List[str] = []
    skip = False
    for token in argv[1:]:
        if skip:
            skip = False
            continue
        if token == "--":
            if tool == "sbatch":
                break
            continue
        # Signed debug flags are command arguments, not getopt options.
        if token.startswith("-") and not (words and words[0] == "setdebugflags"):
            flag = token.split("=", 1)[0]
            options.append(flag)
            skip = flag in _VALUE_FLAGS.get(tool, set()) and "=" not in token
        else:
            words.append(token)
    path = _path(tool, words) if tool in {"scontrol", "sacctmgr"} else ""
    return tool, path, options


def _parse_help(tool: str, text: str) -> Tuple[List[str], List[str]]:
    option_section = text.partition("Valid <COMMAND> values are:")[0]
    options = set()
    for line in option_section.splitlines():
        if line.lstrip().startswith("-"):
            options.update(
                re.findall(
                    r"(?<![\w-])--[A-Za-z][\w-]*|(?<![\w-])-[A-Za-z](?![\w-])", line
                )
            )
    if tool not in {"scontrol", "sacctmgr"}:
        return [], sorted(options)
    _, header, section = text.partition("Valid <COMMAND> values are:")
    section, entity_header, entities = section.partition("<ENTITY> may be")
    if not header or not entity_header:
        return [], sorted(options)
    rows = [line for line in section.expandtabs().splitlines() if line.strip()]
    if not rows:
        return [], sorted(options)
    indent = min(len(line) - len(line.lstrip()) for line in rows)
    commands = set()
    previous = ""
    for line in rows:
        tokens = line.split()
        if len(line) - len(line.lstrip()) == indent:
            previous = tokens[0]
            size = 2 if previous in {"write", "power", "clear"} else 1
            commands.add(_path(tool, tokens[:size]))
        elif previous == "power" and tokens[0] == "up":
            commands.add("power up")
    entity_text = re.split(r"\n\s*\n|\n\s*<ID>", entities, maxsplit=1)[0]
    names = re.findall(r'"([A-Za-z][\w-]*)"', entity_text)
    show = "list" if tool == "sacctmgr" else "show"
    commands.update(_path(tool, [show, name]) for name in names)
    if tool == "sacctmgr":
        for verb, entity in re.findall(
            r"(?m)^\s+(list|add|modify|delete|archive)\s+(\w+)\s+-", entities
        ):
            commands.add(_path(tool, [verb, entity]))
    return sorted(commands), sorted(options)


def _trace_command(argv: Sequence[str], label: str = "Slurm") -> None:
    ctx = click.get_current_context(silent=True)
    if ctx is not None and ctx.find_root().params.get("inspect_commands"):
        click.echo(f"{label}: {shlex.join(argv)}", err=True)


def preview_slurm(argv: Sequence[str]) -> None:
    """Show a native command without executing it."""
    if not supports(argv):
        raise UnsupportedFeature(
            "This Slurm command or option is unsupported or unchecked. "
            "Run slurm-cli recheck-features."
        )
    ctx = click.get_current_context(silent=True)
    inspect = ctx is not None and ctx.find_root().params.get("inspect_commands")
    label = "Slurm" if inspect else "DRY RUN"
    click.echo(f"{label}: {shlex.join(argv)}", err=bool(inspect))


def preview_feature_checks(inspect: bool) -> None:
    """List the discovery plan without probing or reading the capability cache."""
    label = "Slurm probe" if inspect else "DRY RUN"
    for tool in TOOLS:
        click.echo(f"{label}: {tool} --help", err=inspect)
        click.echo(f"{label} (conditional): {tool} --version", err=inspect)

    followups = [
        *([*argv, "--json"] for argv in JSON_READS),
        ["sacct", "--helpformat"],
        ["squeue", "--only-job-state", "-h", "-o", "%i"],
    ]
    for argv in followups:
        click.echo(f"{label} (conditional): {shlex.join(argv)}", err=inspect)


def _probe(argv: Sequence[str]) -> Tuple[str, str]:
    _trace_command(argv, "Slurm probe")
    try:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
            env={**os.environ, "LC_ALL": "C"},
        )
    except FileNotFoundError:
        return "not_installed", ""
    except subprocess.TimeoutExpired:
        return "timeout", ""
    except OSError:
        return "execution_failed", ""
    return ("ok", result.stdout) if result.returncode == 0 else ("command_failed", "")


def _supports(report: Dict[str, Any], argv: Sequence[str]) -> bool:
    tool, path, options = _arguments(argv)
    if tool not in TOOLS:
        return True
    info = report["tools"].get(tool, {})
    if info.get("status") != "ok":
        return False
    if tool in {"scontrol", "sacctmgr"} and path not in info["commands"]:
        return False
    if any(option not in info["options"] for option in options):
        return False
    if any(info["checks"].get(option, "ok") != "ok" for option in options):
        return False
    if (
        tool == "sacctmgr"
        and path == "load"
        and any(token.lower() == "declarative" for token in argv[1:])
    ):
        # Generic client help advertises load but omits its declarative mode.
        version = re.fullmatch(
            r"([0-9]+)\.([0-9]+)(?:[.\w+-]*)", info.get("version") or ""
        )
        if not version or (int(version[1]), int(version[2])) < (26, 11):
            return False
        if any(token.lower().split("=", 1)[0] == "clean" for token in argv[1:]):
            return False
    # Step targets and --follow were introduced together in Slurm 26.11.
    if tool == "swait" and any(
        not token.startswith("-") and "." in token for token in argv[1:]
    ):
        if "--follow" not in info["options"]:
            return False
    if "--json" in options and path in info["json"]:
        return bool(info["json"][path] == "ok")
    return True


def _collect() -> Dict[str, Any]:
    report: Dict[str, Any] = {"schema": 1, "tools": {}}
    for tool in TOOLS:
        status, help_text = _probe([tool, "--help"])
        commands, options = _parse_help(tool, help_text)
        if status == "ok" and (
            not options or (tool in {"scontrol", "sacctmgr"} and not commands)
        ):
            status = "unrecognized_help"
        info: Dict[str, Any] = {
            "status": status,
            "commands": commands,
            "options": options,
            "json": {},
            "checks": {},
            "version": None,
        }
        report["tools"][tool] = info
        if status == "ok":
            _, version = _probe([tool, "--version"])
            match = re.fullmatch(r"\s*slurm\s+([\w.+-]+)\s*", version, re.IGNORECASE)
            info["version"] = match[1] if match else None
    for argv, key in JSON_READS.items():
        if not _supports(report, [*argv, "--json"]):
            continue
        status, output = _probe([*argv, "--json"])
        if status == "ok":
            try:
                data = json.loads(output)
                if not isinstance(data, dict) or data.get("errors"):
                    status = "slurm_reported_errors"
                elif key not in data or not isinstance(data[key], (list, dict)):
                    status = "unexpected_json"
            except ValueError:
                status = "invalid_json"
        report["tools"][argv[0]]["json"][_path(argv[0], argv[1:])] = status
    sacct = report["tools"]["sacct"]
    sacct["fields"] = []
    sacct["fields_status"] = "unsupported"
    if _supports(report, ["sacct", "--helpformat"]):
        status, output = _probe(["sacct", "--helpformat"])
        fields = sorted(set(output.split()))
        if status == "ok" and (
            "JobID" not in fields
            or not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) for name in fields)
        ):
            status = "unrecognized_fields"
        sacct["fields_status"] = status
        sacct["fields"] = fields if status == "ok" else []
    fast = ["squeue", "--only-job-state", "-h", "-o", "%i"]
    if _supports(report, fast):
        status, _ = _probe(fast)
        report["tools"]["squeue"]["checks"]["--only-job-state"] = status
    return report


def _valid(report: Any) -> bool:
    if (
        not isinstance(report, dict)
        or report.get("schema") != 1
        or not isinstance(report.get("tools"), dict)
    ):
        return False
    for tool in TOOLS:
        info = report["tools"].get(tool)
        if not isinstance(info, dict) or not isinstance(info.get("status"), str):
            return False
        for key in ("commands", "options"):
            if not isinstance(info.get(key), list) or not all(
                isinstance(v, str) for v in info[key]
            ):
                return False
        for key in ("json", "checks"):
            if not isinstance(info.get(key), dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in info[key].items()
            ):
                return False
    sacct = report["tools"]["sacct"]
    return (
        isinstance(sacct.get("fields_status"), str)
        and isinstance(sacct.get("fields"), list)
        and all(
            isinstance(v, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", v)
            for v in sacct["fields"]
        )
    )


def get_features(refresh: bool = False) -> Dict[str, Any]:
    """Check once per environment; persist only feature names and probe status."""
    identity = _identity()
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:20]
    filename = os.path.join(cache_dir(), f"slurm_cli_features-{key}.json")
    if not refresh and filename in _memory:
        return _memory[filename]
    with ExitStack() as stack:
        try:
            lock = stack.enter_context(
                os.fdopen(
                    os.open(filename + ".lock", os.O_CREAT | os.O_RDWR, 0o600), "a"
                )
            )
            fcntl.flock(lock, fcntl.LOCK_EX)
        except OSError:
            pass
        if not refresh:
            try:
                with open(filename) as stream:
                    saved: Dict[str, Any] = json.load(stream)
                if _valid(saved) and saved.get("identity") == identity:
                    _memory[filename] = saved
                    return saved
            except (OSError, ValueError):
                pass
        report = _collect()
        report["identity"] = identity
        _memory[filename] = report
        try:
            write_json_atomic(filename, report)
        except OSError as exc:
            console.print(f"[yellow]Cannot save Slurm feature check: {exc}[/yellow]")
        return report


def supports(argv: Sequence[str]) -> bool:
    """Whether an advertised command and its flags passed the saved checks."""
    if os.path.basename(argv[0]) not in TOOLS:
        return True
    return _supports(get_features(), argv)


def command_supported(name: str) -> bool:
    """Keep local commands available even when Slurm clients are absent."""
    if name == "sbatch":
        return supports(["sbatch"])
    if name == "load":
        return supports(["sacctmgr", "load"])
    if name in {"sacct", "swait"}:
        return supports([name])
    commands = {
        "write-config": ["write", "config"],
        "batch-script": ["write", "batch_script"],
        "cancel-reboot": ["cancel_reboot"],
        "drain": ["update"],
        "undrain": ["update"],
        "bbstat": ["show", "bbstat"],
        "burstbuffer": ["show", "burstbuffer"],
        "daemons": ["show", "daemons"],
        "dwstat": ["show", "dwstat"],
        "topology": ["show", "topology"],
        "drainedtres": ["show", "drainedtres"],
        "topoconf": ["show", "topoconf"],
        "assoc_mgr": ["show", "assoc_mgr"],
    }
    if name in commands:
        return supports(["scontrol", *commands[name]])
    if name in {
        "getent",
        "listjobs",
        "liststeps",
        "tasknode",
        "hold",
        "release",
        "requeue",
        "suspend",
        "top",
        "ping",
        "takeover",
        "reconfigure",
        "schedloglevel",
        "setdebug",
        "setdebugflags",
        "reboot",
        "token",
    }:
        return supports(["scontrol", name])
    if name == "pstats":
        return all(
            supports(argv)
            for argv in (
                ["scontrol", "show", "nodes", "--json"],
                ["scontrol", "show", "job", "--json"],
                ["scontrol", "show", "partitions", "--details"],
            )
        )
    return True


def supports_tres_update() -> bool:
    """Require the advertised update and drained-device inspection commands."""
    return supports(["scontrol", "update"]) and supports(
        ["scontrol", "show", "drainedtres"]
    )


def require_resource(action: str, resource: str) -> None:
    """Disable known resource operations before cache reads or dry-run output."""
    if action == "update" and resource == "tres":
        if not supports_tres_update():
            raise UnsupportedFeature(
                "TRES updates are unsupported or unchecked. "
                "Run slurm-cli recheck-features."
            )
        return
    control = {
        "nodes": "node",
        "jobs": "job",
        "partitions": "partition",
        "reservations": "reservation",
        "config": "config",
        "licenses": "licenses",
    }
    accounting = {
        "accounts": "account",
        "associations": "association",
        "users": "user",
        "qos": "qos",
        "coordinators": "coordinator",
        "events": "event",
        "runawayjobs": "runawayjobs",
        "transactions": "transaction",
        "tres": "tres",
        "problems": "problem",
        "bads": "runawayjobs",
    }
    argv = []
    if resource in control:
        if resource == "config":
            argv = (
                ["scontrol", "show", "config"]
                if action == "show"
                else ["scontrol", "reconfigure"]
            )
        elif action == "show":
            argv = ["scontrol", "show", control[resource]]
            if resource != "licenses":
                argv.append("--details" if resource == "partitions" else "--json")
        else:
            argv = ["scontrol", action]
    elif resource in accounting:
        entity = accounting[resource]
        if action == "show":
            if resource == "coordinators":
                entity = "account"
            argv = ["sacctmgr", "show", entity]
            if resource not in {
                "events",
                "runawayjobs",
                "transactions",
                "tres",
                "problems",
                "bads",
            }:
                argv.append("--json")
        else:
            if resource == "associations" and action in {"create", "update"}:
                entity = "user"
            argv = ["sacctmgr", "modify" if action == "update" else action, entity]
    if argv and not supports(argv):
        raise UnsupportedFeature(
            f"Slurm operation '{action} {resource}' is unsupported or unchecked. "
            "Run slurm-cli recheck-features."
        )


def parameter_supported(tool: str) -> bool:
    """These setters were introduced in 26.11; generic help omits their specs."""
    version = get_features()["tools"].get(tool, {}).get("version")
    match = re.fullmatch(r"([0-9]+)\.([0-9]+)(?:[.\w+-]*)", version or "")
    return bool(match and (int(match[1]), int(match[2])) >= (26, 11))


def require_write_options(tool: str, options: Sequence[str]) -> None:
    """Guard the newer setters for native calls and CLI previews alike."""
    parameters = validate_write_options(tool, options)
    if parameters and tool != "sbatch" and not parameter_supported(tool):
        raise UnsupportedFeature(
            f"{', '.join(sorted(parameters))} requires a detected Slurm 26.11+ client. "
            "Run slurm-cli recheck-features after upgrading."
        )


def run_slurm(argv: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Keep unsupported commands/options from reaching a Slurm client."""
    if not supports(argv):
        tool, path, options = _arguments(argv)
        feature = " ".join([tool, path, *options]).strip()
        message = (
            f"Unsupported or unchecked Slurm feature: {feature}. "
            "Run slurm-cli recheck-features."
        )
        raise UnsupportedFeature(message)
    tool, path, _ = _arguments(argv)
    if tool == "sbatch" or path.split(" ")[0] in {"add", "modify", "create", "update"}:
        require_write_options(tool, argv[1:])
    _trace_command(argv)
    try:
        return subprocess.run(argv, **kwargs)
    except (subprocess.CalledProcessError, OSError) as exc:
        write = (
            tool in {"scancel", "sbatch"}
            or (
                tool == "sacctmgr"
                and path.split(" ")[0]
                in {
                    "add",
                    "modify",
                    "delete",
                    "load",
                    "archive",
                    "reconfigure",
                    "shutdown",
                    "clear",
                }
            )
            or (
                tool == "scontrol"
                and path
                in {
                    "create",
                    "update",
                    "delete",
                    "hold",
                    "uhold",
                    "release",
                    "requeue",
                    "requeuehold",
                    "suspend",
                    "resume",
                    "reboot",
                    "cancel_reboot",
                    "reconfigure",
                    "takeover",
                    "shutdown",
                    "setdebug",
                    "setdebugflags",
                    "schedloglevel",
                    "fsdampeningfactor",
                    "top",
                    "power up",
                    "power down",
                }
            )
        )
        if write:
            message = (
                f"{tool} not found"
                if isinstance(exc, FileNotFoundError)
                else (getattr(exc, "stderr", None) or str(exc)).strip()
            )
            raise click.ClickException(message) from exc
        raise
