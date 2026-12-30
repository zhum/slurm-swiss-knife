"""Utilities for managing Slurm jobs."""

import csv
import json
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from rich.box import SIMPLE_HEAVY
from rich.markup import escape
from rich.table import Table

from .base_resource import BaseSlurmResource
from .features import (
    parameter_supported,
    preview_slurm,
    require_write_options,
    run_slurm,
    supports,
)
from .profiles import (
    format_rows,
    format_with_template,
    get_profile_config,
    header_kwargs,
    sort_data,
)
from .utils import console

# squeue's short state codes
_STATE_CODES = {
    "PD": "pending", "R": "running", "CG": "completing", "CD": "completed",
    "CA": "cancelled", "F": "failed", "TO": "timeout", "NF": "node_fail",
    "S": "suspended", "PR": "preempted", "OOM": "out_of_memory",
    "DL": "deadline", "BF": "boot_fail", "RQ": "requeued", "RH": "requeue_hold",
    "CF": "configuring", "ST": "stopped", "SE": "special_exit",
}  # fmt: skip


def _format_timestamp(epoch: int, default: str = "-") -> str:
    """Format Unix timestamp as YYYY-MM-DDTHH:MM:SS."""
    if not epoch or epoch <= 0:
        return default
    try:
        dt = datetime.fromtimestamp(epoch)
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    except (ValueError, OSError):
        return default


def _format_duration(minutes: int) -> str:
    """Format duration in minutes as DDD-HH:MM:SS (leading zeros ignored)."""
    if not minutes or minutes <= 0:
        return ""
    hours, mins = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}-{hours:02d}:{mins:02d}:00"
    elif hours:
        return f"{hours}:{mins:02d}:00"
    else:
        return f"{mins}:00"


