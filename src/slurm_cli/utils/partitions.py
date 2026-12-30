"""Utilities for managing partitions."""

import json
import subprocess
from typing import Any, Dict, Optional, Union

from rich.box import SIMPLE_HEAVY
from rich.markup import escape
from rich.table import Table

from .base_resource import BaseSlurmResource
from .features import (
    parameter_supported,
    preview_slurm,
    require_write_options,
    run_slurm,
)
from .profiles import format_rows, get_profile_config, header_kwargs, sort_data

# from .resources import Resource, ResourceType
from .utils import console


class Partition(BaseSlurmResource):
    _WIDTH = None
    arg_aliases = {
        "DefSegmentSize": "defsegmentsize",
        "Exclusive": "exclusive",
        "KV": "kv",
        "KVPatch": "kvpatch",
    }

    @classmethod
    def get_profile_fields(cls) -> dict:
        """Return field names and descriptions for profile templates."""
        return {
            "kv": "JSON metadata",
            "PartitionName": "Partition name",
            "State": "Partition state",
            "TotalNodes": "Total nodes in partition",
            "TotalCPUs": "Total CPUs in partition",
            "MaxTime": "Max time limit",
            "DefaultTime": "Default time limit",
            "DefSegmentSize": "Default topology segment size (0 disables the cluster default)",
            "Nodes": "Node list",
            "NodeSets": "NodeSets names or ALL; empty if absent, ALL hidden by default",
            "AllowGroups": "Allowed groups",
            "AllowAccounts": "Allowed accounts",
            "DenyAccounts": "Denied accounts",
            "AllowQos": "Allowed QoS",
            "DenyQos": "Denied QoS",
            "Default": "Is default partition",
            "Exclusive": "Partition exclusivity mode: NO, NODE, USER, or TOPO",
            "MaxNodes": "Max nodes per job",
            "MinNodes": "Min nodes per job",
        }

    valid_args = {
        "kv": {"type": "json", "help": "Replace JSON metadata; empty clears"},
        "kvpatch": {"type": "json", "help": "Apply an RFC 6902 JSON Patch"},
        "defsegmentsize": {
            "type": "int",
            "help": "Default segment size, 0 to 65534; 0 disables the cluster default",
        },
        "allocnodes": {
            "type": "nodes",
            "help": "Node list that can be allocated to jobs",
        },
        "allowaccounts": {
            "type": "accounts",
            "help": "Comma-separated list of accounts"
            "that are allowed to use this partition",
        },
        "allowgroups": {
            "type": "list",
            "help": "Comma-separated list of groups"
            "that are allowed to use this partition",
        },
        "allowqos": {
            "type": "qos_list",
            "help": "Comma-separated list of QOSs"
            "that are allowed to use this partition",
        },
        "alternate": {
            "type": "partition",
            "help": "Alternate partition to be used if the "
            'state of this partition is "DRAIN" or "INACTIVE."',
        },
        "cpubind": {
            "type": "[none, socket, ldom, core, thread, off]",
            "help": "Specify the task binding mode to be used by"
            " default for this partition",
        },
        "default": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if this partition is to be used by jobs"
            "which do not explicitly identify a partition to use",
        },
        "defaulttime": {
            "type": "time",
            "help": "Run time limit used for jobs that don't specify a value",
        },
        "defmempercpu": {
            "type": "memory",
            "help": "Set the default memory to be allocated per CPU"
            "for jobs in this partition",
        },
        "defmempernode": {
            "type": "memory",
            "help": "Set the default memory to be allocated per node"
            "for jobs in this partition",
        },
        "denyaccounts": {
            "type": "accounts",
            "help": "Identify the Accounts which should be denied access"
            "to this partition",
        },
        "denyqos": {
            "type": "qos_list",
            "help": "Identify the QOSs which should be denied access"
            "to this partition",
        },
        "disablerootjobs": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if jobs can be executed as user root",
        },
        "exclusive": {
            "type": "[no, none, node, user, topo]",
            "help": "Partition exclusivity mode (requires Slurm support)",
        },
        "exclusiveuser": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if nodes will be exclusively allocated to users",
        },
        "gracetime": {
            "type": "time",
            "help": "Specify the preemption grace time to be extended to"
            " a job which has been selected for preemption",
        },
        "hidden": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if the partition and its jobs should be hidden"
            "from view",
        },
        "jobdefaults": {
            "type": "list",
            "help": "Specify job default values using a comma-delimited list"
            'of "key=value" pairs',
        },
        "lln": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Schedule jobs on the least loaded nodes "
            "(based on the number of idle CPUs)",
        },
        "maxcpuspernode": {
            "type": "int",
            "help": "Set the maximum number of CPUs that can be allocated per"
            " node to all jobs in this partition",
        },
        "maxcpuspersocket": {
            "type": "int",
            "help": "Set the maximum number of CPUs that can be allocated per"
            " socket to all jobs in this partition",
        },
        "maxmempercpu": {
            "type": "memory",
            "help": "Set the maximum number of CPUs that can be allocated per"
            "CPU for jobs in this partition",
        },
        "maxmempernode": {
            "type": "memory",
            "help": "Set the maximum number of memory that can be allocated"
            " per node to all jobs in this partition",
        },
        "maxnodes": {
            "type": "int",
            "help": "Set the maximum number of nodes that can be allocated to"
            "all jobs in this partition",
        },
        "maxtime": {
            "type": "time",
            "help": "Set the maximum time limit for all jobs in" " this partition",
        },
        "minnodes": {
            "type": "int",
            "help": "Set the minimum number of nodes that can be allocated to"
            "all jobs in this partition",
        },
        "nodes": {
            "type": "nodes",
            "help": "Identify the node(s) to be associated with this" " partition",
        },
        "oversubscribe": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if compute resources (i.e. individual CPUs) in"
            " this partition can be shared by multiple jobs",
        },
        "overtimelimit": {
            "type": "int",
            "help": "Number of minutes by which a job can exceed its time "
            "limit before being canceled",
        },
        "powerdownonidle": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "If set to 'yes', then nodes allocated from this partition"
            " will immediately be requested to power down upon becoming IDLE",
        },
        "preemptmode": {
            "type": "[off, cancel, requeue, suspend]",
            "help": "Reset the mechanism used to preempt jobs in this" " partition",
        },
        "priority": {
            "type": "int",
            "help": "Jobs submitted to a higher priority partition will"
            " be dispatched before pending jobs in lower priority partitions",
        },
        "priorityjobfactor": {
            "type": "int",
            "help": "Partition factor used by priority/multifactor plugin in"
            " calculating job priority",
        },
        "prioritytier": {
            "type": "int",
            "help": "Jobs submitted to a partition with a higher priority tier"
            " value will be dispatched before pending jobs in partition with"
            " lower priority tier value",
        },
        "qos": {
            "type": "qos",
            "help": "Set the partition QOS with a QOS name or to remove the"
            " Partition QOS",
        },
        "reqresv": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if only allocation requests designating a"
            " reservation will be satisfied",
        },
        "rootonly": {
            "type": "[yes, no, y, n, 1, 0]",
            "help": "Specify if only allocation requests initiated by user"
            " root will be satisfied",
        },
        "tresbillingweights": {
            "type": "list",
            "help": "TRES Billing Weights",
        },
        "partitionname": {
            "type": "str",
            "help": "Partition name",
        },
        "shared": {
            "type": "[yes, no, exclusive, force]",
            "help": "Allow shared resources (deprecated, use oversubscribe)",
        },
        "state": {
            "type": "[up, down, drain, inactive]",
            "help": "Partition state",
        },
    }
    value_types = {
        "defsegmentsize": {"def": "0", "flag": False},
        "allowgroups": {"def": "ALL", "flag": False},
        "allowaccounts": {"def": "ALL", "flag": False},
        "allowqos": {"def": "ALL", "flag": False},
        "allocnodes": {"def": "ALL", "flag": False},
        "nodesets": {"def": "ALL", "flag": False},
        "default": {"def": "NO", "flag": True},
        "defmempernode": {"def": "UNLIMITED", "flag": False},
        "defmempercpu": {"def": "UNLIMITED", "flag": False},
        "qos": {"def": "", "flag": False},
        "disablerootjobs": {"def": "NO", "flag": True},
        "exclusive": {"def": "NO", "flag": False},
        "exclusiveuser": {"def": "NO", "flag": True},
        "exclusivetopo": {"def": "NO", "flag": True},
        "gracetime": {"def": "0", "flag": False},
        "hidden": {"def": "NO", "flag": True},
        "maxnodes": {"def": "UNLIMITED", "flag": False},
        "maxtime": {"def": "", "flag": False},
        "minnodes": {"def": "1", "flag": False},
        "lln": {"def": "NO", "flag": True},
        "maxcpuspernode": {"def": "UNLIMITED", "flag": False},
        "maxcpuspersocket": {"def": "UNLIMITED", "flag": False},
        "priorityjobfactor": {"def": "1", "flag": False},
        "prioritytier": {"def": "1", "flag": False},
        "rootonly": {"def": "NO", "flag": True},
        "reqresv": {"def": "NO", "flag": True},
        "oversubscribe": {"def": "NO", "flag": True},
        "overtimelimit": {"def": "NONE", "flag": False},
        "preemptmode": {"def": "OFF", "flag": False},
        "selecttypeparameters": {"def": "NONE", "flag": False},
        "jobdefaults": {"def": "(null)", "flag": False},
        "maxmempernode": {"def": "UNLIMITED", "flag": False},
        "tres": {"def": "", "flag": False},
        "tresbillingweights": {"def": "", "flag": False},
    }

    def __init__(self, name: "str", **kwargs: Any):
        self.name = name
        self.kwargs = kwargs

    @classmethod
    def max_width(cls) -> int:
        """Get the maximum width of the console."""
        if cls._WIDTH is None:
            cls._WIDTH = console.width
        return cls._WIDTH

    @classmethod
    def create(
        cls,
        name: str,
        verbose: bool = False,
        dry_run: bool = False,
        **kwargs: Any,
    ) -> None:
        """Create a new partition."""
        set = {}
        add = {}
        delete = {}
        if not cls._check_args(kwargs, set, add, delete):
            return
        options = [f"{key}={value}" for key, value in set.items()]
        if len(add) > 0:
            console.print(
                "[yellow]Warning: Adding options is not supported"
                " for partitions.[/yellow]"
            )
        if len(delete) > 0:
            console.print(
                "[yellow]Warning: Deleting options is not supported"
                " for partitions.[/yellow]"
            )
        if add or delete:
            return
        args = [
            "scontrol",
            "create",
            f"partitionname={name}",
            *options,
        ]

        require_write_options("scontrol", args[1:])
        if dry_run:
            preview_slurm(args)
            return

        try:
            result = run_slurm(
                args,
                check=True,
                capture_output=True,
                text=True,
            )
            if result.stdout:
                console.print(result.stdout)
            if verbose:
                console.print(
                    f"[green]Partition '{name}' created successfully.[/green]"
                )

        except subprocess.CalledProcessError as e:
            console.print(
                f"[red]Failed to create partition '{name}':[/red]" f" {e.stderr or e}"
            )

    @classmethod
    def update(
        cls,
        name: str,
        verbose: bool = False,
        dry_run: bool = False,
        **kwargs: Any,
    ) -> None:
        """Update a partition."""
        set = {}
        add = {}
        delete = {}
        if not cls._check_args(kwargs, set, add, delete):
            return
        options = [f"{key}={value}" for key, value in set.items()]
        options.extend(f"{key}+={value}" for key, value in add.items())
        options.extend(f"{key}-={value}" for key, value in delete.items())
        args = [
            "scontrol",
            "update",
            f"partitionname={name}",
            *options,
        ]

        require_write_options("scontrol", args[1:])
        if dry_run:
            preview_slurm(args)
            return

        try:
            result = run_slurm(
                args,
                check=True,
                capture_output=True,
                text=True,
            )
            if result.stdout:
                console.print(result.stdout)
            if verbose:
                console.print(
                    f"[green]Partition '{name}' updated successfully.[/green]"
                )
        except subprocess.CalledProcessError as e:
            console.print(
                f"[red]Failed to update partition '{name}':[/red]" f" {e.stderr or e}"
            )

    @classmethod
    def delete(cls, name: str, verbose: bool = False, *, dry_run: bool = False) -> None:
        """Delete a partition."""
        args = [
            "scontrol",
            "delete",
            f"partitionname={name}",
        ]
        if dry_run:
            preview_slurm(args)
            return

        if verbose:
            console.print(f"Running: {' '.join(args)}")
        try:
            result = run_slurm(
                args,
                check=True,
                capture_output=True,
                text=True,
            )
            if result.stdout:
                console.print(result.stdout)
            console.print(f"[green]Partition '{name}' " "deleted successfully.[/green]")
        except subprocess.CalledProcessError as e:
            console.print(
                f"[red]Failed to delete partition '{name}':[/red]" f" {e.stderr or e}"
            )

    @classmethod
    def show(
        cls,
        name: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
        style: str = "pretty",
        force_cache_update: bool = False,
        delimiter: str = ";",
        profile: str = "default",
        profile_str: Optional[str] = None,
        zebra: bool = False,
    ) -> None:
        """Show partition information."""
        # Get profile configuration
        (
            columns_cfg,
            styles_cfg,
            template_cfg,
            sort_field,
            sort_asc,
        ) = get_profile_config(profile, "partitions", profile_str)

        if not data:
            console.print("[red]No partitions found.[/red]")
            return

        # Convert dict to sorted list if sorting is needed
        if sort_field and data and not name:
            items = [{"name": k, **v} for k, v in data.items()]
            items = sort_data(items, sort_field, sort_asc)
            data = {item["name"]: item for item in items}

        if style == "json":
            if name:
                console.print_json(
                    json.dumps(
                        data[name],
                        indent=4,
                    )
                )
            else:
                console.print_json(
                    json.dumps(
                        data,
                        indent=4,
                    )
                )
        elif template_cfg and style == "pretty":
            # Use template-based output (e.g., oneline profile)
            partitions_to_show = {name: data[name]} if name and name in data else data
            prepared = [
                {"PartitionName": n, "NodeSets": "", **d}
                for n, d in sorted(partitions_to_show.items())
            ]
            for output in format_rows(
                template_cfg,
                prepared,
                resource="partitions",
                **header_kwargs(profile, "partitions", profile_str),
            ):
                console.print(output)
        elif columns_cfg and columns_cfg != "*" and style == "pretty":
            # Use column-based table output (e.g., compact, minimal)
            cls.show_columns(name, data, columns_cfg, styles_cfg, zebra)  # type: ignore
        elif style == "pretty":
            # Default pretty output
            cls.show_pretty(name, data)
        elif style == "csv":
            cls.show_csv(name, data, delimiter, columns_cfg)
        else:
            console.print(f"[red]Invalid style '{style}'.[/red]")

    @classmethod
    def show_columns(
        cls,
        name: Optional[str] = None,
        partitions: Optional[dict] = None,
        columns: Optional[Union[list[str], str]] = None,
        styles: Optional[dict] = None,
        zebra: bool = False,
    ) -> None:
        """Show partitions in a column-based table."""
        if not partitions:
            console.print("[red]No partitions found.[/red]")
            return

        partitions_to_show = (
            {name: partitions[name]} if name and name in partitions else partitions
        )

        if isinstance(columns, str):
            columns_list = [col.strip() for col in columns.split(",") if col.strip()]
        elif isinstance(columns, list):
            columns_list = columns
        else:
            console.print("[red]Invalid columns format.[/red]")
            return

        # Create table
        row_styles = ["", "dim"] if zebra else None
        table = Table(
            title="Partitions",
            box=SIMPLE_HEAVY,
            pad_edge=False,
            row_styles=row_styles,
        )

        # Normalize column names - handle both lowercase and original case
        normalized_columns = []
        for col in columns_list:
            col_lower = col.lower()
            if col_lower in ["name", "partitionname"]:
                normalized_columns.append("PartitionName")
            elif col_lower == "state":
                normalized_columns.append("State")
            elif col_lower == "nodes":
                normalized_columns.append("TotalNodes")
            elif col_lower == "totalnodes":
                normalized_columns.append("TotalNodes")
            elif col_lower == "totalcpus":
                normalized_columns.append("TotalCPUs")
            elif col_lower == "maxtime":
                normalized_columns.append("MaxTime")
            elif col_lower == "defaulttime":
                normalized_columns.append("DefaultTime")
            else:
                # Try to find matching field (case-insensitive)
                for key in next(iter(partitions_to_show.values()), {}).keys():
                    if key.lower() == col_lower:
                        normalized_columns.append(key)
                        break
                else:
                    normalized_columns.append(col)

        # Add columns to table
        styles = styles or {}
        for col in normalized_columns:
            style = styles.get(col.lower(), styles.get("name", "cyan"))
            table.add_column(col, style=style)

        # Add rows
        for part_name in sorted(partitions_to_show.keys()):
            part_data = partitions_to_show[part_name]
            row = []
            for col in normalized_columns:
                if col == "PartitionName":
                    row.append(part_name)
                else:
                    row.append(str(part_data.get(col, "")))
            table.add_row(*row)

        console.print(table)

    @classmethod
    def show_csv(
        cls,
        name: Optional[str] = None,
        partitions: Optional[dict] = None,
        delimiter: str = ";",
        columns: Optional[Union[list[str], str]] = None,
    ) -> None:
        """Show partition information in CSV format."""
        if not partitions:
            console.print("[red]No partitions found.[/red]")
            return

        partitions_to_show = (
            {name: partitions[name]} if name and name in partitions else partitions
        )

        if columns and columns != "*":
            # Use specified columns
            # Normalize column names
            normalized_columns = []
            for col in columns:
                col_lower = col.lower()
                if col_lower in ["name", "partitionname"]:
                    normalized_columns.append("PartitionName")
                elif col_lower == "state":
                    normalized_columns.append("State")
                elif col_lower == "nodes":
                    normalized_columns.append("TotalNodes")
                elif col_lower == "totalnodes":
                    normalized_columns.append("TotalNodes")
                elif col_lower == "totalcpus":
                    normalized_columns.append("TotalCPUs")
                elif col_lower == "maxtime":
                    normalized_columns.append("MaxTime")
                elif col_lower == "defaulttime":
                    normalized_columns.append("DefaultTime")
                else:
                    # Try to find matching field
                    for key in next(iter(partitions_to_show.values()), {}).keys():
                        if key.lower() == col_lower:
                            normalized_columns.append(key)
                            break
                    else:
                        normalized_columns.append(col)

            # Print CSV header
            print(delimiter.join(normalized_columns))

            # Print data rows
            for partition_name in sorted(partitions_to_show.keys()):
                data = partitions_to_show[partition_name]
                row = []
                for col in normalized_columns:
                    if col == "PartitionName":
                        row.append(partition_name)
                    else:
                        row.append(str(data.get(col, "")))
                print(delimiter.join(row))
        else:
            # Show all fields
            all_fields = set()
            for partition_data in partitions_to_show.values():
                all_fields.update(partition_data.keys())

            # Sort fields for consistent output
            priority_fields = [
                "State",
                "TotalNodes",
                "TotalCPUs",
                "MaxTime",
                "DefaultTime",
            ]
            sorted_fields = [f for f in priority_fields if f in all_fields] + sorted(
                [f for f in all_fields if f not in priority_fields]
            )

            # Print CSV header
            headers = ["PartitionName"] + sorted_fields
            print(delimiter.join(headers))

            # Print data rows
            for partition_name in sorted(partitions_to_show.keys()):
                data = partitions_to_show[partition_name]
                row = [partition_name] + [
                    str(data.get(field, "")) for field in sorted_fields
                ]
                print(delimiter.join(row))

    @classmethod
    def show_pretty(
        cls,
        name: Optional[str] = None,
        partitions: Optional[dict] = None,
    ) -> None:
        if not partitions:
            console.print("[red]No partitions found.[/red]")
            return
        if name:
            Partition.show_one_pretty(name, partitions[name])
        else:
            for partition in sorted(partitions.keys()):
                Partition.show_one_pretty(partition, partitions[partition])

    # @classmethod
    # def show_one(cls, name: str, partitions: dict) -> None:
    #     """Show partition information."""
    #     if not partitions:
    #         console.print("[red]No partitions found.[/red]")
    #         return
    #     if name:
    #         Partition.show_one(name, partitions[name])
    #     else:
    #         for partition in partitions.keys():
    #             Partition.show_one(partition, partitions[partition])

    @classmethod
    def show_one_pretty(cls, name: str, data: dict[str, Any]) -> None:
        """Show one partition information."""
        states = {
            "UP": "[green]UP [/green]",
            "DRAIN": "[yellow]DRN[/yellow]",
            "INACTIVE": "[blue]INA[/blue]",
            "DOWN": "[red]DWN[/red]",
        }
        width = cls.max_width()
        state = states[data.pop("State")]
        max_time = data.pop("MaxTime")
        def_time = data.pop("DefaultTime")
        total_nodes = data.pop("TotalNodes")
        total_cpus = data.pop("TotalCPUs")
        second_line_len = len(f"Nodes/CPUs: {total_nodes}/{total_cpus} ")
        nodes = (
            data["Nodes"]
            if len(data["Nodes"]) < width - second_line_len - 3
            else data["Nodes"][: (width - second_line_len - 5)] + "..."
        )
        data.pop("Nodes")
        console.print(
            "=============================================\n"
            f"Partition: [object]{escape(name)}[/] {state} "
            f"def/max [time]{def_time}/{max_time}[/]"
        )
        console.print(
            f"Nodes/CPUs: [b]{total_nodes}/{total_cpus}"
            f"[/] ([nodes]{escape(nodes)}[/])"
        )

        # Check for missing fields and track them
        missing_fields = []
        extended_value_types = dict(cls.value_types)
        for key in data.keys():
            if key.lower() not in cls.value_types:
                missing_fields.append(key)
                # Use default values for missing fields
                extended_value_types[key.lower()] = {
                    "def": "",
                    "flag": False,
                }

        flags = {
            key.lower(): value
            for key, value in data.items()
            if extended_value_types[key.lower()]["flag"]
        }
        not_flags = {
            key.lower(): value
            for key, value in data.items()
            if not extended_value_types[key.lower()]["flag"]
        }
        flag_was_printed = cls.print_dict_pretty_flags_def(flags, extended_value_types)
        if flag_was_printed:
            console.print("  ", end="")
        cls.print_dict_pretty_def(not_flags, extended_value_types)

        # Show warning for missing fields
        if missing_fields:
            console.print(
                f"\n[yellow]Warning: Unknown partition fields "
                f"(using defaults): {', '.join(missing_fields)}[/yellow]"
            )

    @classmethod
    def generate_autocomplete_options(cls) -> str:
        """Generate bash autocomplete script for partition options."""
        valid_keys = [
            key
            for key in cls.valid_args
            if key not in {"defsegmentsize", "exclusive", "kv", "kvpatch"}
            or parameter_supported("scontrol")
        ]
        options = " ".join(f"{k}=" for k in valid_keys)
        # Add nodes+= and nodes-= for adding/removing nodes
        options += " nodes+= nodes-="
        create_options = " ".join(
            word for word in options.split() if word != "kvpatch="
        )
        state_values = "up down drain inactive UP DOWN DRAIN INACTIVE"
        preempt_values = "off cancel requeue suspend OFF CANCEL REQUEUE SUSPEND"
        yesno_values = "yes no YES NO"
        cpubind_values = "none socket ldom core thread off"
        yesno_keys = (
            "default|disablerootjobs|exclusiveuser|hidden|lln|"
            "oversubscribe|powerdownonidle|reqresv|rootonly|shared"
        )

        script = f"""
_slurm_cli_partitions_autocomplete() {{
    local cmd="$1"
    local pos="$2"

    local cur="${{COMP_WORDS[COMP_CWORD]}}"
    local prev="${{COMP_WORDS[COMP_CWORD-1]}}"

    local cached_partitions="$(_slurm_cache_partitions)"
    local options="{options}"
    [[ $cmd == create ]] && options="{create_options}"

    # First argument after 'partitions'
    if [[ $prev == partitions || $prev == part || $prev == parts ]]; then
        case "$cmd" in
            show|delete|update|modify|set) _slurm_complete "$cached_partitions $options" "$cur" ;;
            create|add|new) _slurm_complete "$options" "$cur" ;;
        esac
        return
    fi

    # Handle key=value completion
    if _slurm_parse_keyval "$cur" "$prev"; then
        # Check if we're in a node filter context by checking COMP_LINE
        local in_node_filter=false
        [[ "$COMP_LINE" == *nodes=state=* || "$COMP_LINE" == *nodes=partition=* || \
           "$COMP_LINE" == *nodes=user=* || "$COMP_LINE" == *nodes=reservation=* || \
           "$COMP_LINE" == *Nodes=state=* || "$COMP_LINE" == *Nodes=partition=* || \
           "$COMP_LINE" == *Nodes=user=* || "$COMP_LINE" == *Nodes=reservation=* || \
           "$COMP_LINE" == *nodes+=state=* || "$COMP_LINE" == *nodes+=partition=* || \
           "$COMP_LINE" == *nodes+=user=* || "$COMP_LINE" == *nodes+=reservation=* || \
           "$COMP_LINE" == *nodes-=state=* || "$COMP_LINE" == *nodes-=partition=* || \
           "$COMP_LINE" == *nodes-=user=* || "$COMP_LINE" == *nodes-=reservation=* ]] && in_node_filter=true

        case "$_key" in
            state)
                if $in_node_filter; then
                    # Node filter: nodes=state=<state>
                    local node_states="idle alloc drain down mixed comp"
                    COMPREPLY=($(compgen -W "$node_states" -- "$_val"))
                    [[ $cur == *=* && ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/nodes=state=}}")
                else
                    # Partition state
                    _slurm_complete_value "{state_values}" "$_key" "$_val" "$cur"
                fi
                ;;
            preemptmode)
                _slurm_complete_value "{preempt_values}" "$_key" "$_val" "$cur" ;;
            cpubind)
                _slurm_complete_value "{cpubind_values}" "$_key" "$_val" "$cur" ;;
            exclusive)
                _slurm_complete_value "no none node user topo NO NONE NODE USER TOPO" "$_key" "$_val" "$cur" ;;
            {yesno_keys})
                _slurm_complete_value "{yesno_values}" "$_key" "$_val" "$cur" ;;
            allowaccounts|denyaccounts)
                _slurm_complete_value "$(_slurm_cache_accounts)" "$_key" "$_val" "$cur" ;;
            allowqos|denyqos|qos)
                _slurm_complete_value "$(_slurm_cache_qos)" "$_key" "$_val" "$cur" ;;
            nodes|nodes+|nodes-)
                _slurm_complete_nodes_value "$_val" "$cur" "$_key" ;;
            alternate|partitionname)
                _slurm_complete_value "$cached_partitions" "$_key" "$_val" "$cur" ;;
            partition)
                # Node filter: nodes=partition=<partition>
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$_val"))
                [[ $cur == *=* && ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/nodes=partition=}}")
                ;;
            user)
                # Node filter: nodes=user=<user>
                COMPREPLY=($(compgen -W "$(_slurm_cache_users)" -- "$_val"))
                [[ $cur == *=* && ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/nodes=user=}}")
                ;;
            reservation)
                # Node filter: nodes=reservation=<reservation>
                COMPREPLY=($(compgen -W "$(_slurm_cache_reservations)" -- "$_val"))
                [[ $cur == *=* && ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/nodes=reservation=}}")
                ;;
        esac
        return
    fi

    # Complete option names
    _slurm_complete "$options" "$cur"
}}
"""  # noqa: E501
        return script
