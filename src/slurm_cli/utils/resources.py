import hashlib
import json
import os
import re
import subprocess
import sys
import time

# from enum import Enum
from typing import Any, Dict, List, Optional, Tuple, Union

from . import features
from .features import run_slurm
from .utils import cache_dir, console, write_json_atomic

SPINNER_STYLE = "dots2"
# moon, dots, simpleDots, dots2, dots12
# noise, line
SPINNER_SPEED = 1.0


class Resource:
    CACHE_TIMEOUT = 600
    # Fast-changing data gets a short timeout (unless -t/--cache-timeout is given)
    CACHE_TIMEOUTS = {"jobs": 30, "nodes": 30}
    CACHE_DIR = cache_dir()
    CACHE_FILES = {
        "nodes": f"{CACHE_DIR}slurm_cli_nodes.json",
        "partitions": f"{CACHE_DIR}slurm_cli_partitions.json",
        "jobs": f"{CACHE_DIR}slurm_cli_jobs.json",
        "users": f"{CACHE_DIR}slurm_cli_users.json",
        "qos": f"{CACHE_DIR}slurm_cli_qos.json",
        "accounts": f"{CACHE_DIR}slurm_cli_accounts.json",
        "associations": f"{CACHE_DIR}slurm_cli_associations.json",
        "reservations": f"{CACHE_DIR}slurm_cli_reservations.json",
        "coordinators": f"{CACHE_DIR}slurm_cli_coordinators.json",
        "config": f"{CACHE_DIR}slurm_cli_config.json",
    }
    CACHE_LIST_FILES = {
        "nodes": f"{CACHE_DIR}slurm_cli_nodes.list",
        "partitions": f"{CACHE_DIR}slurm_cli_partitions.list",
        "jobs": f"{CACHE_DIR}slurm_cli_jobs.list",
        "users": f"{CACHE_DIR}slurm_cli_users.list",
        "qos": f"{CACHE_DIR}slurm_cli_qos.list",
        "accounts": f"{CACHE_DIR}slurm_cli_accounts.list",
        "associations": f"{CACHE_DIR}slurm_cli_associations.list",
        "reservations": f"{CACHE_DIR}slurm_cli_reservations.list",
        "coordinators": f"{CACHE_DIR}slurm_cli_coordinators.list",
        "config": f"{CACHE_DIR}slurm_cli_config.list",
    }
    CACHE_CMD = {
        "nodes": ["scontrol", "show", "nodes", "--json"],
        "partitions": ["scontrol", "show", "partitions", "--details"],
        "jobs": ["scontrol", "show", "job", "--json"],
        "users": ["sacctmgr", "show", "users", "--json"],
        "qos": ["sacctmgr", "show", "qos", "--json"],
        "accounts": ["sacctmgr", "show", "accounts", "--json"],
        "associations": ["sacctmgr", "show", "associations", "--json"],
        "reservations": ["scontrol", "show", "reservations", "--json"],
        "coordinators": ["sacctmgr", "show", "coordinators", "--json"],
        "config": ["scontrol", "show", "config", "--json"],
    }

    @classmethod
    def cache_directory(cls, base: Optional[str] = None) -> str:
        """Use the capability-check identity to isolate cluster/client contexts."""
        identity = json.dumps(features._identity(), sort_keys=True).encode()
        context = hashlib.sha256(identity).hexdigest()[:20]
        directory = os.path.join(base or cls.CACHE_DIR, context)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        return directory

    @classmethod
    def cache_path(cls, name: str, list_file: bool = False) -> Optional[str]:
        template = (cls.CACHE_LIST_FILES if list_file else cls.CACHE_FILES).get(name)
        if template is None:
            return None
        return os.path.join(
            cls.cache_directory(os.path.dirname(template)), os.path.basename(template)
        )

    @classmethod
    def set_cache_timeout(cls, timeout: int) -> None:
        """Set the cache timeout for every resource."""
        cls.CACHE_TIMEOUT = timeout
        cls.CACHE_TIMEOUTS = {}

    @classmethod
    def guess_resource_type(
        cls, name: str, force_update: bool = False
    ) -> Tuple[str, Union[Dict[str, Any], None]]:
        """Guess the resource type from the resource name."""
        if name[:1] == "j" or re.match(r"^[0-9_]+$", name):
            return "jobs", None
        part = cls.cached_resource_list("partitions")
        if name[:4] == "part" or (part and name in part):
            return "partitions", Resource.cached_resource("partitions", force_update)
        node = cls.cached_resource_list("nodes")
        if name[:4] == "node" or (node and name in node):
            return "nodes", Resource.cached_resource("nodes", force_update)
        user = cls.cached_resource_list("users")
        if name[:4] == "user" or (user and name in user):
            return "users", Resource.cached_resource("users", force_update)
        qos = cls.cached_resource_list("qos")
        if name[:3] == "qos" or (qos and name in qos):
            return "qos", Resource.cached_resource("qos", force_update)
        account = cls.cached_resource_list("accounts")
        if name[:3] == "acc" or (account and name in account):
            return "accounts", Resource.cached_resource("accounts", force_update)
        reservation = cls.cached_resource_list("reservations")
        if name[:3] == "res" or (reservation and name in reservation):
            return "reservations", Resource.cached_resource(
                "reservations", force_update
            )
        # Check for coordinator prefix (don't fetch list yet to avoid errors)
        if name[:5] == "coord":
            return "coordinators", Resource.cached_resource(
                "coordinators", force_update
            )
        if name[:4] == "prob":
            return "problems", {}
        elif name[:4] == "stat":
            return "stats", {}
        elif name[:4] == "assoc":
            return "associations", {}
        elif name[:4] == "dump":
            return "dump", {}
        elif name[:2] == "ev":
            return "events", {}
        elif name[:3] == "lic" or name[:4] == "reso":
            return "licenses", {}
        elif name[:3] == "bad" or name[:3] == "runa":
            return "runawayjobs", {}
        elif name[:3] == "tra":
            return "transactions", {}
        elif name[:2] == "tr":
            return "tres", {}
        elif name[:2] == "ar":
            return "archive", {}

        # If name looks like a username (alphanumeric with
        # underscores/hyphens), assume it's a user - this handles cases
        # where user isn't in cached list
        if re.match(r"^[a-zA-Z][a-zA-Z0-9_-]*$", name):
            return "users", Resource.cached_resource("users", force_update)

        return "unknown", None

    @classmethod
    def update_cache(cls, name: str) -> Dict[str, Any]:
        list_data = None  # For the list file (names/IDs)
        if name == "config" and not features.supports(cls.CACHE_CMD[name]):
            text = cls.run_cmd(["scontrol", "show", "config"]) or ""
            raw_data = {
                key.strip(): value.strip()
                for line in text.splitlines()
                for key, sep, value in [line.partition("=")]
                if sep
            }
        elif name == "partitions":
            raw_data = cls.run_cmd(cls.CACHE_CMD[name])
            if raw_data:
                raw_data = cls.partitions2json(raw_data)
            else:
                raw_data = {}
                console.print("[red]Failed to fetch partitions data.[/red]")
        elif name == "reservations":
            raw_data = cls.run_cmd_json(cls.CACHE_CMD[name])
            if raw_data:
                raw_data = {hash.pop("name"): hash for hash in raw_data["reservations"]}
                list_data = list(raw_data)
            else:
                raw_data = {}
                console.print("[red]Failed to fetch reservations data.[/red]")
        elif name == "nodes":
            raw_data = cls.run_cmd_json(cls.CACHE_CMD[name])
            if raw_data:
                raw_data = {hash.pop("name"): hash for hash in raw_data["nodes"]}
                list_data = list(raw_data)
            else:
                raw_data = {}
                console.print("[red]Failed to fetch nodes data.[/red]")
        elif name == "jobs":
            raw_data = cls.run_cmd_json(cls.CACHE_CMD[name])
            if not raw_data:
                raw_data = {}
                console.print("[red]Failed to fetch jobs data.[/red]")
            # Jobs are stored as {"jobs": [...]} for jq compatibility
            # List file needs job IDs, not dict keys
            if raw_data and "jobs" in raw_data:
                list_data = [
                    str(j.get("job_id", ""))
                    for j in raw_data["jobs"]
                    if j.get("job_id")
                ]
        else:
            raw_data = cls.run_cmd_json(cls.CACHE_CMD[name])
            if raw_data and name in {"accounts", "users", "qos"}:
                records = raw_data.get(name)
                if isinstance(records, list):
                    list_data = [
                        record["name"] for record in records if record.get("name")
                    ]
        if raw_data or list_data is not None:
            write_json_atomic(cls.cache_path(name), raw_data)
            write_json_atomic(
                cls.cache_path(name, list_file=True),
                list_data if list_data is not None else list(raw_data.keys()),
            )
        else:
            console.print(f"[red]Failed to fetch {name} data.[/red]")
            raw_data = {}
        return raw_data

    @classmethod
    def cached_resource(
        cls,
        name: str,
        force_update: bool = False,
    ) -> Union[Dict[str, Any], None]:
        """Check if the resource is a cached resource."""
        file = cls.cache_path(name)
        if not file:
            return None
        features.require_resource("show", name)
        if not force_update and os.path.exists(file):
            file_mtime = os.path.getmtime(file)
            if time.time() - file_mtime < cls.CACHE_TIMEOUTS.get(
                name, cls.CACHE_TIMEOUT
            ):
                try:
                    with open(file, "r") as f:
                        # already in the final structure (name -> data)
                        return json.load(f)
                except (ValueError, OSError):
                    pass  # damaged cache file: refresh it below

        # Update cache and check again
        with console.status(
            "[bold blue]Calling slurm...",
            spinner=SPINNER_STYLE,
            spinner_style="yellow",
            speed=SPINNER_SPEED,
        ):
            data = cls.update_cache(name)
        return data

    @classmethod
    def cached_resource_list(
        cls,
        name: str,
    ) -> List[str]:
        """Check if the resource is a cached resource."""
        file = cls.cache_path(name, list_file=True)
        if not file:
            return []
        if not os.path.exists(file) or time.time() - os.path.getmtime(
            file
        ) >= cls.CACHE_TIMEOUTS.get(name, cls.CACHE_TIMEOUT):
            cls.cached_resource(name, force_update=True)
        try:
            with open(file, "r") as f:
                raw_data = json.load(f)
            return raw_data
        except (OSError, ValueError):
            return []

    @classmethod
    def run_cmd_json(cls, cmd: List[str]) -> Optional[Dict[str, Any]]:
        """Run a command and return the JSON output."""
        result = None
        try:
            result = run_slurm(
                cmd,
                check=True,
                capture_output=True,
                text=True,
            )
            if result.stdout:
                json_text = json.loads(result.stdout)
                return json_text
        except (
            subprocess.CalledProcessError,
            FileNotFoundError,
            ValueError,
        ) as e:
            console.print(f"[red]Failed to run command '{cmd}':[/red]" f" {e}")
            if result and result.stderr:
                console.print(result.stderr)
            if result and result.stdout:
                console.print(result.stdout)
            sys.exit(1)
        return None

    @classmethod
    def run_cmd(cls, cmd: Union[str, List[str]]) -> Union[str, None]:
        """Run a command and return the output."""
        result = None
        if not isinstance(cmd, List):
            # cmd = " ".join(cmd)
            cmd = [cmd]
        try:
            result = run_slurm(
                cmd,
                check=True,
                capture_output=True,
                text=True,
            )
            return result.stdout
        except subprocess.CalledProcessError as e:
            console.print(f"[red]Failed to run command '{cmd}':[/red]" f" {e}")
            if result and result.stderr:
                console.print(result.stderr)
            if result and result.stdout:
                console.print(result.stdout)
        return None

    @classmethod
    def partitions2json(cls, output: str) -> dict:
        """Convert partitions to JSON.

        Partition data is multi-line format:
        PartitionName=xxx
           Key1=Value1 Key2=Value2
           Key3=Value3
        (empty line)
        """
        partitions = {}
        current_partition = None
        current_data = {}

        for line in output.splitlines():
            line = line.strip()

            # Empty line marks end of a partition block
            if not line:
                if current_partition:
                    partitions[current_partition] = current_data
                    current_partition = None
                    current_data = {}
                continue

            # Extract JSON before splitting fields: its strings can contain spaces and '='.
            metadata = {}
            match = re.search(r"(?:^|\s)KV=", line)
            if match and line[match.end() :].startswith("{"):
                try:
                    document, end = json.JSONDecoder().raw_decode(line[match.end() :])
                    metadata["kv"] = document
                    line = line[: match.start()] + " " + line[match.end() + end :]
                except ValueError:
                    pass
            # Parse key=value pairs from the line
            for pair in line.split():
                if "=" in pair:
                    key, value = pair.split("=", 1)

                    # Check if this starts a new partition
                    if key == "PartitionName":
                        # Save previous partition if any
                        if current_partition:
                            partitions[current_partition] = current_data
                        current_partition = value
                        current_data = {}
                    else:
                        current_data[key] = value
            current_data.update(metadata)

        # Don't forget the last partition
        if current_partition:
            partitions[current_partition] = current_data

        return partitions