class Job(BaseSlurmResource):
    """Slurm job resource handler."""

    # Job states for filtering (in Slurm order)
    JOB_STATES = [
        "pending",
        "running",
        "cancelled",
        "completing",
        "completed",
        "boot_fail",
        "configuring",
        "deadline",
        "failed",
        "node_fail",
        "out_of_memory",
        "preempted",
        "resv_del_hold",
        "requeue_fed",
        "requeue_hold",
        "requeued",
        "resizing",
        "revoked",
        "signaling",
        "special_exit",
        "stage_out",
        "stopped",
        "suspended",
        "timeout",
    ]

    # Default columns for table output
    DEFAULT_COLUMNS = [
        "job_id",
        "user_name",
        "partition",
        "job_state",
        "start_time",
        "endlimit",
        "node_count",
        "gres",
        "reason",
    ]

    # All available columns
    ALL_COLUMNS = [
        "job_id",
        "name",
        "user_name",
        "account",
        "partition",
        "job_state",
        "time_limit",
        "endlimit",
        "node_count",
        "nodes",
        "cpus",
        "gres",
        "submit_time",
        "start_time",
        "end_time",
        "priority",
        "reason",
        "command",
        "working_directory",
        "standard_output",
        "standard_error",
    ]

    # Default styles for table columns
    DEFAULT_STYLES = {
        "job_id": "cyan bold",
        "name": "white",
        "user_name": "blue",
        "account": "magenta",
        "partition": "green",
        "job_state": "yellow",
        "time_limit": "dim",
        "endlimit": "dim",
        "node_count": "cyan",
        "nodes": "dim",
        "cpus": "yellow",
        "gres": "magenta",
        "submit_time": "dim",
        "start_time": "green",
        "end_time": "red",
        "priority": "magenta",
        "reason": "white",
        "command": "dim",
        "working_directory": "dim",
        "standard_output": "dim",
        "standard_error": "dim",
    }

    # Filter options
    JOB_FILTER_OPTIONS = [
        "job_id",
        "user",
        "account",
        "partition",
        "state",
        "name",
        "nodes",
        "reservation",
        "auser",
        "aaccount",
    ]

    # Update options by type (from scontrol update job)
    JOB_UPDATE_OPTIONS = {
        # Yes/No options
        "yesno": [
            "contiguous",
            "oversubscribe",
            "reboot",
            "shared",
        ],
        # 0/1 options
        "binary": [
            "requeue",
        ],
        # Count/number options
        "count": [
            "arraytaskthrottle",
            "corespec",
            "cpuspertask",
            "mincpusnode",
            "minmemorycpu",
            "minmemorynode",
            "mintmpdisknode",
            "nice",
            "numcpus",
            "numnodes",
            "numtasks",
            "priority",
            "reqcores",
            "reqnodes",
            "reqprocs",
            "reqsockets",
            "reqthreads",
            "sitefactor",
            "switches",
            "taskspernode",
            "threadspec",
        ],
        # Time spec options
        "time": [
            "deadline",
            "delayboot",
            "eligibletime",
            "endtime",
            "starttime",
            "timelimit",
            "timemin",
        ],
        # Node list options
        "nodes": [
            "excnodelist",
            "nodelist",
            "reqnodelist",
        ],
        # Partition (special - use cache)
        "partition": [
            "partition",
        ],
        # QOS (special - use cache)
        "qos": [
            "qos",
        ],
        # Account (special - use cache)
        "account": [
            "account",
        ],
        # Reservation (special - use cache)
        "reservation": [
            "reservationname",
        ],
        # User (special - use cache)
        "user": [
            "mailuser",
            "userid",
        ],
        # String/text options
        "string": [
            "admincomment",
            "burstbuffer",
            "clusters",
            "clusterfeatures",
            "comment",
            "dependency",
            "extra",
            "features",
            "gres",
            "jobname",
            "licenses",
            "mailtype",
            "name",
            "prefer",
            "stderr",
            "stdin",
            "stdout",
            "wckey",
            "workdir",
        ],
        # No-value options (flags)
        "flag": [
            "resetaccruetime",
        ],
    }

    # Mail types for MailType option
    MAIL_TYPES = [
        "NONE",
        "BEGIN",
        "END",
        "FAIL",
        "REQUEUE",
        "ALL",
        "INVALID_DEPEND",
        "STAGE_OUT",
        "TIME_LIMIT",
        "TIME_LIMIT_90",
        "TIME_LIMIT_80",
        "TIME_LIMIT_50",
        "ARRAY_TASKS",
    ]

    # Dependency types for Dependency option
    DEPENDENCY_TYPES = [
        "after:",
        "afterany:",
        "afternotok:",
        "afterok:",
        "singleton",
    ]

    def __init__(self, job_id: Union[str, None] = None, **kwargs: Any):
        self.job_id = job_id
        self.kwargs = kwargs

    @classmethod
    def get_profile_fields(cls) -> dict:
        """Return field names and descriptions for profile templates."""
        return {
            "kv": "JSON metadata",
            "job_id": "Job ID",
            "name": "Job name",
            "user_name": "Username",
            "account": "Account name",
            "partition": "Partition",
            "job_state": "Job state",
            "time_limit": "Time limit",
            "endlimit": "End time if known, otherwise time limit",
            "node_count": "Number of nodes",
            "nodes": "Node list",
            "cpus": "Number of CPUs",
            "gres": "Generic resources (GPUs, etc.)",
            "submit_time": "Submit time",
            "start_time": "Start time",
            "end_time": "End time",
            "priority": "Priority",
            "reason": "Reason/Comment",
            "command": "Command",
            "working_directory": "Working directory",
            "standard_output": "Standard output file",
            "standard_error": "Standard error file",
        }

    @classmethod
    def _fetch_jobs(cls, force_update: bool = False) -> List[Dict[str, Any]]:
        """Fetch jobs from scontrol (with caching for autocomplete)."""
        from .resources import Resource

        try:
            # Use cached_resource to enable autocomplete caching
            data = Resource.cached_resource("jobs", force_update)
            if data:
                return data.get("jobs", [])
            return []
        except Exception as e:
            console.print(f"[red]Failed to fetch jobs: {e}[/red]")
            return []

    @classmethod
    def _normalize_job(cls, job: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize job data for display."""

        # Handle nested structures
        def get_value(obj, key, default=None):
            val = obj.get(key, default)
            if isinstance(val, dict):
                if "number" in val:
                    return val.get("number", default)
                if "set" in val and not val.get("set", False):
                    return default
                return str(val)
            if isinstance(val, list):
                return ",".join(str(v) for v in val)
            return val if val else default

        # Get time limit from nested structure
        time_limit = job.get("time_limit", {})
        if isinstance(time_limit, dict):
            time_limit_val = time_limit.get("number", 0)
            if time_limit.get("infinite"):
                time_limit_str = "UNLIMITED"
            else:
                time_limit_str = _format_duration(time_limit_val)
        else:
            time_limit_str = _format_duration(time_limit) if time_limit else ""

        # Get node count
        node_count = get_value(job, "node_count", 0)
        if isinstance(node_count, dict):
            node_count = node_count.get("number", 0)

        # Get CPUs
        cpus = get_value(job, "cpus", 0)
        if isinstance(cpus, dict):
            cpus = cpus.get("number", 0)

        # Get job state - can be list or string
        job_state = job.get("job_state", "")
        if isinstance(job_state, list):
            job_state = ",".join(job_state)

        # Compute end_time and endlimit
        end_time_data = job.get("end_time", {})
        if isinstance(end_time_data, dict):
            end_time_set = end_time_data.get("set", False)
            end_time_num = end_time_data.get("number", 0)
            if end_time_set and end_time_num:
                end_time_str = _format_timestamp(end_time_num)
            else:
                end_time_str = "-"
        else:
            end_time_str = _format_timestamp(end_time_data)
            end_time_set = bool(end_time_data) and end_time_str != "-"

        # endlimit: end_time (as timestamp) if known, otherwise time_limit
        if end_time_str and end_time_str != "-":
            endlimit_str = end_time_str
        else:
            endlimit_str = time_limit_str if time_limit_str else "-"

        return {
            "job_id": str(get_value(job, "job_id", "")),
            "name": get_value(job, "name", ""),
            "user_name": get_value(job, "user_name", ""),
            "account": get_value(job, "account", ""),
            "partition": get_value(job, "partition", ""),
            "job_state": job_state,
            "time_limit": time_limit_str,
            "node_count": str(node_count),
            "nodes": get_value(job, "nodes", ""),
            "cpus": str(cpus),
            "gres": get_value(job, "tres_per_node", ""),
            "submit_time": _format_timestamp(
                job.get("submit_time", {}).get("number", 0)
                if isinstance(job.get("submit_time"), dict)
                else job.get("submit_time", 0)
            ),
            "start_time": _format_timestamp(
                job.get("start_time", {}).get("number", 0)
                if isinstance(job.get("start_time"), dict)
                else job.get("start_time", 0)
            ),
            "end_time": end_time_str,
            "endlimit": endlimit_str,
            "priority": (
                str(job.get("priority", {}).get("number", ""))
                if isinstance(job.get("priority"), dict)
                else str(job.get("priority", ""))
            ),
            "reason": get_value(job, "state_reason", ""),
            "command": get_value(job, "command", ""),
            "working_directory": get_value(job, "current_working_directory", ""),
            "standard_output": get_value(job, "standard_output", ""),
            "standard_error": get_value(job, "standard_error", ""),
            **({"kv": job["kv"]} if "kv" in job else {}),
        }

    @classmethod
    def _apply_filters(
        cls,
        jobs: List[Dict[str, Any]],
        filters: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """Apply filters to job list."""
        result = jobs

        for key, value in filters.items():
            key_lower = key.lower()
            # like squeue: comma lists, any value may match
            values = [v.lower() for v in value.split(",") if v]

            if key_lower == "job_id":
                ids = set(value.split(","))
                result = [j for j in result if str(j.get("job_id", "")) in ids]
            elif key_lower == "user":
                result = [j for j in result if j.get("user_name", "").lower() in values]
            elif key_lower == "account":
                result = [j for j in result if j.get("account", "").lower() in values]
            elif key_lower == "partition":
                result = [
                    j
                    for j in result
                    if set(j.get("partition", "").lower().split(",")) & set(values)
                ]
            elif key_lower == "state":
                # squeue short codes (PD, R, ...) or (part of) the state name
                wanted = [_STATE_CODES.get(v.upper(), v) for v in values]
                result = [
                    j
                    for j in result
                    if any(w in j.get("job_state", "").lower() for w in wanted)
                ]
            elif key_lower == "name":
                result = [j for j in result if j.get("name", "").lower() in values]
            elif key_lower == "nodes":
                result = [
                    j for j in result if value.lower() in j.get("nodes", "").lower()
                ]
            elif key_lower == "reservation":
                result = [
                    j
                    for j in result
                    if value.lower() in j.get("reservation", "").lower()
                ]

        return result

    @classmethod
    def show(
        cls,
        field: Union[str, List[str], None] = None,
        style: str = "pretty",
        force_cache_update: bool = False,
        delimiter: str = ";",
        zebra: bool = False,
        profile: str = "default",
        profile_str: Optional[str] = None,
    ) -> None:
        """Show job information.

        Args:
            field: Optional filter (e.g., user=john, state=running); a string
                is split on spaces, a list keeps values with spaces intact
            style: Output style ("pretty", "json", or "csv")
            force_cache_update: Whether to force cache update
            delimiter: Delimiter for CSV output (default: ";")
            zebra: Use zebra striping for table rows
            profile: Profile name to use for output formatting
            profile_str: Inline profile string (overrides profile)
        """
        # Get profile configuration
        (
            columns,
            styles,
            template,
            sort_field,
            sort_asc,
        ) = get_profile_config(profile, "jobs", profile_str)

        # Use default columns if not specified, or all columns if "*"
        if columns == "*":
            columns = cls.ALL_COLUMNS
        elif columns is None:
            columns = cls.DEFAULT_COLUMNS

        # Merge with default styles
        merged_styles = dict(cls.DEFAULT_STYLES)
        if styles:
            merged_styles.update(styles)

        # Parse filters from field argument
        filters: Dict[str, str] = {}
        if field:
            parts = field.split() if isinstance(field, str) else field
            for part in parts:
                if "=" in part:
                    key, value = part.split("=", 1)
                    filters[key] = value
                else:
                    # Treat as job_id filter; several ids are comma-joined
                    filters["job_id"] = ",".join(
                        filter(None, [filters.get("job_id"), part])
                    )

        try:
            # Fetch jobs
            raw_jobs = cls._fetch_jobs(force_cache_update)

            if not raw_jobs:
                console.print("[yellow]No jobs found.[/yellow]")
                return

            # Normalize jobs
            jobs = [cls._normalize_job(j) for j in raw_jobs]

            # Apply filters
            if filters:
                jobs = cls._apply_filters(jobs, filters)

            if not jobs:
                console.print("[yellow]No jobs matching filters found.[/yellow]")
                return

            # Apply sorting
            if sort_field:
                jobs = sort_data(jobs, sort_field, sort_asc)

            if style != "json":
                for job in jobs:
                    if "kv" in job:
                        metadata = format_with_template("{kv}", job)
                        job["kv"] = (
                            metadata if style == "csv" or template else escape(metadata)
                        )

            # Output based on style
            if style == "json":
                console.print_json(json.dumps(jobs, indent=2))
            elif style == "csv":
                writer = csv.writer(
                    sys.stdout, delimiter=delimiter, lineterminator="\n"
                )
                writer.writerow(columns)
                for job in jobs:
                    writer.writerow([str(job.get(col, "")) for col in columns])
            elif template:
                # Template-based output
                for output in format_rows(
                    template,
                    jobs,
                    **header_kwargs(profile, "jobs", profile_str),
                ):
                    console.print(output)
            else:
                # Pretty table output
                table = Table(
                    title="Slurm Jobs",
                    box=SIMPLE_HEAVY,
                    show_header=True,
                    header_style="bold",
                )

                # Add columns
                for col in columns:
                    col_style = merged_styles.get(col, "white")
                    table.add_column(col.replace("_", " ").title(), style=col_style)

                # Add rows
                for i, job in enumerate(jobs):
                    row_style = None
                    if zebra and i % 2 == 1:
                        row_style = "on grey15"
                    row = [str(job.get(col, "")) for col in columns]
                    table.add_row(*row, style=row_style)

                console.print(table)

        except subprocess.CalledProcessError as e:
            console.print(f"[red]Failed to show jobs:[/red] {e.stderr or e}")

    @classmethod
    def create(cls, *args, **kwargs) -> None:
        """Jobs are created via sbatch/srun, not scontrol."""
        console.print(
            "[yellow]Jobs are created using sbatch or srun commands, "
            "not through this CLI.[/yellow]"
        )

    @classmethod
    def update(
        cls,
        job_id: str,
        verbose: bool = False,
        dry_run: bool = False,
        **kwargs: Any,
    ) -> None:
        """Update a job using scontrol."""
        if not job_id:
            console.print("[red]Job ID is required.[/red]")
            return

        options = [f"{k}={v}" for k, v in kwargs.items()]
        cmd = ["scontrol", "update", f"jobid={job_id}"]
        cmd.extend(options)
        require_write_options("scontrol", cmd[1:])

        if dry_run:
            preview_slurm(cmd)
            return

        try:
            result = run_slurm(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                errors="replace",
            )
            if result.stdout:
                console.print(result.stdout)
            if verbose:
                console.print(f"[green]Job '{job_id}' updated successfully.[/green]")
        except subprocess.CalledProcessError as e:
            console.print(
                f"[red]Failed to update job '{job_id}':[/red] {e.stderr or e}"
            )

    @classmethod
    def delete(cls, job_id: str, verbose: bool = False, **kwargs: Any) -> None:
        """Cancel job(s) using scancel.

        Args:
            job_id: Job ID or filter expression (e.g., user=john)
            verbose: Print verbose output
            **kwargs: Additional filter options
        """
        # Check if job_id is a filter expression
        if job_id and "=" in job_id:
            # Parse as filter
            key, value = job_id.split("=", 1)
            kwargs[key] = value
            job_id = value

        # If we have filters, fetch and filter jobs first
        if kwargs:
            raw_jobs = cls._fetch_jobs()
            if not raw_jobs:
                console.print("[yellow]No jobs found.[/yellow]")
                return

            jobs = [cls._normalize_job(j) for j in raw_jobs]
            jobs = cls._apply_filters(jobs, kwargs)

            if not jobs:
                console.print("[yellow]No jobs matching filters found.[/yellow]")
                return

            # Cancel all matching jobs in one call
            job_ids = [j["job_id"] for j in jobs]
            console.print(f"[yellow]Cancelling {len(job_ids)} job(s)...[/yellow]")
            cls._cancel_jobs(job_ids, verbose=verbose)
        elif job_id:
            # Cancel single job by ID
            cls._cancel_jobs([job_id], verbose=verbose)
        else:
            console.print("[red]Job ID or filter is required.[/red]")

    @classmethod
    def _cancel_jobs(
        cls, job_ids: List[str], verbose: bool = False, *, dry_run: bool = False
    ) -> None:
        """Cancel jobs by IDs (pass all to scancel in one call)."""
        if not job_ids:
            return
        args = ["scancel", *job_ids]
        if dry_run:
            preview_slurm(args)
            return

        try:
            result = run_slurm(
                args,
                check=True,
                capture_output=True,
                text=True,
                errors="replace",
            )
            if result.stdout:
                console.print(result.stdout)
            if verbose:
                console.print(f"[green]{len(job_ids)} job(s) cancelled.[/green]")
        except subprocess.CalledProcessError as e:
            console.print(f"[red]Failed to cancel jobs:[/red] {e.stderr or e}")

    @classmethod
    def _cancel_by_user(
        cls, user: str, verbose: bool = False, *, dry_run: bool = False
    ) -> None:
        """Cancel all jobs for a user (scancel -u USER)."""
        args = ["scancel", "-u", user]
        if dry_run:
            preview_slurm(args)
            return

        try:
            result = run_slurm(
                args,
                check=True,
                capture_output=True,
                text=True,
                errors="replace",
            )
            if result.stdout:
                console.print(result.stdout)
            if verbose:
                console.print(f"[green]All jobs for user '{user}' cancelled.[/green]")
        except subprocess.CalledProcessError as e:
            console.print(
                f"[red]Failed to cancel jobs for user '{user}':[/red] "
                f"{e.stderr or e}"
            )

    @classmethod
    def generate_autocomplete_options(cls) -> str:
        """Generate bash autocomplete script for job options."""
        filter_opts = " ".join(f"{opt}=" for opt in cls.JOB_FILTER_OPTIONS)
        states = " ".join(cls.JOB_STATES)

        # Build update options list
        update_opts = []
        for opt_type, opts in cls.JOB_UPDATE_OPTIONS.items():
            if opt_type == "flag":
                update_opts.extend(opts)  # No = suffix for flags
            else:
                update_opts.extend(f"{o}=" for o in opts)
        update_opts_str = " ".join(update_opts)
        if parameter_supported("scontrol"):
            update_opts_str += " kv= kvpatch="
        accounting_options = ""
        if supports(["sacctmgr", "modify", "job"]) and parameter_supported("sacctmgr"):
            accounting_options = (
                "kv= --accounting --cluster --yes -y --dry-run --verbose -v"
            )
            update_opts_str += " --accounting --cluster"

        mail_types = " ".join(cls.MAIL_TYPES)
        dep_types = " ".join(cls.DEPENDENCY_TYPES)

        script = f"""
_slurm_cli_jobs_autocomplete() {{
    local cmd="$1"
    local pos="$2"

    local cur="${{COMP_WORDS[COMP_CWORD]}}"
    local prev="${{COMP_WORDS[COMP_CWORD-1]}}"

    local filter_options="{filter_opts}"
    local update_options="{update_opts_str}"
    if [[ " ${{COMP_WORDS[*]}} " == *" --accounting "* ]]; then
        update_options="{accounting_options}"
        [[ $prev == --cluster ]] && return
    fi

    # Check if 'set' keyword has been typed (for update command)
    local found_set=0
    for word in "${{COMP_WORDS[@]}}"; do
        [[ "$word" == "set" ]] && found_set=1 && break
    done

    # Handle key=value completion
    if _slurm_parse_keyval "$cur" "$prev"; then
        case "$_key" in
            # Filter options
            job_id|jobid)
                _slurm_complete_value "$(_slurm_cache_jobs)" "$_key" "$_val" "$cur" ;;
            state)
                _slurm_complete_value "{states}" "$_key" "$_val" "$cur" ;;
            user|mailuser|userid)
                _slurm_complete_value "$(_slurm_cache_users)" "$_key" "$_val" "$cur" ;;
            account)
                _slurm_complete_value "$(_slurm_cache_accounts)" "$_key" "$_val" "$cur" ;;
            auser)
                _slurm_complete_value "$(_slurm_cache_active_users)" "$_key" "$_val" "$cur" ;;
            aaccount)
                _slurm_complete_value "$(_slurm_cache_active_accounts)" "$_key" "$_val" "$cur" ;;
            partition)
                _slurm_complete_value "$(_slurm_cache_partitions)" "$_key" "$_val" "$cur" ;;
            nodes|nodelist|excnodelist|reqnodelist)
                _slurm_complete_nodes_value "$_val" "$cur" "$_key" ;;
            reservation|reservationname)
                _slurm_complete_value "$(_slurm_cache_reservations)" "$_key" "$_val" "$cur" ;;
            qos)
                _slurm_complete_value "$(_slurm_cache_qos)" "$_key" "$_val" "$cur" ;;
            name|jobname)
                # No completion for free-form text
                return ;;
            # Yes/No options
            contiguous|oversubscribe|reboot|shared)
                _slurm_complete_value "yes no" "$_key" "$_val" "$cur" ;;
            # 0/1 options
            requeue)
                _slurm_complete_value "0 1" "$_key" "$_val" "$cur" ;;
            # Mail type
            mailtype)
                _slurm_complete_value "{mail_types}" "$_key" "$_val" "$cur" ;;
            # Dependency
            dependency)
                _slurm_complete_value "{dep_types}" "$_key" "$_val" "$cur" ;;
        esac
        [[ ${{#COMPREPLY[@]}} -gt 0 ]] && return
    fi

    local cached_jobs="$(_slurm_cache_jobs)"

    # Default: show options and job IDs based on command
    case "$cmd" in
        show)
            _slurm_complete "$filter_options" "$cur" ;;
        delete|del|cancel)
            _slurm_complete "$filter_options $cached_jobs" "$cur" ;;
        update|modify|set)
            # After 'set' keyword, only show update options
            if [[ $found_set -eq 1 ]]; then
                _slurm_complete "$update_options" "$cur"
            else
                # Before 'set': show job IDs, filter options, and 'set' keyword
                _slurm_complete "$cached_jobs $filter_options set" "$cur"
            fi
            ;;
    esac
}}
"""  # noqa: E501
        return script
