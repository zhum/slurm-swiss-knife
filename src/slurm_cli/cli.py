#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Main CLI entry point for Slurm CLI.

To enable bash autocompletion for this command:

1. Install the completion script:
   eval "$(_CLICK_COMPLETE=bash_source slurm-cli)"

2. Add the above line to your ~/.bashrc or ~/.bash_profile to make it
   permanent.

3. Restart your shell or run: source ~/.bashrc

Alternatively, you can generate a completion script file:
   _CLICK_COMPLETE=bash_source slurm-cli > \
       ~/.local/share/bash-completion/completions/slurm-cli

Note: This requires Click's completion support
which is available in Click 8.0+.
"""

import errno
import json
import os
import re
import shlex
import subprocess
import sys
from difflib import get_close_matches
from importlib.resources import files
from typing import Any, Dict, List, Optional, Tuple, Union

import click  # pyright: ignore[reportMissingImports]
from rich.box import SIMPLE_HEAVY  # pyright: ignore[reportMissingImports]
from rich.table import Table  # pyright: ignore[reportMissingImports]

from . import __version__
from .utils import features
from .utils.accounts import Account
from .utils.associations import Association
from .utils.autocomplete_script import STYLE_OPTIONS, print_autocomplete_script
from .utils.config import ROUTES
from .utils.coordinators import Coordinator
from .utils.events import Event
from .utils.features import (
    UnsupportedFeature,
    command_supported,
    get_features,
    require_resource,
    run_slurm,
)
from .utils.job_filter import is_job_filter, resolve_job_filters, resolve_job_ids
from .utils.jobs import Job
from .utils.node_filter import is_node_filter, resolve_node_filters, resolve_nodes_value
from .utils.nodes import Node
from .utils.partition_stats import DEFAULT_COLUMNS as DEFAULT_PSTATS_COLUMNS
from .utils.partition_stats import FIELDS
from .utils.partition_stats import HEADERS as PSTATS_HEADERS
from .utils.partition_stats import (
    USER_HEADERS,
    compute_stats,
    csv_lines,
    flat_rows,
    print_stats,
    print_user_stats,
    to_plain,
    user_columns,
    user_rows,
    user_stats,
)
from .utils.partitions import Partition
from .utils.prefix_utils import (  # get_all_resource_names,
    COMMANDS,
    RESOURCES,
    get_cached_command_matcher,
    get_cached_resource_matcher,
    get_resource_help,
    get_resources_epilog,
)
from .utils.profiles import (
    HEADER_MODES,
    extract_fields_from_template,
    get_header_config,
    get_profile_config,
    is_profile_help,
    set_header_override,
    show_all_profile_fields,
    show_profile_help,
    sort_data,
)
from .utils.qos import Qos
from .utils.reservations import Reservation
from .utils.resources import Resource
from .utils.sacct import NEW_FIELDS as SACCT_FIELDS
from .utils.sacct import select_fields as select_sacct_fields
from .utils.sacct import supported_fields as supported_sacct_fields
from .utils.slurm_config import Config
from .utils.tres import update_args as tres_update_args
from .utils.users import User
from .utils.utils import console


def list_fields_callback(ctx, param, value):
    """Callback for --list-fields option."""
    if not value:
        return
    if value == "all":
        show_all_profile_fields()
    else:
        show_profile_help(value)
    ctx.exit(0)


def confirm_single_key(message: str, default: bool = False) -> bool:
    """Single-key confirmation (y/n) without requiring Enter.

    Args:
        message: The confirmation message to display
        default: Default value if Enter is pressed (False = No)

    Returns:
        True if user confirmed, False otherwise
    """
    suffix = " [y/N]: " if not default else " [Y/n]: "
    click.echo(message + suffix, nl=False)
    char = click.getchar()
    click.echo()  # New line after keypress
    if char in ("y", "Y"):
        return True
    if char in ("n", "N"):
        return False
    # Enter or other key = default
    return default


CONTEXT_SETTINGS = dict(help_option_names=["-h", "--help"])
# Context settings without automatic help
# (for commands with custom help callback)
CONTEXT_SETTINGS_NO_HELP = dict(help_option_names=[])


def resolve_node_filters_in_options(
    options: Dict[str, Any], verbose: bool = False
) -> Optional[Dict[str, Any]]:
    """Resolve node filter expressions in options dict.

    Looks for 'nodes', 'nodes+', 'nodes-' keys and resolves any filter
    expressions like:
    - partition=<name>
    - state=<state>
    - user=<username>
    - reservation=<name>

    Args:
        options: Dictionary of options
        verbose: Print debug information

    Returns:
        Options dict with resolved node filters, or None if filter matched
        no nodes (command should abort)
    """
    if not options:
        return options

    # Check for nodes-related keys (nodes, nodes+, nodes-)
    nodes_keys = []
    for key in options:
        key_lower = key.lower()
        if key_lower in ("nodes", "nodes+", "nodes-"):
            nodes_keys.append(key)

    for nodes_key in nodes_keys:
        if options[nodes_key]:
            value = options[nodes_key]
            if is_node_filter(value):
                resolved = resolve_nodes_value(value, verbose)
                if resolved:
                    options[nodes_key] = resolved
                else:
                    # Empty result - abort command
                    console.print(
                        f"[red]Error: Node filter '{value}' "
                        f"matched no nodes. Aborting.[/red]"
                    )
                    return None

    return options


# Resource help now centralized in prefix_utils.RESOURCES


def get_resource_choices() -> List[str]:
    """Get all valid resource names including aliases."""
    # matcher = get_cached_resource_matcher()
    routes = ROUTES["get-set"]
    if isinstance(routes, dict):
        # Include canonical names from routes and all aliases
        choices = list(routes.keys())
        for res in routes.keys():
            if res in RESOURCES:
                choices.extend(RESOURCES[res]["aliases"])
        return list(sorted(set(choices)))
    return []


def get_show_resource_choices() -> List[str]:
    """Get all valid resource names for show command."""
    ret = get_resource_choices()
    # Add additional show-only resources
    additional = [
        "config",
        "problems",
        "stats",
        "associations",
        "dumps",
        "events",
        "licenses",
        "resources",
        "bads",
        "runawayjobs",
        "transactions",
        "tres",
        "archive",
    ]
    ret.extend(additional)
    # Also add aliases for additional resources
    for res in additional:
        if res in RESOURCES:
            ret.extend(RESOURCES[res]["aliases"])
    return list(sorted(set(ret)))


def resolve_resource_alias(resource: str) -> str:
    """Resolve resource alias/prefix to canonical name."""
    matcher = get_cached_resource_matcher()
    canonical, _ = matcher.match(resource)
    return canonical


def resolve_command_alias(command: str) -> str:
    """Resolve command alias/prefix to canonical name."""
    matcher = get_cached_command_matcher()
    canonical, exact = matcher.match(command)
    if canonical == command and not exact:
        # No match found - check for ambiguous prefix
        all_names = matcher.get_all_names()
        matches = [n for n in all_names if n.startswith(command.lower())]
        if len(matches) > 1:
            raise click.ClickException(
                f"Ambiguous command: {command}. " f"Could be: {', '.join(matches)}"
            )
    return canonical


def apply_header_option(
    header: Optional[str], header_flag: bool = False, no_header: bool = False
) -> None:
    """Set the command-line header mode (None leaves profiles/env in charge)."""
    set_header_override(
        "none" if no_header else header or ("full" if header_flag else None)
    )


def common_options(func):
    """Decorator to add common options to commands.

    This allows command-level overrides of global options.
    """
    func = click.option(
        "--profile-str",
        "--format",
        "-o",
        "profile_str",
        default=None,
        help="Inline profile string (overrides --profile)",
    )(func)
    func = click.option(
        "--profile",
        "-P",
        default=None,
        help="Output profile name (overrides global). "
        "User config: ~/.config/slurm-cli.profiles "
        "(bundled example: slurm_cli/slurm-cli.profiles)",
    )(func)
    func = click.option(
        "--delimiter",
        "-d",
        default=None,
        help="Delimiter for CSV output (overrides global)",
    )(func)
    func = click.option(
        "--zebra",
        "-z",
        is_flag=True,
        default=None,
        help="Use zebra-striped rows (overrides global)",
    )(func)
    func = click.option(
        "--csv",
        is_flag=True,
        help="Use CSV output format (overrides global)",
    )(func)
    func = click.option(
        "--json",
        "-j",
        is_flag=True,
        help="Use JSON output format (overrides global)",
    )(func)
    func = click.option(
        "--pretty",
        "-p",
        is_flag=True,
        help="Use pretty output format (overrides global)",
    )(func)
    func = click.option(
        "--no-header", "no_header", is_flag=True, help="Same as --header=none"
    )(func)
    func = click.option(
        "-H", "header_flag", is_flag=True, help="Same as --header=full"
    )(func)
    func = click.option(
        "--header",
        type=click.Choice(list(HEADER_MODES)),
        default=None,
        help="Header line for custom formats (full, short, trunc, none)",
    )(func)
    func = click.option(
        "--style",
        type=click.Choice(["pretty", "json", "csv"]),
        default=None,
        help="Output style (overrides global)",
    )(func)
    return func


def get_output_style(
    ctx: click.Context, style_override: Union[None, str] = None
) -> str:
    """Get the output style from context or override."""
    if style_override:
        return style_override
    return ctx.obj.get("style", "pretty")


def get_delimiter(
    ctx: click.Context, delimiter_override: Union[None, str] = None
) -> str:
    """Get the CSV delimiter from context or override."""
    if delimiter_override:
        return delimiter_override
    return ctx.obj.get("delimiter", ";")


def get_zebra(ctx: click.Context, zebra_override: Union[None, bool] = None) -> bool:
    """Get the zebra striping flag from context or override."""
    if zebra_override is not None:
        return zebra_override
    return ctx.obj.get("zebra", False)


def get_row_styles(zebra: bool = False):
    """Get row styles for tables based on zebra flag."""
    if zebra:
        return ["", "on rgb(30,40,60)"]  # Alternate with light blue bg
    return None


def get_force_update(ctx: click.Context) -> bool:
    """Get the force update flag from context."""
    return ctx.obj.get("force_update", False)


def get_dry_run(ctx: click.Context, dry_run_override: bool = False) -> bool:
    """Get the dry-run flag from context or override.

    Priority:
    1. Command-level --dry-run flag (if True)
    2. Global --no-dry-run flag (if set, forces False)
    3. Global --dry-run flag
    4. SLURM_CLI_DRYRUN env var
    """
    # Command-level override takes highest priority
    if dry_run_override is True:
        return True

    # Check if --no-dry-run was explicitly set
    if ctx.obj.get("no_dry_run", False):
        return False

    # Global --dry-run or env var
    return ctx.obj.get("dry_run", False)


def get_skip_confirm(
    ctx: click.Context, yes: bool = False, force: bool = False
) -> bool:
    """Get skip confirmation flag from context and local options.

    Combines global --yes (-y) flag with command-level --yes or --force.

    Args:
        ctx: Click context
        yes: Command-level --yes flag
        force: Command-level --force flag

    Returns:
        True if confirmation should be skipped
    """
    global_yes = ctx.obj.get("yes", False) if ctx.obj else False
    return yes or force or global_yes


def get_profile(ctx: click.Context, profile_override: Union[None, str] = None) -> str:
    """Get the profile name from context or override."""
    if profile_override:
        return profile_override
    return ctx.obj.get("profile", "default")


def get_profile_str(
    ctx: click.Context, profile_str_override: Union[None, str] = None
) -> str:
    """Get the profile string from context or override."""
    if profile_str_override:
        return profile_str_override
    return ctx.obj.get("profile_str")


# CLI options per action
ACTION_OPTIONS = {
    "create": [
        ("-v, --verbose", "Enable verbose output"),
        ("-y, --yes", "Skip confirmation prompts"),
        ("-f, --force", "Skip confirmation prompts"),
        (
            "-L, --list-fields",
            "List available fields for this resource",
        ),
    ],
    "update": [
        ("-v, --verbose", "Enable verbose output"),
        (
            "-L, --list-fields",
            "List available fields for this resource",
        ),
    ],
    "delete": [
        ("-v, --verbose", "Enable verbose output"),
        ("-y, --yes", "Skip confirmation prompts"),
        ("-f, --force", "Skip confirmation prompts"),
        (
            "-L, --list-fields",
            "List available fields for this resource",
        ),
    ],
    "show": [
        ("-j, --json", "Output in JSON format"),
        ("--csv", "Output in CSV format"),
        ("-p, --pretty", "Output in pretty format (default)"),
        ("-z, --zebra", "Use zebra-striped rows"),
        (
            "-P, --profile NAME",
            "Use output profile from ~/.config/slurm-cli.profiles "
            "(bundled example: slurm_cli/slurm-cli.profiles)",
        ),
        ("-o, --format, --profile-str STR", "Inline profile string"),
        (
            "-L, --list-fields",
            "List available fields for this resource",
        ),
        ("-T, --tree", "Tree view (accounts, associations)"),
    ],
}

# Global options available for all commands
GLOBAL_OPTIONS = [
    ("-h, --help", "Show this help message"),
    ("--dry-run", "Show what would be done (or SLURM_CLI_DRYRUN=y)"),
    ("--no-dry-run", "Override SLURM_CLI_DRYRUN and disable dry-run"),
    ("--inspect, -i", "Print native Slurm commands to stderr before running them"),
]


def show_resource_help(action: str, resource: str) -> bool:
    """Show resource-specific help for an action.

    Args:
        action: The action (create, update, delete, show)
        resource: The resource name or alias

    Returns:
        True if help was shown, False if no help available
    """
    # Get help info for this resource (handles alias resolution)
    help_info = get_resource_help(resource)
    if not help_info:
        return False

    # Resolve canonical name for display
    canonical = resolve_resource_alias(resource)

    # Get action-specific help
    action_help = get_resource_help(resource, action)
    if not action_help:
        # Show general resource description only
        console.print(f"\n[bold]{help_info.get('description', canonical)}[/bold]")
        console.print(
            f"\n[yellow]No '{action}' action available" f" for {canonical}[/yellow]"
        )
        return True

    # Show help
    console.print(f"\n[bold]{help_info.get('description', canonical)}[/bold]")
    console.print(f"\n[cyan]Syntax:[/cyan] {action_help.get('syntax', '')}")

    if action_help.get("examples"):
        console.print("\n[cyan]Examples:[/cyan]")
        for example in action_help["examples"]:
            console.print(f"  {example}")

    if action_help.get("options"):
        console.print("\n[cyan]Resource Options:[/cyan]")
        options = ", ".join(action_help["options"])
        console.print(f"  {options}")

    # Show CLI options for this action
    cli_options = ACTION_OPTIONS.get(action, [])
    if cli_options:
        console.print("\n[cyan]Command Options:[/cyan]")
        for opt, desc in cli_options:
            console.print(f"  {opt:<22} {desc}")

    # Show global options
    console.print("\n[cyan]Global Options:[/cyan]")
    for opt, desc in GLOBAL_OPTIONS:
        console.print(f"  {opt:<22} {desc}")

    console.print()
    return True


def print_help(command: str, ctx: click.Context) -> None:
    """Print action/resource help from the shared resource registry."""
    words = command.split(maxsplit=1)
    if len(words) != 2 or not show_resource_help(words[0], words[1]):
        click.echo(f"Unknown command: {command}")
    ctx.exit()


def ensure_resource_name(
    resource: str,
    field: Union[str, Tuple[str, ...]] = "",
    force_update: bool = False,
) -> Tuple[Union[str, None], Union[str, Tuple[str, ...]], dict]:
    """
    Ensure the resource name is a valid resource name.
    Return the resource type, field (may be tuple), and cached resource data.
    """
    if resource[:4] == "prob":
        return "problems", field, {}
    elif resource[:4] == "stat":
        return "stats", field, {}
    elif resource[:5] == "assoc":
        return "associations", field, {}
    elif resource[:4] == "dump":
        return "dump", field, {}
    elif resource[:2] == "ev":
        return "events", field, {}
    elif resource[:3] == "lic":
        return "licenses", field, {}
    elif resource[:4] == "reso":
        return "resources", field, {}
    elif resource[:3] == "bad" or resource in ("b", "runawayjobs", "runaway", "runa"):
        return "runawayjobs", field, {}
    elif resource[:3] == "tra":
        return "transactions", field, {}
    elif resource[:2] == "tr":
        return "tres", field, {}
    elif resource[:2] == "ar":
        return "archive", field, {}
    elif resource[:5] == "coord":  # !
        return "coordinators", field, {}
    elif resource[:1] == "j":
        # Jobs are fetched directly, not cached
        return "jobs", field, {}
    elif resource[:4] == "node":
        data = (
            Resource.cached_resource(
                "nodes",
                force_update,
            )
            or {}
        )
        return resource, field, data
    elif resource[:4] == "part":
        data = (
            Resource.cached_resource(
                "partitions",
                force_update,
            )
            or {}
        )
        return resource, field, data
    elif resource[:4] == "user":
        data = (
            Resource.cached_resource(
                "users",
                force_update,
            )
            or {}
        )
        return resource, field, data
    elif resource[:3] == "qos":
        data = (
            Resource.cached_resource(
                "qos",
                force_update,
            )
            or {}
        )
        return resource, field, data
    elif resource[:3] == "acc":
        data = (
            Resource.cached_resource(
                "accounts",
                force_update,
            )
            or {}
        )
        return resource, field, data
    elif resource[:3] == "res":
        data = (
            Resource.cached_resource(
                "reservations",
                force_update,
            )
            or {}
        )
        return resource, field, data
    elif resource[:4] == "conf":
        data = (
            Resource.cached_resource(
                "config",
                force_update,
            )
            or {}
        )
        return resource, field, data
    else:
        resource_type, data = Resource.guess_resource_type(resource, force_update)
        if resource_type and resource_type != "unknown":
            return resource_type, resource, (data or {})
        else:
            return None, resource, (data or {})


def show_command_help(
    ctx: click.Context, param: Optional[click.Parameter], value: bool
) -> None:
    """Custom help callback that shows command help plus resource list."""
    if not value or ctx.resilient_parsing:
        return

    # Check if we have a resource argument to show resource-specific help
    # Parse the raw arguments to find the resource
    args = sys.argv[1:]

    # Find the action (command name from context)
    action = None
    resource = None
    command_name = ctx.info_name if ctx else None

    # Map command names to actions
    action_map = {
        "create": "create",
        "add": "create",
        "new": "create",
        "update": "update",
        "modify": "update",
        "mod": "update",
        "edit": "update",
        "set": "update",
        "delete": "delete",
        "del": "delete",
        "remove": "delete",
        "rm": "delete",
        "show": "show",
        "sh": "show",
        "list": "show",
        "ls": "show",
    }

    if command_name:
        action = action_map.get(command_name, command_name)

    # Find resource in args (skip options starting with -)
    for arg in args:
        if arg.startswith("-"):
            continue
        if arg in action_map:
            continue
        # This might be the resource
        resource = arg
        break

    # Try to show resource-specific help
    if action and resource:
        if show_resource_help(action, resource):
            ctx.exit()
            return

    # Show the standard command help
    click.echo(ctx.get_help())
    ctx.exit()


def show_command_help_with_resources(
    zebra_override: Optional[bool] = None,
) -> None:
    """Custom help callback that shows command help plus resource list.

    Args:
        zebra_override: Optional zebra striping override
    """
    # Add the resource list
    console.print("\n[bold]Available Slurm Resources:[/bold]")

    # Get zebra value from override or context
    if zebra_override is not None:
        zebra = zebra_override
    else:
        # Try to get zebra from context, default to False if not available
        try:
            ctx = click.get_current_context()
            zebra = get_zebra(ctx)
        except RuntimeError:
            zebra = False

    table = Table(
        box=SIMPLE_HEAVY,
        pad_edge=False,
        padding=(0, 0),
        row_styles=get_row_styles(zebra),
    )
    table.add_column("Resource Type", style="cyan", no_wrap=True)
    table.add_column("Available Fields", style="green")
    table.add_column("Operations", style="yellow")

    routes = ROUTES["get-set"]
    if isinstance(routes, dict):
        for resource_type, fields in routes.items():
            if isinstance(fields, dict):
                field_list = ", ".join(fields.keys()) if fields else "N/A"
            else:
                field_list = "N/A"
            operations: List[str] = []
            if (
                isinstance(ROUTES["get-set"], dict)
                and resource_type in ROUTES["get-set"]
            ):
                operations.append("get, mod")
            if isinstance(ROUTES["create"], dict) and resource_type in ROUTES["create"]:
                operations.append("create")
            if isinstance(ROUTES["create"], dict) and resource_type in ROUTES["create"]:
                operations.append("delete")

            table.add_row(resource_type, field_list, ", ".join(operations))
        for field in [
            "problems",
            "stats",
            "events",
            "runawayjobs",
            "transactions",
        ]:
            table.add_row(field, "N/A", "get")
        for field in [
            "licenses",
            "resources",
            "associations",
            "runawayjobs (bad)",
            "transactions",
            "tres",
        ]:
            table.add_row(field, "N/A", "get")
    console.print(table)
    # ctx.exit()


# main section
@click.group(context_settings=CONTEXT_SETTINGS)
@click.version_option()
@click.help_option("-h", "--help")
@click.option(
    "--style",
    type=click.Choice(STYLE_OPTIONS),
    default="pretty",
    help="Output style: pretty (default), json, or csv",
)
@click.option(
    "--pretty",
    "-p",
    is_flag=True,
    help="Use pretty output format (equivalent to --style pretty)",
)
@click.option(
    "--json",
    "-j",
    is_flag=True,
    help="Use JSON output format (equivalent to --style json)",
)
@click.option(
    "--csv",
    is_flag=True,
    help="Use CSV output format (equivalent to --style csv)",
)
@click.option(
    "--delimiter",
    "-d",
    default=";",
    help="Delimiter for CSV output (default: ';')",
)
@click.option(
    "--zebra",
    "-z",
    is_flag=True,
    help="Use zebra-striped rows in tables (alternating colors)",
)
@click.option(
    "--force-update",
    "-f",
    is_flag=True,
    help="Force update of SLURM data, bypassing cache timeout",
)
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    help="Skip confirmation prompts in delete/update operations",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=None,
    help="Show what would be done without making changes "
    "(also enabled by SLURM_CLI_DRYRUN=y)",
)
@click.option(
    "--no-dry-run",
    is_flag=True,
    help="Override SLURM_CLI_DRYRUN env var and disable dry-run",
)
@click.option(
    "--inspect",
    "-i",
    "inspect_commands",
    is_flag=True,
    help="Print native Slurm commands to stderr before running them.",
)
@click.option(
    "--cache-timeout",
    "-t",
    type=int,
    default=None,
    help=f"SLURM cache timeout in seconds, for all resources (default: "
    f"{Resource.CACHE_TIMEOUT}; jobs and nodes: "
    f"{Resource.CACHE_TIMEOUTS['jobs']})",
)
@click.option(
    "--profile",
    "-P",
    default="default",
    help="Output profile name (default: 'default'). "
    "Profiles are loaded from /etc/slurm/cli.profiles "
    "or ~/.config/slurm-cli.profiles "
    "(bundled example: slurm_cli/slurm-cli.profiles)",
)
@click.option(
    "--profile-str",
    "--format",
    "-o",
    "profile_str",
    default=None,
    help="Inline profile string (overrides --profile). "
    "Format: resource.columns=col1,col2;resource.styles.field=style",
)
@click.option(
    "--header",
    type=click.Choice(list(HEADER_MODES)),
    default=None,
    help="Header line for custom formats: full titles, short titles, "
    "titles truncated to the column width, or none (SLURM_CLI_HEADER)",
)
@click.option(
    "-H",
    "header_flag",
    is_flag=True,
    help="Same as --header=full",
)
@click.option(
    "--no-header",
    "no_header",
    is_flag=True,
    help="Same as --header=none",
)
@click.option(
    "--list-fields",
    default=None,
    is_flag=False,
    flag_value="all",
    is_eager=True,
    expose_value=False,
    callback=list_fields_callback,
    help="List available profile fields. "
    "Optionally specify resource type (e.g., --list-fields=jobs)",
)
@click.pass_context
def main(
    ctx: click.Context,
    style: str,
    pretty: bool,
    json: bool,
    csv: bool,
    delimiter: str,
    zebra: bool,
    force_update: bool,
    yes: bool,
    dry_run: bool,
    no_dry_run: bool,
    cache_timeout: int,
    profile: str,
    profile_str: str,
    header: Optional[str] = None,
    header_flag: bool = False,
    no_header: bool = False,
    inspect_commands: bool = False,
) -> None:
    """Slurm CLI - A tool for Slurm cluster management."""
    apply_header_option(header, header_flag, no_header)  # also resets it
    # Handle convenience flags
    if pretty:
        style = "pretty"
    elif json:
        style = "json"
    elif csv:
        style = "csv"

    # Handle dry-run from env var if not explicitly set
    if dry_run is None:
        env_dry_run = os.environ.get("SLURM_CLI_DRYRUN", "").lower()
        dry_run = env_dry_run in ("y", "yes", "1", "true")

    # Store style, delimiter, zebra, profile, and cache update flag in context
    # for subcommands to access
    ctx.ensure_object(dict)
    ctx.obj["style"] = style
    ctx.obj["delimiter"] = delimiter
    ctx.obj["zebra"] = zebra
    ctx.obj["force_update"] = force_update
    ctx.obj["yes"] = yes
    ctx.obj["dry_run"] = dry_run
    ctx.obj["no_dry_run"] = no_dry_run
    ctx.obj["profile"] = profile
    ctx.obj["profile_str"] = profile_str

    # Set the cache timeout in the Resource class
    if cache_timeout is not None:
        Resource.set_cache_timeout(cache_timeout)


@main.result_callback()
@click.pass_context
def report_local_command(ctx: click.Context, result: Any, **kwargs: Any) -> Any:
    """Keep native-command status separate from local command output."""
    name = ctx.invoked_subcommand
    if name and ctx.params.get("inspect_commands"):
        canonical = name if name in main.commands else resolve_command_alias(name)
        if canonical in {"_cache-dir", "autocomplete", "help", "resources", "skill"}:
            click.echo("Slurm: no native command to run", err=True)
    return result


class CustomGroup(click.Group):
    """Custom Click group that hides alias commands from help
    and supports prefix matching."""

    def resolve_command(self, ctx, args):
        name, command, remaining = super().resolve_command(ctx, args)
        if command is show:
            index = 0
            while index < len(remaining) and remaining[index] in {"-v", "--verbose"}:
                index += 1
            if index < len(remaining) and remaining[index] in {
                "drainedtres",
                "topoconf",
            }:
                return super().resolve_command(
                    ctx, [remaining[index], *remaining[:index], *remaining[index + 1 :]]
                )
        return name, command, remaining

    def get_command(self, ctx, cmd_name):
        """Override to support prefix matching for commands."""
        # First try exact match (including aliases)
        rv = super().get_command(ctx, cmd_name)
        if rv is None:
            command = resolve_command_alias(cmd_name)
            rv = super().get_command(ctx, command)
        if rv is not None and not command_supported(rv.name):
            if ctx.resilient_parsing:
                return None
            raise click.UsageError(
                f"Slurm command '{cmd_name}' is unsupported or unchecked. "
                "Run slurm-cli recheck-features.",
                ctx,
            )
        return rv

    def list_commands(self, ctx):
        return [
            name
            for name in super().list_commands(ctx)
            if command_supported(self.commands[name].name)
        ]

    def format_commands(self, ctx, formatter):
        """Custom command formatter that filters out aliases."""
        commands = []
        for name in sorted(COMMANDS.keys()):
            if not command_supported(name):
                continue
            if COMMANDS[name].get("aliases"):
                aliases = f"({', '.join(COMMANDS[name]['aliases'])}) "
            else:
                aliases = ""
            commands.append((name, f"{aliases}{COMMANDS[name]['description']}"))

        with formatter.section("Commands"):
            formatter.write_dl(commands)


# Change the main group to use our custom group class
main.__class__ = CustomGroup


def register_commands() -> None:
    """Register all commands."""
    # Clear existing commands to avoid duplicates
    main.commands.clear()

    # Register main commands only
    # Aliases will be handled by modifying the help text to show them inline
    main.add_command(show, name="show")
    main.add_command(update, name="update")
    main.add_command(create, name="create")
    main.add_command(delete, name="delete")
    main.add_command(list_resources, name="resources")
    main.add_command(autocomplete, name="autocomplete")
    main.add_command(help, name="help")
    main.add_command(version, name="version")
    main.add_command(reconfigure, name="reconfigure")
    main.add_command(ping, name="ping")
    main.add_command(takeover, name="takeover")
    main.add_command(write_config, name="write-config")
    main.add_command(schedloglevel, name="schedloglevel")
    main.add_command(setdebug, name="setdebug")
    main.add_command(setdebugflags, name="setdebugflags")
    main.add_command(setdebugflags, name="sdf")
    main.add_command(bbstat, name="bbstat")
    main.add_command(burstbuffer, name="burstbuffer")
    main.add_command(daemons, name="daemons")
    main.add_command(dwstat, name="dwstat")
    main.add_command(topology, name="topology")
    main.add_command(drainedtres, name="drainedtres")
    main.add_command(topoconf, name="topoconf")
    main.add_command(getent, name="getent")
    main.add_command(listjobs, name="listjobs")
    main.add_command(liststeps, name="liststeps")
    main.add_command(tasknode, name="tasknode")
    main.add_command(sacct, name="sacct")
    main.add_command(sbatch, name="sbatch")
    main.add_command(swait, name="swait")
    main.add_command(load, name="load")
    main.add_command(batch_script, name="batch-script")
    main.add_command(token, name="token")
    main.add_command(assoc_mgr, name="assoc_mgr")
    main.add_command(drain, name="drain")
    main.add_command(undrain, name="undrain")
    main.add_command(reboot, name="reboot")
    main.add_command(cancel_reboot, name="cancel-reboot")
    main.add_command(hold, name="hold")
    main.add_command(release, name="release")
    main.add_command(top, name="top")
    main.add_command(requeue, name="requeue")
    main.add_command(suspend, name="suspend")
    main.add_command(pstats, name="pstats")
    main.add_command(skill, name="skill")
    main.add_command(recheck_features, name="recheck-features")
    main.add_command(completion_cache_directory, name="_cache-dir")

    # Modify help text to show aliases inline
    show.help = "Show information about Slurm resources (aliases: get, list, ls)"
    update.help = "Update Slurm resource fields " "(aliases: edit, change, modify)"
    create.help = "Create Slurm resources (aliases: new, add)"
    delete.help = "Delete Slurm resources (aliases: remove, rm)"
    list_resources.help = "List available Slurm resource types"
    version.help = "Show slurm-cli and slurmctld version (aliases: ver)"
    reconfigure.help = "Reconfigure slurmctld (aliases: reconf, confreload)"
    ping.help = "Ping slurmctld"
    takeover.help = "Take over as primary slurmctld"
    write_config.help = "Write Slurm configuration file (aliases: wconf)"
    batch_script.help = "Run scontrol write batch_script for a job (aliases: bscript)"
    token.help = "Generate JWT authentication token (aliases: tok)"
    drain.help = "Drain nodes (aliases: dr). Reason: -r, --reason, or reason="
    undrain.help = "Undrain/resume nodes (aliases: undr, resume)"
    reboot.help = "Reboot nodes (aliases: reb)"
    cancel_reboot.help = "Cancel pending reboot (aliases: cancel-reb)"
    hold.help = "Hold jobs (aliases: hol). Use --user for user holds."
    release.help = "Release held jobs (aliases: rel)"
    top.help = "Move jobs to top of queue"
    requeue.help = "Requeue jobs (aliases: req)"
    setdebug.help = "Set slurmctld/slurmd debug level (aliases: sd)"
    bbstat.help = "Show burst buffer status (aliases: bbs)"
    burstbuffer.help = "Show burst buffer information"
    daemons.help = "Show running Slurm daemons"
    dwstat.help = "Show DataWarp/burst buffer status"
    topology.help = "Show network topology information"
    suspend.help = "Suspend running jobs (aliases: sus)"
    pstats.help = "Show partition statistics: nodes, jobs, users, resources"
    help.help = "Show help information"


# Show command
@click.command(
    context_settings=CONTEXT_SETTINGS_NO_HELP,
    epilog=get_resources_epilog("show")
    + "\nAlso: show drainedtres, show topoconf (use --help after the query name).",
)
@click.argument(
    "resource",
    required=False,
    metavar="RESOURCE",
)
@click.argument("field", required=False, nargs=-1)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--tree",
    "-T",
    is_flag=True,
    help="Show associations in hierarchical tree format",
)
@click.option(
    "--indent",
    default="  ",
    help="Indentation string for tree mode (default: two spaces)",
)
@click.option(
    "--help",
    "-h",
    is_flag=True,
    is_eager=True,
    callback=show_command_help,
    help="Show this message and exit.",
)
@click.option(
    "--list-fields",
    "-L",
    is_flag=True,
    help="List available profile fields for the resource",
)
@common_options
@click.pass_context
def show(
    ctx: click.Context,
    resource: Optional[str],
    field: Tuple[str, ...],
    verbose: bool,
    tree: bool = False,
    indent: str = "  ",
    list_fields: bool = False,
    style: Optional[str] = None,
    pretty: bool = False,
    json: bool = False,
    csv: bool = False,
    zebra: Optional[bool] = None,
    delimiter: Optional[str] = None,
    profile: Optional[str] = None,
    profile_str: Optional[str] = None,
    **kwargs,
) -> None:
    """Show information about Slurm resources (aliases: sh, s)."""
    # Handle --list-fields option
    if list_fields:
        if resource:
            canonical = resolve_resource_alias(resource)
            show_profile_help(canonical)
        else:
            show_all_profile_fields()
        return

    # Convert tuple to first element for backward compatibility
    # (for resources that expect a single field)
    first_field = field[0] if field else None
    if not resource:
        show_command_help(ctx, None, True)
        return

    canonical = resolve_resource_alias(resource)
    require_resource("show", canonical)

    # Handle command-level style overrides
    if pretty:
        style = "pretty"
    elif json:
        style = "json"
    elif csv:
        style = "csv"

    # Get final values (command-level overrides global)
    style = get_output_style(ctx, style)
    delimiter = get_delimiter(ctx, delimiter)
    zebra = get_zebra(ctx, zebra)
    force_update = get_force_update(ctx)
    profile = get_profile(ctx, profile)
    profile_str = get_profile_str(ctx, profile_str)
    if kwargs.get("header") or kwargs.get("header_flag") or kwargs.get("no_header"):
        apply_header_option(
            kwargs.get("header"), kwargs.get("header_flag"), kwargs.get("no_header")
        )
    if isinstance(field, str):
        field = (field,)
    dry_run = get_dry_run(ctx)
    local_job_filters = {"user", "account", "partition", "state", "name"}
    if dry_run:
        if is_profile_help(profile_str):
            show_profile_help(canonical)
            return
        if canonical not in RESOURCES:
            raise click.UsageError("Specify an explicit resource type for a dry run.")
        if canonical == "coordinators":
            _scontrol_output(
                ["sacctmgr", "show", "accounts", "withcoord", "--json"], verbose, True
            )
            return
        if canonical == "config":
            _scontrol_output(Config.show_command(style), verbose, True)
            return
        if canonical in Resource.CACHE_CMD:
            if canonical == "nodes" and any(is_node_filter(f) for f in field):
                raise click.UsageError("For a node preview, use explicit node names.")
            if canonical == "jobs":
                selectors = [
                    re.sub(r"^(?i:a)(user=|account=)", r"\1", f) for f in field
                ]
                if any(is_job_filter(f) for f in selectors) and not all(
                    f.partition("=")[0].lower() in local_job_filters and "=" in f
                    for f in selectors
                ):
                    raise click.UsageError(
                        "For a job preview, use job IDs or simple job filters."
                    )
            _scontrol_output(Resource.CACHE_CMD[canonical], verbose, True)
            return
        resource = canonical if canonical != "bads" else "bad"
    if canonical == "config":
        canonical_resource, field_result, data = canonical, field, {}
    else:
        canonical_resource, field_result, data = ensure_resource_name(
            resource, field, force_update
        )

    # Normalize field to tuple and recompute first_field
    # (ensure_resource_name may return a string when guessing resource type)
    if isinstance(field_result, str):
        field = (field_result,)
    else:
        field = field_result
    first_field = field[0] if field else None

    if not canonical_resource:
        console.print(
            f"[red]Unknown resource: {resource}[/red]\n"
            "Use 'slurm-cli resources' to see available resources."
        )
        return
    # Check for --profile-str=help
    if is_profile_help(profile_str):
        show_profile_help(canonical_resource)
        return

    # TODO: eliminate double checking of cached resource
    common = dict(
        style=style,
        delimiter=delimiter,
        zebra=zebra,
        profile=profile,
        profile_str=profile_str,
    )
    live = dict(common, force_cache_update=force_update)  # fetch their own data
    # name/field of a single item, only when one was given
    by_name = {"name": first_field} if first_field else {}
    by_field = {"field": first_field} if first_field else {}
    kind = canonical_resource

    native_queries = {
        "stats": ["sacctmgr", "--", "list", "stats"],
        "problems": ["sacctmgr", "--", "list", "problem"],
        "licenses": ["scontrol", "--", "show", "licenses"],
        "resources": ["sacctmgr", "--", "list", "resource"],
        "tres": ["sacctmgr", "--", "list", "tres"],
        "transactions": ["sacctmgr", "--", "list", "transaction"],
    }
    if kind in native_queries:
        _scontrol_output([*native_queries[kind], *field], verbose, dry_run)
    elif kind == "dump":
        raise click.UsageError(
            "Slurm has no dump-listing operation. To export accounting configuration, "
            "use sacctmgr dump CLUSTER file=PATH."
        )
    elif kind == "archive":
        raise click.UsageError(
            "Slurm has no archive-listing operation. "
            "See ArchiveDir in the slurmdbd configuration for the archive location."
        )
    elif kind[:4] == "conf":
        Config.show(
            data=data,
            style=style,
            delimiter=delimiter,
            profile=profile,
            profile_str=profile_str,
        )
    elif kind[:3] == "res":
        Reservation.show(**by_name, data=data, **common)
    elif kind[:4] == "part":
        Partition.show(**by_name, data=data, **common)
    elif kind[:4] == "user":
        User.show(**by_name, data=data, **common)
    elif kind[:4] == "node":
        # Node filters (partition=, state=, ...) support exclusions
        if field and any(is_node_filter(f) for f in field):
            resolved_nodes, _ = resolve_node_filters(list(field), verbose)
            if not resolved_nodes:
                console.print("[yellow]No nodes matched filters[/yellow]")
                return
            Node.show(
                data={k: v for k, v in data.items() if k in resolved_nodes}, **common
            )
        else:
            Node.show(**by_name, data=data, verbose=verbose, **common)
    elif kind[:3] == "qos":
        Qos.show(**by_field, **common)
    elif kind[:3] == "acc":
        Account.show(**by_field, tree=tree, **common)
    elif kind[:5] == "assoc":
        Association.show(**by_field, tree=tree, indent=indent, **common)
    elif kind[:5] == "coord":
        Coordinator.show(**by_field, **common)
    elif kind[:5] == "event":
        # Events support node filters (like nodes command)
        if field and any(is_node_filter(f) for f in field):
            if dry_run:
                raise click.UsageError("For an event preview, use explicit node names.")
            resolved_nodes, _ = resolve_node_filters(list(field), verbose)
            if not resolved_nodes:
                console.print("[yellow]No nodes matched filters[/yellow]")
                return
            Event.show(field=",".join(resolved_nodes), **live)
        else:
            Event.show(
                field=" ".join(field) if field else None, dry_run=dry_run, **live
            )
    elif kind == "runawayjobs":
        # sacctmgr offers to repair the records after listing them.
        if dry_run:
            _scontrol_output(
                ["sacctmgr", "--", "show", "runawayjobs", *field], verbose, True
            )
            return
        try:
            result = run_slurm(
                ["sacctmgr", "--", "show", "runawayjobs", *field],
                input="n\n",
                capture_output=True,
                text=True,
                check=True,
            )
        except FileNotFoundError:
            raise click.ClickException("sacctmgr not found")
        except subprocess.CalledProcessError as exc:
            raise click.ClickException((exc.stderr or "").strip() or str(exc))
        click.echo(result.stdout, nl=False)
    elif kind[:3] == "job":
        job_field: Any = first_field
        # auser=/aaccount= are user=/account= with completion limited to active ones
        field = tuple(re.sub(r"^(?i:a)(user=|account=)", r"\1", f) for f in field)
        if field and any(is_job_filter(f) for f in field):
            if all(
                f.partition("=")[0].lower() in local_job_filters and "=" in f
                for f in field
            ):
                # One table from scontrol data; unlike squeue it keeps
                # completed jobs that are still known to slurmctld
                job_field = list(field)
            else:
                resolved_jobs, _ = resolve_job_ids(list(field), verbose)
                if not resolved_jobs:
                    console.print("[yellow]No jobs matched filters[/yellow]")
                    return
                # One call for all IDs: one table, and the job cache is read once
                job_field = sorted(resolved_jobs)
        Job.show(field=job_field, **live)
    else:
        console.print(f"[red]Resource '{resource}' not found.[/red]")


# Update command
@click.command(
    context_settings=CONTEXT_SETTINGS_NO_HELP,
    epilog=get_resources_epilog("update"),
)
@click.argument(
    "resource",
    type=click.Choice(
        get_resource_choices() + ["tres", *RESOURCES["tres"]["aliases"]],
        case_sensitive=False,
    ),
    required=False,
    metavar="RESOURCE",
)
@click.argument("field", required=False)
@click.argument("value", required=False)
@click.argument("names", nargs=-1, required=False)
@click.option(
    "--accounting", is_flag=True, help="Edit completed-job KV metadata through sacctmgr"
)
@click.option("--cluster", help="Accounting cluster selector (requires --accounting)")
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    help="Skip confirmation prompts (same as global -y)",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be updated without making changes",
)
@click.option(
    "--list-fields",
    "-L",
    is_flag=True,
    help="List available fields for the resource",
)
@click.option(
    "--help",
    "-h",
    is_flag=True,
    is_eager=True,
    callback=show_command_help,
    help="Show this message and exit.",
)
@click.pass_context
def update(
    ctx: click.Context,
    resource: str,
    field: str,
    value: str,
    names: tuple,
    verbose: bool,
    yes: bool,
    dry_run: bool,
    list_fields: bool = False,
    accounting: bool = False,
    cluster: Optional[str] = None,
    **kwargs,
) -> None:
    """Update Slurm resource fields (aliases: u, edit, mod, modify)."""
    # Handle --list-fields option
    if list_fields:
        if resource:
            canonical = resolve_resource_alias(resource)
            show_profile_help(canonical)
        else:
            show_all_profile_fields()
        return

    # Combine local and global dry-run settings
    dry_run = get_dry_run(ctx, dry_run)

    # Combine local and global --yes options
    # skip_confirm = get_skip_confirm(
    #     ctx, yes
    # )  # noqa: F841 - for future use

    # Show help if no resource, field, or value is provided
    if not resource or not field or not value:
        show_command_help(ctx, None, True)
        return

    # Resolve resource alias to canonical name
    canonical_resource = resolve_resource_alias(resource)
    if accounting:
        if canonical_resource != "jobs":
            raise click.UsageError("--accounting is only supported for job metadata")
        assignments = list(names) if value.lower() == "set" else [value, *names]
        args = _accounting_job_metadata_args(field, assignments, cluster)
        if not features.supports(args):
            raise UnsupportedFeature(
                "Accounting job updates are unsupported or unchecked. Run slurm-cli recheck-features."
            )
        if not dry_run and not get_skip_confirm(ctx, yes):
            click.confirm(
                "Replace or clear the completed-job accounting metadata?", abort=True
            )
        _scontrol_output(args, verbose, dry_run)
        return
    if cluster is not None:
        raise click.UsageError("--cluster requires --accounting")
    if canonical_resource == "config":
        Config.update(field, verbose)
        return
    require_resource("update", canonical_resource)

    if canonical_resource == "tres":
        _scontrol_output(tres_update_args([field, value, *names]), verbose, dry_run)
        return

    features.require_write_options(
        (
            "sacctmgr"
            if canonical_resource in {"accounts", "associations", "users", "qos"}
            else "scontrol"
        ),
        [field, value, *names],
    )

    # Coordinators do not support update operation
    if canonical_resource[:5] == "coord":
        Coordinator.update()
        return

    # Parse additional arguments into key-value pairs
    update_options = {}
    # Include value if it's a key=value format
    if value and "=" in value:
        key, value_part = value.split("=", 1)
        update_options[key] = value_part
    if names:
        for arg in names:
            if "=" in arg:
                # Handle key=value format
                key, value_part = arg.split("=", 1)
                update_options[key] = value_part
            else:
                # Treat as a simple value
                update_options[arg] = None

    # Resolve node filters in options (e.g., nodes=partition=cpu)
    update_options = resolve_node_filters_in_options(update_options, verbose)
    if update_options is None:
        return  # Node filter matched nothing, abort

    # Special handling for accounts/associations/users/qos
    # with WHERE/SET syntax
    # Format: modify accounts key=value [...] set newkey=newvalue [...]
    if (
        canonical_resource[:3] == "acc"
        or canonical_resource[:5] == "assoc"
        or canonical_resource[:4] == "user"
        or canonical_resource[:3] == "qos"
    ) and "=" in field:
        # WHERE mode - collect all args and split on "set"
        all_args = [field, value] + list(names) if value else [field]
        where_conditions = []
        set_values = []
        found_set = False

        for arg in all_args:
            if arg and arg.lower() == "set":
                found_set = True
                continue
            if arg:
                if found_set:
                    set_values.append(arg)
                else:
                    where_conditions.append(arg)

        if not found_set or not set_values:
            console.print(
                "[red]WHERE mode requires 'set' keyword followed by "
                "values to set.[/red]"
            )
            console.print(
                f"Usage: modify {canonical_resource} key=value [...] set "
                "newkey=newvalue [...]"
            )
            return

        if canonical_resource[:5] == "assoc":
            Association.update(
                "",
                verbose,
                dry_run=dry_run,
                where_conditions=where_conditions,
                set_values=set_values,
            )
        elif canonical_resource[:4] == "user":
            User.update(
                "",
                verbose,
                dry_run=dry_run,
                where_conditions=where_conditions,
                set_values=set_values,
            )
        elif canonical_resource[:3] == "qos":
            Qos.update(
                "",
                verbose,
                dry_run=dry_run,
                where_conditions=where_conditions,
                set_values=set_values,
            )
        else:
            Account.update(
                "",
                verbose,
                dry_run=dry_run,
                where_conditions=where_conditions,
                set_values=set_values,
            )
        return

    # Build the update message
    if names:
        additional_args = " ".join(f"'{arg}'" for arg in names)
        if verbose and not dry_run:
            console.print(
                f"Updating {canonical_resource} {field} '{value}' " f"{additional_args}"
            )

        if canonical_resource[:4] == "part":
            Partition.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:4] == "node":
            # Resolve node filter if field is a filter expression
            if is_node_filter(field):
                resolved = resolve_nodes_value(field, verbose)
                if not resolved:
                    console.print(
                        f"[red]Error: Node filter '{field}' "
                        f"matched no nodes. Aborting.[/red]"
                    )
                    return
                field = resolved
            Node.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:4] == "user":
            User.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:3] == "qos":
            Qos.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:3] == "acc":
            Account.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:5] == "assoc":
            Association.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:3] == "res":
            Reservation.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:5] == "coord":
            Coordinator.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:3] == "job":
            # Resolve job filter if field is a filter expression
            if is_job_filter(field):
                job_ids, _ = resolve_job_ids([field], verbose)
                if not job_ids:
                    console.print(
                        f"[red]Error: Job filter '{field}' "
                        f"matched no jobs. Aborting.[/red]"
                    )
                    return
                for job_id in job_ids:
                    Job.update(
                        job_id,
                        verbose,
                        dry_run=dry_run,
                        **update_options,
                    )
            else:
                Job.update(field, verbose, dry_run=dry_run, **update_options)
        else:
            console.print(f"[red]Resource '{canonical_resource}' not found.[/red]")
    else:
        # Simple mode: modify accounts/associations NAME key=value
        extra_kwargs: Dict[str, Any] = (
            {value.split("=", 1)[0]: value.split("=", 1)[1]} if "=" in value else {}
        )
        if canonical_resource[:3] == "acc":
            Account.update(field, verbose, dry_run=dry_run, **extra_kwargs)
        elif canonical_resource[:5] == "assoc":
            Association.update(field, verbose, dry_run=dry_run, **extra_kwargs)
        elif canonical_resource[:3] == "qos":
            Qos.update(field, verbose, dry_run=dry_run, **extra_kwargs)
        elif canonical_resource[:4] == "user":
            User.update(field, verbose, dry_run=dry_run, **extra_kwargs)
        elif canonical_resource[:4] == "node":
            # Resolve node filter if field is a filter expression
            if is_node_filter(field):
                resolved = resolve_nodes_value(field, verbose)
                if not resolved:
                    console.print(
                        f"[red]Error: Node filter '{field}' "
                        f"matched no nodes. Aborting.[/red]"
                    )
                    return
                field = resolved
            Node.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:4] == "part":
            Partition.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:3] == "res":
            Reservation.update(field, verbose, dry_run=dry_run, **update_options)
        elif canonical_resource[:3] == "job":
            # Resolve job filter if field is a filter expression
            if is_job_filter(field):
                job_ids, _ = resolve_job_ids([field], verbose)
                if not job_ids:
                    console.print(
                        f"[red]Error: Job filter '{field}' "
                        f"matched no jobs. Aborting.[/red]"
                    )
                    return
                for job_id in job_ids:
                    Job.update(
                        job_id,
                        verbose,
                        dry_run=dry_run,
                        **update_options,
                    )
            else:
                Job.update(field, verbose, dry_run=dry_run, **update_options)
        else:
            # If no additional arguments, show general update message
            if dry_run:
                console.print(
                    f"[yellow]DRY RUN:[/yellow] Would update "
                    f"{canonical_resource} {field} '{value}'"
                )
            else:
                console.print(f"Updating {canonical_resource} {field} '{value}'")


# Create command
@click.command(
    context_settings=CONTEXT_SETTINGS_NO_HELP,
    epilog=get_resources_epilog("create"),
)
@click.argument(
    "resource",
    type=click.Choice(get_resource_choices(), case_sensitive=False),
    required=False,
    metavar="RESOURCE",
)
@click.argument("field", required=False)
# @click.argument("value", required=False)
@click.argument("names", nargs=-1, required=False)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be updated without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--force",
    "-f",
    is_flag=True,
    help="Skip confirmation prompts",
)
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    help="Skip confirmation prompts (alias for --force)",
)
@click.option(
    "--list-fields",
    "-L",
    is_flag=True,
    help="List available fields for the resource",
)
@click.option(
    "--help",
    "-h",
    is_flag=True,
    is_eager=True,
    callback=show_command_help,
    help="Show this message and exit.",
)
@click.pass_context
def create(
    ctx: click.Context,
    resource: str,
    field: str,
    # value: str,
    names: tuple,
    verbose: bool,
    dry_run: bool,
    force: bool,
    yes: bool,
    list_fields: bool = False,
    **kwargs,
) -> None:
    """Create Slurm resource fields (aliases: c, new, add)."""
    # Handle --list-fields option
    if list_fields:
        if resource:
            canonical = resolve_resource_alias(resource)
            show_profile_help(canonical)
        else:
            show_all_profile_fields()
        return

    # Show help if no resource, field, or value is provided
    if not resource or not field:
        # or not value:
        show_command_help(ctx, None, True)
        return

    # Combine local and global dry-run settings
    dry_run = get_dry_run(ctx, dry_run)

    # Resolve resource alias to canonical name
    canonical_resource = resolve_resource_alias(resource)
    require_resource("create", canonical_resource)

    # Parse additional arguments into key-value pairs
    create_options = {}
    if names:
        for arg in names:
            if "=" in arg:
                # Handle key=value format
                key, value_part = arg.split("=", 1)
                create_options[key] = value_part
            else:
                # Treat as a simple value
                create_options[arg] = None

    # Resolve node filters in options (e.g., nodes=partition=cpu)
    create_options = resolve_node_filters_in_options(create_options, verbose)
    if create_options is None:
        return  # Node filter matched nothing, abort

    features.require_write_options(
        (
            "sacctmgr"
            if canonical_resource in {"accounts", "associations", "users", "qos"}
            else "scontrol"
        ),
        ["create", *[f"{key}={value}" for key, value in create_options.items()]],
    )

    if names:
        additional_args = " ".join(f"'{arg}'" for arg in names)
    else:
        additional_args = None

    if verbose and not dry_run:
        console.print(f"Creating {canonical_resource} {field} " f"{additional_args}")

    if canonical_resource[:4] == "part":
        Partition.create(field, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:4] == "node":
        Node.create(field, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:4] == "user":
        # Support name= syntax: if field contains =, parse it as option
        user_name = field
        if "=" in field:
            key, value_part = field.split("=", 1)
            create_options[key] = value_part
            # Get name from options
            user_name = create_options.pop("name", None)
            if not user_name:
                console.print(
                    "[red]Error: User name required. Use 'name=' or "
                    "provide name as first argument.[/red]"
                )
                return

        # Check if account or wckey is specified
        skip_confirm = get_skip_confirm(ctx, yes, force)
        has_account = any(
            k.lower() in ("account", "defaultaccount") for k in create_options
        )
        has_wckey = any(k.lower() in ("wckey", "defaultwckey") for k in create_options)
        if not dry_run and not has_account and not has_wckey:
            console.print(
                "[yellow]Warning: Neither 'account' nor 'wckey' "
                "is specified.[/yellow]"
            )
            console.print(
                "[yellow]User creation will likely fail without "
                "an account association.[/yellow]"
            )
            if not skip_confirm:
                if not confirm_single_key("Do you want to continue?"):
                    console.print("Aborted.")
                    return

        User.create(user_name, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:3] == "qos":
        Qos.create(field, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:3] == "acc":
        Account.create(field, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:3] == "res":
        Reservation.create(field, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:5] == "coord":
        if names[:2] == "-h" or names == "help":
            print_help("create coordinator", ctx)
            return
        # Parse first arg if it's a key=value
        if "=" in field:
            key, value_part = field.split("=", 1)
            create_options[key] = value_part
            user_name = None
        else:
            user_name = field

        # Get user from options if not set from positional arg
        # Handle name= or user= keys
        if not user_name:
            user_name = create_options.pop("name", None) or create_options.pop(
                "user", None
            )

        Coordinator.create(user_name, verbose, dry_run=dry_run, **create_options)
    elif canonical_resource[:5] == "assoc":
        # Parse first arg if it's a key=value
        if "=" in field:
            key, value_part = field.split("=", 1)
            create_options[key] = value_part
            user_name = None
        else:
            user_name = field

        # Get name from options if not set from positional arg
        # Accept both name= and user= as the username
        if not user_name:
            user_name = create_options.pop("name", None) or create_options.pop(
                "user", None
            )

        if not user_name:
            console.print(
                "[red]Error: User name required. Use 'name=' or 'user=' "
                "or provide name as first argument.[/red]"
            )
            return
        Association.create(user_name, verbose, dry_run=dry_run, **create_options)
    else:
        console.print(f"[red]Resource '{canonical_resource}' not found.[/red]")


# delete command
@click.command(
    context_settings=CONTEXT_SETTINGS_NO_HELP,
    epilog=get_resources_epilog("delete"),
)
@click.argument(
    "resource",
    type=click.Choice(get_resource_choices(), case_sensitive=False),
    required=False,
    metavar="RESOURCE",
)
@click.argument("names", nargs=-1, required=False)
@click.option(
    "--name",
    "-n",
    help="Name of the resource to delete (alternative to positional argument)",
)
@click.option(
    "--force",
    "-f",
    is_flag=True,
    help="Force deletion without confirmation",
)
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    help="Skip confirmation prompts (same as global -y)",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be deleted without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--list-fields",
    "-L",
    is_flag=True,
    help="List available fields for the resource",
)
@click.option(
    "--help",
    "-h",
    is_flag=True,
    is_eager=True,
    callback=show_command_help,
    help="Show this message and exit.",
)
@click.pass_context
def delete(
    ctx: click.Context,
    resource: str,
    names: tuple,
    name: Optional[str],
    force: bool,
    yes: bool,
    dry_run: bool,
    verbose: bool,
    list_fields: bool = False,
    **kwargs,
) -> None:  # noqa: E501
    """Delete Slurm resources (aliases: del, d, remove, rem, rm)."""
    # Handle --list-fields option
    if list_fields:
        if resource:
            canonical = resolve_resource_alias(resource)
            show_profile_help(canonical)
        else:
            show_all_profile_fields()
        return

    # Resolve resource alias to canonical name
    if not resource:
        show_command_help(ctx, None, True)
        return

    # Combine local and global dry-run settings
    dry_run = get_dry_run(ctx, dry_run)

    # Combine local and global --yes/--force options
    skip_confirm = get_skip_confirm(ctx, yes, force)

    canonical_resource = resolve_resource_alias(resource)
    require_resource("delete", canonical_resource)

    # Handle multiple names - prioritize positional names over --name option
    if names:
        resource_names = list(names)
    elif name:
        resource_names = [name]
    else:
        resource_names = []

    # Special handling for associations - all args are filter conditions
    if canonical_resource == "associations":
        if not resource_names:
            console.print(
                "[red]No conditions specified. Use key=value pairs "
                "(e.g., user=john partition=batch)[/red]"
            )
            return

        # All names are filter conditions for associations
        conditions_str = " ".join(resource_names)

        if (
            not dry_run
            and not skip_confirm
            and not confirm_single_key(
                f"Are you sure you want to delete associations "
                f"where {conditions_str}?"
            )
        ):
            console.print("[red]Operation cancelled.[/red]")
            raise click.Abort()

        Association.delete(resource_names, dry_run=dry_run, force=True)
        return

    # Special handling for coordinators - require name= and account=
    if canonical_resource[:5] == "coord":
        if not resource_names:
            show_resource_help("delete", "coordinators")
            return

        # Parse coordinator delete options from all args
        coord_opts = {}
        for arg in resource_names:
            if arg and "=" in arg:
                k, v = arg.split("=", 1)
                coord_opts[k] = v

        account = coord_opts.get("account")
        user = coord_opts.get("name") or coord_opts.get("user")

        if not account or not user:
            show_resource_help("delete", "coordinators")
            return

        if (
            not dry_run
            and not skip_confirm
            and not confirm_single_key(
                f"Delete coordinator '{user}' from account '{account}'?"
            )
        ):
            console.print("[red]Operation cancelled.[/red]")
            raise click.Abort()

        Coordinator.delete(
            account=account,
            names=[user],
            verbose=verbose,
            dry_run=dry_run,
        )
        return

    # Special handling for jobs - collect all job IDs first
    if canonical_resource[:3] == "job":
        if not resource_names or resource_names == [None]:
            # No job IDs or filters specified - show help
            show_resource_help("delete", "jobs")
            return

        # Use job_filter to resolve all arguments to job IDs
        args = [n for n in resource_names if n]
        job_ids, user_filters = resolve_job_ids(args, verbose)

        # Sort job IDs for consistent display
        sorted_job_ids = sorted(job_ids, key=lambda x: int(x.split("_")[0]))

        # Check if any jobs were found
        if not sorted_job_ids and not user_filters:
            console.print(
                "[yellow]No jobs found matching the specified filter(s).[/yellow]"
            )
            return

        # Confirmation
        if not dry_run and not skip_confirm:
            confirm_parts = []
            if user_filters:
                confirm_parts.append(f"ALL jobs for user(s): {', '.join(user_filters)}")
            if sorted_job_ids:
                confirm_parts.append(
                    f"{len(sorted_job_ids)} job(s): " f"{', '.join(sorted_job_ids)}"
                )
            if confirm_parts:
                if not confirm_single_key(f"Cancel {' and '.join(confirm_parts)}?"):
                    console.print("[red]Operation cancelled.[/red]")
                    raise click.Abort()

        # Cancel by user (scancel -u USER)
        for user in user_filters:
            if not dry_run:
                console.print(f"[yellow]Cancelling ALL jobs for user: {user}[/yellow]")
            Job._cancel_by_user(user, verbose=verbose, dry_run=dry_run)

        # Cancel specific job IDs
        if sorted_job_ids:
            Job._cancel_jobs(sorted_job_ids, verbose=verbose, dry_run=dry_run)
        return

    # Standard handling for other resources
    if not resource_names:
        raise click.UsageError("Specify at least one name to delete.")

    if (
        not dry_run
        and not skip_confirm
        and not confirm_single_key(
            f"Are you sure you want to delete {canonical_resource}?"
        )
    ):
        console.print("[red]Operation cancelled.[/red]")
        raise click.Abort()

    for rname in resource_names:
        if canonical_resource[:3] == "qos":
            Qos.delete(rname, verbose=verbose, dry_run=dry_run)
        elif canonical_resource[:4] == "user":
            User.delete(rname, verbose=verbose, dry_run=dry_run)
        elif canonical_resource[:3] == "acc":
            Account.delete(rname, dry_run=dry_run)
        elif canonical_resource[:3] == "res":
            Reservation.delete(rname, dry_run=dry_run)
        elif canonical_resource[:4] == "part":
            Partition.delete(rname, dry_run=dry_run)
        elif canonical_resource[:4] == "node":
            Node.delete(rname, verbose=verbose, dry_run=dry_run)
        else:
            raise click.UsageError(
                f"Deletion is unsupported for '{canonical_resource}'."
            )


# autocomplete command
@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("word", default="")
@click.option(
    "--max-cost",
    "-m",
    default=3,
    help="Maximum edit distance for fuzzy matching",
)
@click.option(
    "--size",
    "-s",
    default=3,
    help="Maximum number of suggestions to return",
)
def autocomplete(word: str, max_cost: int, size: int) -> None:
    """Print bash autocomplete function."""
    print_autocomplete_script(main)


# skill command
@click.command(context_settings=CONTEXT_SETTINGS)
def skill() -> None:
    """Print the Claude Code skill file for slurm-cli.

    \b
    Save it as a skill so Claude knows how to build slurm-cli commands:
      mkdir -p ~/.claude/skills/slurm-cli
      slurm-cli skill > ~/.claude/skills/slurm-cli/SKILL.md
    For one project only, use .claude/skills/slurm-cli/SKILL.md instead.

    \b
    Other harnesses: same SKILL.md layout in their skills directory:
      Gemini CLI               ~/.gemini/skills/slurm-cli/SKILL.md
      Universal                ~/.agents/skills/slurm-cli/SKILL.md
    Or, for tools without skills, append it to their instruction file
    (the leading front matter block is harmless):
      Codex CLI, many others   slurm-cli skill >> AGENTS.md
      GitHub Copilot           slurm-cli skill >> .github/copilot-instructions.md
      Aider                    slurm-cli skill > slurm-cli.md; aider --read slurm-cli.md
    Anything else: paste the output into the system prompt or rules.
    """
    click.echo(
        files("slurm_cli").joinpath("slurm-cli-skill.md").read_text("utf-8"),
        nl=False,
    )


# resources command
@click.command(context_settings=CONTEXT_SETTINGS)
@common_options
@click.pass_context
def list_resources(
    ctx: click.Context,
    style: Optional[str] = None,
    pretty: bool = False,
    json: bool = False,
    csv: bool = False,
    zebra: Optional[bool] = None,
    delimiter: Optional[str] = None,
    **kwargs,
) -> None:
    """List all available resource types and their fields
    ."""
    zebra = get_zebra(ctx, zebra)
    table = Table(
        title="Available Slurm Resources",
        box=SIMPLE_HEAVY,
        pad_edge=False,
        padding=(0, 0),
        row_styles=get_row_styles(zebra),
    )
    table.add_column("Resource Type", style="cyan", no_wrap=True)
    table.add_column("Available Fields", style="green")
    table.add_column("Operations", style="yellow")

    routes = ROUTES["get-set"]
    if isinstance(routes, dict):
        for resource_type, fields in routes.items():
            if isinstance(fields, dict):
                field_list = ", ".join(fields.keys()) if fields else "N/A"
            else:
                field_list = "N/A"
            operations: List[str] = []
            if (
                isinstance(ROUTES["get-set"], dict)
                and resource_type in ROUTES["get-set"]
            ):
                operations.append("get/set")
            if isinstance(ROUTES["create"], dict) and resource_type in ROUTES["create"]:
                operations.append("create")
            if isinstance(ROUTES["create"], dict) and resource_type in ROUTES["create"]:
                operations.append("delete")

            table.add_row(resource_type, field_list, ", ".join(operations))
        for field in [
            "problems",
            "stats",
            "events",
            "runawayjobs",
            "transactions",
        ]:
            table.add_row(field, "N/A", "get/set")

        if features.supports_tres_update():
            table.add_row(
                "tres",
                "TresName, NodeName, Action, Index, Uuid, Count, Reason",
                "update",
            )

    console.print(table)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def version(ctx: click.Context, verbose: bool = False) -> None:
    """Show version information."""
    if get_dry_run(ctx):
        _scontrol_output(["scontrol", "version"], verbose, True)
        return
    _version = __version__
    console.print(f"[bold blue]slurm-cli:[/] Slurm CLI v{_version}")
    console.print("A CLI tool for Slurm cluster management")

    # Get slurmctld version
    try:
        result = run_slurm(
            ["scontrol", "version"],
            capture_output=True,
            text=True,
            check=True,
        )
        console.print(f"\n[dim]{result.stdout.strip()}[/dim]")
    except UnsupportedFeature as e:
        if verbose:
            console.print(f"[yellow]{e}[/yellow]")
    except subprocess.CalledProcessError as e:
        if verbose:
            console.print(f"[red]Error getting Slurm version: {e}[/red]")
    except FileNotFoundError:
        if verbose:
            console.print("[yellow]scontrol not found[/yellow]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.pass_context
def reconfigure(
    ctx: click.Context, verbose: bool = False, dry_run: bool = False
) -> None:
    """Reconfigure slurmctld (aliases: reconf, confreload).

    Forces slurmctld to re-read its configuration file.
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "reconfigure"]

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print("[green]Reconfigure command sent successfully[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.pass_context
def ping(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Ping slurmctld.

    Checks if the Slurm controller is responding.
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "ping"]

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.pass_context
def takeover(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Take over as primary slurmctld.

    Causes the backup slurmctld to take over as the primary controller.
    This command should only be run on a backup controller.
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "takeover"]

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print("[green]Takeover command sent successfully[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.argument("filename", required=False, default=None)
@click.pass_context
def write_config(
    ctx: click.Context,
    verbose: bool = False,
    dry_run: bool = False,
    filename: Optional[str] = None,
) -> None:
    """Write Slurm configuration file.

    Generates a new configuration file from the current cluster state.
    The generated file can be reviewed before applying it with scontrol update_config.

    Args:
        filename: Output file path (default: /var/lib/slurmd/cluster.conf)
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "write", "config"]

    if filename:
        args.append(filename)

    _scontrol_output(args, verbose, dry_run)
    if not dry_run:
        console.print("[green]Write config command sent successfully[/green]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.argument(
    "level",
    required=False,
    default=None,
)
@click.pass_context
def schedloglevel(
    ctx: click.Context,
    verbose: bool = False,
    dry_run: bool = False,
    level: Optional[str] = None,
) -> None:
    """Set scheduler log level.

    Sets the scheduler log level for the cluster.

    \b
    Allowed values: 1, 0, yes, no, y, n, on, off

    Args:
        level: Log level value (default: uses current setting)

    Examples:
      slurm-cli schedloglevel 1
      slurm-cli schedloglevel yes
      slurm-cli schedloglevel --dry-run 0
    """
    dry_run = get_dry_run(ctx, dry_run)

    # Build command arguments
    args = ["scontrol", "schedloglevel"]

    if level is not None:
        args.append(level)

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print("[green]Scheduler log level command sent successfully[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.argument(
    "level",
    required=True,
)
@click.argument("nodes", nargs=-1, required=False)
@click.pass_context
def setdebug(
    ctx: click.Context,
    level: str,
    nodes: Tuple[str, ...] = (),
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Set slurmctld/slurmd debug level (aliases: sd).

    Sets the debug log level for slurmctld or individual slurmd daemons.

    \b
    Allowed levels: quiet fatal error info verbose debug debug2 debug3 debug4 debug5

    \b
    The optional nodes argument accepts a nodelist or node filters:
      nodes=node001          - specific node(s)
      nodes=partition=gpu    - all nodes in partition gpu
      nodes=state=idle       - all idle nodes

    \b
    Examples:
      slurm-cli setdebug debug
      slurm-cli setdebug info nodes=node001
      slurm-cli setdebug verbose nodes=partition=gpu
      slurm-cli setdebug debug --dry-run
    """
    dry_run = get_dry_run(ctx, dry_run)

    valid_levels = {
        "quiet",
        "fatal",
        "error",
        "info",
        "verbose",
        "debug",
        "debug2",
        "debug3",
        "debug4",
        "debug5",
    }
    if level.lower() not in valid_levels:
        console.print(
            f"[red]Error: Invalid level '{level}'. "
            f"Allowed: {', '.join(sorted(valid_levels))}[/red]"
        )
        return

    # Build base command
    args = ["scontrol", "setdebug", level.lower()]

    # Parse optional nodes= argument
    nodes_list = list(nodes)
    nodes_value = None
    for arg in nodes_list:
        if arg.lower().startswith("nodes="):
            nodes_value = arg.split("=", 1)[1]
            break

    if nodes_value:
        # Resolve filter expressions to actual nodelist if needed
        if is_node_filter(nodes_value):
            resolved_nodes, _ = resolve_node_filters([nodes_value], verbose)
            if not resolved_nodes:
                console.print(
                    f"[red]Error: Node filter '{nodes_value}' "
                    f"matched no nodes[/red]"
                )
                return
            nodelist = ",".join(sorted(resolved_nodes))
        else:
            nodelist = nodes_value
        args.append(f"nodes={nodelist}")

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print("[green]Debug level set successfully[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.pass_context
def bbstat(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Show burst buffer status (aliases: bbs).

    Displays current burst buffer status from slurmctld.

    Examples:
      slurm-cli bbstat
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "show", "bbstat"]

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


SETDEBUGFLAGS_FLAGS = [
    "Accrue",
    "Agent",
    "AuditRPCs",
    "Backfill",
    "BackfillMap",
    "BurstBuffer",
    "Cgroup",
    "CPU_Bind",
    "CpuFrequency",
    "Data",
    "DBD_Agent",
    "Dependency",
    "Elasticsearch",
    "Energy",
    "Federation",
    "FrontEnd",
    "Gang",
    "Gres",
    "GLOB_SILENCE",
    "Hetjob",
    "JobAccountGather",
    "JobComp",
    "JobContainer",
    "License",
    "Network",
    "NetworkRaw",
    "NO_CONF_HASH",
    "NodeFeatures",
    "Power",
    "Priority",
    "Profile",
    "Protocol",
    "Reservation",
    "Route",
    "Script",
    "SelectType",
    "Steps",
    "Switch",
    "TLS",
    "TraceJobs",
    "Triggers",
    "WorkQueue",
]
_SETDEBUGFLAGS_LOWER = {f.lower(): f for f in SETDEBUGFLAGS_FLAGS}


@click.command(
    context_settings={
        **CONTEXT_SETTINGS,
        "ignore_unknown_options": True,
    }
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.argument("flags", nargs=-1, type=click.UNPROCESSED)
@click.pass_context
def setdebugflags(
    ctx: click.Context,
    flags: Tuple[str, ...] = (),
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Set slurmctld/slurmd debug flags (aliases: sdf).

    Each flag must be prefixed with '+' (enable) or '-' (disable).
    The optional nodes= argument restricts the change to specific nodes
    (accepts a nodelist or a node filter expression).

    \b
    Available flags:
      Accrue, Agent, AuditRPCs, Backfill, BackfillMap, BurstBuffer,
      Cgroup, CPU_Bind, CpuFrequency, Data, DBD_Agent, Dependency,
      Elasticsearch, Energy, Federation, FrontEnd, Gang, GLOB_SILENCE,
      Gres, Hetjob, JobAccountGather, JobComp, JobContainer, License,
      Network, NetworkRaw, NO_CONF_HASH, NodeFeatures, Power, Priority,
      Profile, Protocol, Reservation, Route, Script, SelectType, Steps,
      Switch, TLS, TraceJobs, Triggers, WorkQueue

    \b
    Examples:
      slurm-cli setdebugflags +Backfill +Agent
      slurm-cli setdebugflags -Backfill +Agent nodes=node001
      slurm-cli setdebugflags +Backfill nodes=partition=gpu
    """
    dry_run = get_dry_run(ctx, dry_run)

    args = ["scontrol", "setdebugflags"]
    nodes_value = None

    for arg in flags:
        if arg.lower().startswith("nodes="):
            nodes_value = arg.split("=", 1)[1]
        elif arg.startswith("+") or arg.startswith("-"):
            prefix = arg[0]
            flag_name = arg[1:]
            canonical = _SETDEBUGFLAGS_LOWER.get(flag_name.lower())
            if canonical is None:
                console.print(
                    f"[red]Error: Unknown flag '{flag_name}'. "
                    f"Valid flags: {', '.join(SETDEBUGFLAGS_FLAGS)}[/red]"
                )
                return
            args.append(f"{prefix}{canonical}")
        else:
            console.print(
                f"[red]Error: '{arg}' must start with '+' or '-', "
                f"or be 'nodes=...'[/red]"
            )
            return

    if nodes_value is not None:
        if is_node_filter(nodes_value):
            resolved_nodes, _ = resolve_node_filters([nodes_value], verbose)
            if not resolved_nodes:
                console.print(
                    f"[red]Error: Node filter '{nodes_value}' matched no nodes[/red]"
                )
                return
            nodelist = ",".join(sorted(resolved_nodes))
        else:
            nodelist = nodes_value
        args.append(f"nodes={nodelist}")

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(args, capture_output=True, text=True, check=True)
        if result.stdout:
            console.print(result.stdout.strip())
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


def _scontrol_job_list(
    args: List[str], job_ids: List[str], verbose: bool, dry_run: bool
) -> None:
    """Batch selected jobs, splitting only when the OS rejects the exec size."""
    try:
        _scontrol_output([*args, ",".join(job_ids)], verbose, dry_run)
    except click.ClickException as exc:
        cause = exc.__cause__
        if not (
            isinstance(cause, OSError)
            and cause.errno == errno.E2BIG
            and len(job_ids) > 1
        ):
            raise
        middle = len(job_ids) // 2
        _scontrol_job_list(args, job_ids[:middle], verbose, dry_run)
        _scontrol_job_list(args, job_ids[middle:], verbose, dry_run)


def _scontrol_simple(cmd_name: str, verbose: bool, dry_run: bool) -> None:
    """Run a simple scontrol show query."""
    _scontrol_output(["scontrol", "show", cmd_name], verbose, dry_run)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("partitions", nargs=-1)
@click.option("--users", "-u", is_flag=True, help="Per-user job counts")
@click.option("--accounts", "-a", is_flag=True, help="Per-account job counts")
@click.option("--states", "-s", is_flag=True, help="Detailed node/job states")
@click.option(
    "--by-user",
    "-U",
    is_flag=True,
    help="User-centric view: jobs by state group per user, split by partition",
)
@common_options
@click.pass_context
def pstats(
    ctx: click.Context,
    partitions: Tuple[str, ...],
    users: bool = False,
    accounts: bool = False,
    states: bool = False,
    by_user: bool = False,
    profile_str: Optional[str] = None,
    profile: Optional[str] = None,
    delimiter: Optional[str] = None,
    zebra: Optional[bool] = None,
    csv: bool = False,
    json: bool = False,
    pretty: bool = False,
    style: Optional[str] = None,
    header: Optional[str] = None,
    header_flag: bool = False,
    no_header: bool = False,
) -> None:
    """Partition statistics: node states, jobs, users, CPU/GPU/memory usage.

    Optionally restrict to the given PARTITIONS. Data is always fetched live.
    """
    style = style or ("json" if json else "csv" if csv else None)
    style = get_output_style(ctx, style)
    profile_str = get_profile_str(ctx, profile_str)
    if is_profile_help(profile_str):
        show_profile_help("pstats")
        return
    if get_dry_run(ctx):
        for name in ("nodes", "jobs", "partitions"):
            _scontrol_output(Resource.CACHE_CMD[name], False, True)
        return
    if header or header_flag or no_header:
        apply_header_option(header, header_flag, no_header)
    columns, styles, template, sort_field, sort_asc = get_profile_config(
        get_profile(ctx, profile), "pstats", profile_str
    )
    mode, titles = get_header_config(
        get_profile(ctx, profile),
        "pstats",
        profile_str,
        USER_HEADERS if by_user else PSTATS_HEADERS,
    )
    nodes = Resource.cached_resource("nodes", True) or {}
    jobs = (Resource.cached_resource("jobs", True) or {}).get("jobs", [])
    parts = Resource.cached_resource("partitions", True) or {}
    if by_user:
        ustats = user_stats(jobs, list(partitions))
        if style == "json":
            import json as jsonlib

            console.print_json(jsonlib.dumps(ustats, indent=2))
            return
        # a "partition" field asks for one row per partition+user pair
        used = columns if isinstance(columns, list) else []
        used = used + (extract_fields_from_template(template) if template else [])
        urows = sort_data(user_rows(ustats, "partition" in used), sort_field, sort_asc)
        ucols = user_columns(urows) if columns in (None, "*") else columns
        # partition names are fields too; their title is the name itself
        known = set(USER_HEADERS) | set(PSTATS_HEADERS) | set(FIELDS)
        titles = {**{c: f"{c}|{c}" for c in ucols if c not in known}, **titles}
        if style == "csv":
            for line in csv_lines(
                urows, ucols, get_delimiter(ctx, delimiter), titles, mode
            ):
                print(line)
        else:
            print_user_stats(
                urows, ucols, template, styles, get_zebra(ctx, zebra), mode, titles
            )
        return
    stats = compute_stats(nodes, jobs, parts, list(partitions))
    columns = DEFAULT_PSTATS_COLUMNS if columns in (None, "*") else columns
    rows = sort_data(flat_rows(stats), sort_field, sort_asc)
    if style == "json":
        import json as jsonlib

        console.print_json(jsonlib.dumps(to_plain(stats), indent=2, default=list))
    elif style == "csv":
        for line in csv_lines(
            rows, columns, get_delimiter(ctx, delimiter), titles, mode
        ):
            print(line)
    else:
        print_stats(
            stats, rows, columns, template, styles, users, accounts, states,
            get_zebra(ctx, zebra), mode, titles,
        )  # fmt: skip


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def burstbuffer(
    ctx: click.Context, verbose: bool = False, dry_run: bool = False
) -> None:
    """Show burst buffer information."""
    _scontrol_simple("burstbuffer", verbose, get_dry_run(ctx) or dry_run)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def daemons(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Show running Slurm daemons."""
    _scontrol_simple("daemons", verbose, get_dry_run(ctx) or dry_run)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def dwstat(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Show DataWarp/burst buffer status."""
    _scontrol_simple("dwstat", verbose, get_dry_run(ctx) or dry_run)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def topology(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Show network topology information."""
    _scontrol_simple("topology", verbose, get_dry_run(ctx) or dry_run)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("selectors", nargs=-1)
@click.option("--exact", is_flag=True, help="Report drained devices separately")
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def drainedtres(
    ctx: click.Context,
    selectors: Tuple[str, ...],
    exact: bool,
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Show drained TRES, optionally filtered by TresName= and NodeName=."""
    for selector in selectors:
        key, sep, value = selector.partition("=")
        if key.lower() not in {"tresname", "nodename"} or not sep or not value:
            raise click.BadParameter("Use TresName=VALUE or NodeName=VALUE")
    args = [
        "scontrol",
        *(["--exact"] if exact else []),
        "show",
        "drainedtres",
        *selectors,
    ]
    _scontrol_output(args, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def topoconf(ctx: click.Context, verbose: bool = False, dry_run: bool = False) -> None:
    """Show running topology configuration in its native format."""
    _scontrol_output(
        ["scontrol", "show", "topoconf"], verbose, get_dry_run(ctx, dry_run)
    )


def _scontrol_local(
    command: str, node_name: Optional[str], verbose: bool, dry_run: bool
) -> None:
    """Run a local step-inspection command, preserving its native output."""
    args = ["scontrol", command]
    if node_name is not None:
        args.append(node_name)
    _scontrol_output(args, verbose, dry_run)


def _scontrol_output(args: List[str], verbose: bool, dry_run: bool) -> None:
    """Preserve native query output, including configuration indentation."""
    if not features.supports(args):
        raise UnsupportedFeature(
            "This Slurm query or option is unsupported or unchecked. "
            "Run slurm-cli recheck-features."
        )
    quoted = args[0] == "sbatch" or args[:4] == ["sacctmgr", "-i", "modify", "job"]
    command = shlex.join(args) if quoted else " ".join(args)
    if dry_run:
        ctx = click.get_current_context(silent=True)
        if ctx is not None and ctx.find_root().params.get("inspect_commands"):
            click.echo(f"Slurm: {shlex.join(args)}", err=True)
        elif quoted:
            click.echo(f"DRY RUN: {command}")
        else:
            console.print(f"[yellow]DRY RUN:[/yellow] {command}")
        return
    if verbose:
        console.print(f"[dim]Running: {command}[/dim]")
    try:
        result = run_slurm(args, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise click.ClickException((exc.stderr or "").strip() or str(exc)) from exc
    except FileNotFoundError as exc:
        raise click.ClickException(f"{args[0]} not found") from exc
    click.echo(result.stdout, nl=False)


def _accounting_job_metadata_args(
    job_ids: str, assignments: List[str], cluster: Optional[str]
) -> List[str]:
    """Scope accounting edits explicitly, without consulting live job records."""
    if not re.fullmatch(r"[1-9][0-9]*(?:,[1-9][0-9]*)*", job_ids):
        raise click.BadParameter("Accounting updates require explicit numeric job IDs")
    if (
        len(assignments) != 1
        or assignments[0].partition("=")[0].lower() != "kv"
        or "=" not in assignments[0]
    ):
        raise click.BadParameter(
            "Accounting updates require exactly one KV=JSON assignment; use KV= to clear"
        )
    args = ["sacctmgr", "-i", "modify", "job", "where", f"JobID={job_ids}"]
    if cluster is not None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:,[A-Za-z0-9_.-]+)*", cluster):
            raise click.BadParameter("Specify a nonempty accounting cluster name")
        args.append(f"Cluster={cluster}")
    args.extend(["set", "KV=" + assignments[0].partition("=")[2]])
    features.require_write_options("sacctmgr", args[1:])
    return args


@click.command(context_settings={**CONTEXT_SETTINGS, "allow_interspersed_args": False})
@click.option(
    "--kv", help="JSON metadata object attached at submission; empty gives no document"
)
@click.option("--dry-run", is_flag=True, help="Show command without submitting")
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.argument("script", type=click.Path(exists=True, dir_okay=False, readable=True))
@click.argument("script_args", nargs=-1, type=click.UNPROCESSED)
@click.pass_context
def sbatch(
    ctx: click.Context,
    kv: Optional[str],
    dry_run: bool,
    verbose: bool,
    script: str,
    script_args: tuple,
) -> None:
    """Submit SCRIPT, preserving native output (alias: submit).

    Put wrapper options before SCRIPT; remaining words are script arguments.
    Scheduling settings use native #SBATCH directives or Slurm environment
    variables. This wrapper does not submit interactive srun/salloc allocations.
    """
    args = ["sbatch"]
    if kv is not None:
        args.append(f"--kv={kv}")
    args.extend(["--", script, *script_args])
    features.require_write_options("sbatch", args[1:])
    _scontrol_output(args, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option(
    "--format", "-o", "fields", help="Comma-separated native accounting fields"
)
@click.option("--jobs", "-j", help="Job or step IDs, separated by commas")
@click.option("--starttime", "-S", help="Start of the accounting time window")
@click.option("--endtime", "-E", help="End of the accounting time window")
@click.option("--user", "-u", help="User names or IDs, separated by commas")
@click.option("--parsable2", "-P", is_flag=True, help="Native pipe-delimited output")
@click.option("--noheader", "-n", is_flag=True, help="Omit native column headers")
@click.option(
    "--kv", is_flag=True, help="Retrieve JSON metadata for explicitly selected jobs"
)
@click.option(
    "--list-fields", is_flag=True, help="List fields from the saved client check"
)
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def sacct(
    ctx: click.Context,
    fields: Optional[str],
    jobs: Optional[str],
    starttime: Optional[str],
    endtime: Optional[str],
    user: Optional[str],
    parsable2: bool,
    noheader: bool,
    kv: bool,
    list_fields: bool,
    verbose: bool,
    dry_run: bool,
) -> None:
    """Report job and step accounting, preserving native sacct output.

    Fields and options follow the saved client capability check. Without
    --format, sacct uses its native default format and environment settings.
    """
    if kv and not (jobs and jobs.strip()):
        raise click.UsageError("--kv requires --jobs with explicit job IDs")
    if list_fields:
        available = supported_sacct_fields()
        if not available:
            raise UnsupportedFeature(
                "sacct fields are unchecked. Run slurm-cli recheck-features."
            )
        for field in available:
            click.echo(f"{field}\t{SACCT_FIELDS.get(field, '')}".rstrip())
        return
    args = ["sacct"]
    if fields is not None:
        args.append(f"--format={select_sacct_fields(fields)}")
    for key, value in (
        ("jobs", jobs),
        ("starttime", starttime),
        ("endtime", endtime),
        ("user", user),
    ):
        if value is not None:
            args.append(f"--{key}={value}")
    if parsable2:
        args.append("--parsable2")
    if noheader:
        args.append("--noheader")
    if kv:
        args.append("--kv")
    _scontrol_output(args, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument(
    "filename",
    type=click.Path(exists=True, dir_okay=False, readable=True),
    metavar="FILE",
)
@click.option(
    "--declarative",
    is_flag=True,
    help="Match listed entities to the file, resetting omitted limits (Slurm 26.11+)",
)
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation")
@click.option("--dry-run", is_flag=True, help="Show command without importing")
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.pass_context
def load(
    ctx: click.Context,
    filename: str,
    declarative: bool,
    yes: bool,
    dry_run: bool,
    verbose: bool,
) -> None:
    """Import a native sacctmgr accounting configuration file.

    Default loading retains native legacy behavior. --declarative reconciles
    listed entities in place, resets omitted limits, and leaves unlisted
    entities alone. Failures can leave partial changes already committed.
    FILE syntax is validated by Slurm; --dry-run only previews the command.
    """
    args = ["sacctmgr", "-i", "load", f"file={filename}"]
    if declarative:
        args.append("declarative")
    if not features.supports(args):
        raise UnsupportedFeature(
            "Accounting load is unsupported or unchecked; declarative mode "
            "requires a detected Slurm 26.11+ client. "
            "Run slurm-cli recheck-features."
        )
    command = shlex.join(args)
    if get_dry_run(ctx, dry_run):
        features.preview_slurm(args)
        return
    if not get_skip_confirm(ctx, yes):
        message = "Load accounting configuration?"
        if declarative:
            message = (
                "Declarative import resets omitted limits for listed entities; "
                "failures can leave partial changes committed. Apply this file?"
            )
        click.confirm(message, abort=True)
    if verbose:
        click.echo(f"Running: {command}", err=True)
    try:
        result = run_slurm(args, check=False)
    except OSError as exc:
        raise click.ClickException(
            "sacctmgr not found" if isinstance(exc, FileNotFoundError) else str(exc)
        ) from exc
    ctx.exit(result.returncode if result.returncode >= 0 else 128 - result.returncode)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("job_step", required=False)
@click.option(
    "--follow", is_flag=True, help="Stream step completions until all steps drain"
)
@click.option(
    "--timeout",
    type=click.IntRange(min=0),
    help="Native wait timeout in seconds; 0 waits indefinitely",
)
@click.option(
    "--quiet",
    "-Q",
    is_flag=True,
    help="Suppress native completion and informational output",
)
@click.option("--verbose", "-v", count=True, help="Increase native swait verbosity")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def swait(
    ctx: click.Context,
    job_step: Optional[str],
    follow: bool,
    timeout: Optional[int],
    quiet: bool,
    verbose: int,
    dry_run: bool,
) -> None:
    """Wait for a running job's steps through its step manager.

    JOB_STEP is a job ID, single array task, or SLUID, optionally with .STEP_ID.
    If omitted, native swait selects the job from the Slurm environment.
    Step selection and --follow require Slurm 26.11+ on the job's stepmgr.
    --follow and a step target are mutually exclusive.

    Output streams unchanged. Exit status describes the wait, not step success;
    inspect the completion record for the step's actual result.
    """
    if job_step is not None and not re.fullmatch(
        r"(?:[0-9]+(?:_[0-9]+)?|s[A-Za-z0-9]+)(?:\.[0-9]+)?", job_step
    ):
        raise click.BadParameter(
            "Use a job ID, single array task, or SLUID, optionally with .STEP_ID",
            param_hint="JOB_STEP",
        )
    if follow and job_step and "." in job_step:
        raise click.UsageError("--follow and a step target are mutually exclusive")
    if quiet and verbose:
        raise click.UsageError("--quiet and --verbose are mutually exclusive")
    args = ["swait"]
    if follow:
        args.append("--follow")
    if timeout is not None:
        args.append(f"--timeout={timeout}")
    if quiet:
        args.append("--quiet")
    args.extend(["--verbose"] * verbose)
    if job_step is not None:
        args.append(job_step)
    if not features.supports(args):
        raise UnsupportedFeature(
            "This swait target or option is unsupported or unchecked. "
            "Run slurm-cli recheck-features."
        )
    if get_dry_run(ctx, dry_run):
        features.preview_slurm(args)
        return
    try:
        result = run_slurm(args, check=False)
    except OSError as exc:
        raise click.ClickException(
            "swait not found" if isinstance(exc, FileNotFoundError) else str(exc)
        ) from exc
    ctx.exit(result.returncode if result.returncode >= 0 else 128 - result.returncode)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("node_name", required=False)
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def getent(
    ctx: click.Context,
    node_name: Optional[str],
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Show local job-step users and groups.

    NODE_NAME selects a local daemon when multiple slurmd instances run on this
    host; it does not query a remote node.
    """
    _scontrol_local("getent", node_name, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("node_name", required=False)
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def listjobs(
    ctx: click.Context,
    node_name: Optional[str],
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """List jobs running on the local host.

    NODE_NAME selects a local daemon in a multiple-slurmd setup.
    """
    _scontrol_local("listjobs", node_name, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("node_name", required=False)
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def liststeps(
    ctx: click.Context,
    node_name: Optional[str],
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """List job steps running on the local host.

    NODE_NAME selects a local daemon in a multiple-slurmd setup.
    """
    _scontrol_local("liststeps", node_name, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("job_step", required=False)
@click.argument("task_selector", required=False, metavar="[task=TASK_ID]")
@click.option("--verbose", "-v", is_flag=True, help="Show the native command")
@click.option("--dry-run", is_flag=True, help="Show command without executing")
@click.pass_context
def tasknode(
    ctx: click.Context,
    job_step: Optional[str],
    task_selector: Optional[str],
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Show task-to-node placement from the local step daemon.

    JOB_STEP is a job ID or SLUID, optionally followed by .STEP_ID. If omitted,
    Slurm uses the job/step environment. task=TASK_ID selects a global task rank.
    Run on a node of the step as its owner, root, or SlurmUser.
    """
    if job_step is not None and job_step.lower().startswith("task="):
        if task_selector is not None:
            raise click.BadParameter("Specify task=TASK_ID only once")
        job_step, task_selector = None, job_step
    if task_selector is not None:
        key, sep, value = task_selector.partition("=")
        if (
            key.lower() != "task"
            or not sep
            or not value.isascii()
            or not value.isdecimal()
        ):
            raise click.BadParameter("Use task=TASK_ID with a nonnegative integer")
    args = ["scontrol", "tasknode"]
    if job_step is not None:
        args.append(job_step)
    if task_selector is not None:
        args.append(task_selector)
    _scontrol_output(args, verbose, get_dry_run(ctx, dry_run))


@click.command(context_settings=CONTEXT_SETTINGS)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.argument("job_id", required=True, default=None)
@click.argument("filename", required=False, default=None)
@click.pass_context
def batch_script(
    ctx: click.Context,
    verbose: bool = False,
    dry_run: bool = False,
    job_id: Optional[str] = None,
    filename: Optional[str] = None,
) -> None:
    """Run scontrol write batch_script for a job.

    Submits the contents of a file as a batch script to the specified job.

    Args:
        job_id: Job ID (required - must be provided)
        filename: Script file path (optional - if not provided, reads from stdin)
    """
    dry_run = get_dry_run(ctx) or dry_run

    # Check that job_id is required
    # if job_id is None:
    #    console.print("[red]Error: Job ID is required.[/red]")
    #    console.print(
    #        "[yellow]Usage: slurm-cli batch_script JOB_ID [FILENAME][/yellow]"
    #    )
    #    return

    # Build command arguments
    args = ["scontrol", "write", "batch_script"]

    if job_id is not None:
        args.append(str(job_id))

    if filename:
        args.append(filename)

    _scontrol_output(args, verbose, dry_run)
    if not dry_run:
        console.print("[green]Batch script command sent successfully[/green]")


def parse_time_to_seconds(time_str: str) -> Optional[int]:
    """Parse time string to seconds.

    Accepts formats:
    - integer (already seconds)
    - HH:MM:SS
    - MM:SS
    - D-HH:MM:SS (days-hours:minutes:seconds)
    - Nh, Nm, Ns (e.g., 1h, 30m, 45s)
    - infinite (returns None)
    """
    import re

    time_str = time_str.strip().lower()

    # Handle infinite
    if time_str in ("infinite", "inf", "unlimited"):
        return None

    # Try integer seconds
    try:
        return int(time_str)
    except ValueError:
        pass

    # Try D-HH:MM:SS or HH:MM:SS
    m = re.match(
        r"^(?:(?P<days>\d+)-)?(?P<h>\d+):(?P<m>\d+):(?P<s>\d+)$",
        time_str,
    )
    if m:
        days = int(m.group("days") or 0)
        hours = int(m.group("h"))
        minutes = int(m.group("m"))
        seconds = int(m.group("s"))
        return days * 86400 + hours * 3600 + minutes * 60 + seconds

    # Try MM:SS (two numbers = minutes:seconds)
    m = re.match(r"^(?P<m>\d+):(?P<s>\d+)$", time_str)
    if m:
        minutes = int(m.group("m"))
        seconds = int(m.group("s"))
        return minutes * 60 + seconds

    # Try Nh, Nm, Ns format
    m = re.match(r"^(\d+)([dhms])$", time_str)
    if m:
        value = int(m.group(1))
        unit = m.group(2)
        if unit == "d":
            return value * 86400
        elif unit == "h":
            return value * 3600
        elif unit == "m":
            return value * 60
        else:  # s
            return value

    raise ValueError(f"Invalid time format: {time_str}")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("options", nargs=-1)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.pass_context
def token(
    ctx: click.Context,
    options: Tuple[str, ...],
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Generate JWT authentication token.

    Options can be specified as key=value pairs:
      lifespan=<time>   Token lifespan (e.g., 1h, 30m, 1:00:00, infinite)
      username=<user>   Generate token for specified user (requires admin)

    Examples:
      slurm-cli token
      slurm-cli token lifespan=1h
      slurm-cli token lifespan=30m username=john
      slurm-cli token lifespan=infinite
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "token"]

    # Parse options
    for opt in options:
        if "=" not in opt:
            console.print(f"[red]Error: Invalid option format: {opt}[/red]")
            console.print("Options must be in key=value format")
            return

        key, value = opt.split("=", 1)
        key = key.lower()

        if key == "lifespan":
            try:
                seconds = parse_time_to_seconds(value)
                if seconds is not None:
                    args.append(f"lifespan={seconds}")
                # If infinite, don't add lifespan (use default/max)
            except ValueError as e:
                console.print(f"[red]Error: {e}[/red]")
                return
        elif key == "username":
            args.append(f"username={value}")
        else:
            console.print(f"[yellow]Warning: Unknown option: {key}[/yellow]")
            args.append(f"{key}={value}")

    _scontrol_output(args, verbose, dry_run)


def _resolve_user_filter(value: str, verbose: bool = False) -> Optional[str]:
    """Resolve a user filter expression to a comma-separated list of users.

    Supports:
    - Direct user list: "john,jane" -> "john,jane"
    - Account filter: "account=research" -> resolve to users in account

    Args:
        value: User value or filter expression
        verbose: Enable verbose output

    Returns:
        Comma-separated list of users, or None if resolution failed
    """
    if not value:
        return None

    # Check if it's a filter expression
    if "=" in value:
        key, filter_value = value.split("=", 1)
        key = key.lower()

        if key == "account":
            # Get users in the account
            try:
                result = run_slurm(
                    [
                        "sacctmgr",
                        "show",
                        "users",
                        f"account={filter_value}",
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                if result.stdout:
                    data = json.loads(result.stdout)
                    users = data.get("users", [])
                    user_names = [u.get("name") for u in users if u.get("name")]
                    if user_names:
                        if verbose:
                            console.print(
                                f"[dim]Resolved account={filter_value} to "
                                f"{len(user_names)} users: "
                                f"{', '.join(user_names[:5])}"
                                f"{'...' if len(user_names) > 5 else ''}[/dim]"
                            )
                        return ",".join(user_names)
                    else:
                        console.print(
                            f"[yellow]No users found in account "
                            f"'{filter_value}'[/yellow]"
                        )
                        return None
            except subprocess.CalledProcessError as e:
                console.print(
                    f"[red]Error resolving user filter: "
                    f"{e.stderr.strip() or e}[/red]"
                )
                return None
            except json.JSONDecodeError:
                console.print("[red]Error parsing user data[/red]")
                return None
        else:
            # Unknown filter, return as-is (scontrol might handle it)
            if verbose:
                console.print(
                    f"[dim]Unknown user filter '{key}', " f"passing as-is[/dim]"
                )
            return value

    # Direct user list
    return value


# Valid flags for assoc_mgr command
ASSOC_MGR_FLAGS = ["users", "assoc", "qos"]


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("options", nargs=-1)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show command without executing",
)
@click.pass_context
def assoc_mgr(
    ctx: click.Context,
    options: Tuple[str, ...],
    verbose: bool = False,
    dry_run: bool = False,
) -> None:
    """Display slurmctld's internal cache (associations, users, QOS).

    Options can be specified as key=value pairs:

    \b
      users=<list>      Limit to specific users (supports filters)
      accounts=<list>   Limit to specific accounts
      qos=<list>        Limit to specific QOS names
      flags=<type>      Show only: users, assoc, or qos

    User filters:
      users=john,jane          Direct user list
      users=account=research   Users in the 'research' account

    \b
    Examples:
      slurm-cli assoc_mgr
      slurm-cli assoc_mgr flags=users
      slurm-cli assoc_mgr users=john,jane
      slurm-cli assoc_mgr users=account=research
      slurm-cli assoc_mgr accounts=physics,chemistry
      slurm-cli assoc_mgr qos=normal,high flags=qos
    """
    dry_run = get_dry_run(ctx) or dry_run
    args = ["scontrol", "show", "assoc_mgr"]

    # Parse options
    for opt in options:
        if "=" not in opt:
            console.print(f"[red]Error: Invalid option format: {opt}[/red]")
            console.print("Options must be in key=value format")
            return

        key, value = opt.split("=", 1)
        key = key.lower()

        if key == "users":
            # Resolve user filter
            if dry_run and value.startswith("account="):
                raise click.UsageError(
                    "For an association-manager preview, use explicit user names."
                )
            resolved = _resolve_user_filter(value, verbose)
            if resolved is None:
                return
            args.append(f"users={resolved}")
        elif key == "accounts":
            args.append(f"accounts={value}")
        elif key == "qos":
            args.append(f"qos={value}")
        elif key == "flags":
            if value.lower() not in ASSOC_MGR_FLAGS:
                console.print(
                    f"[red]Error: Invalid flags value '{value}'. "
                    f"Must be one of: {', '.join(ASSOC_MGR_FLAGS)}[/red]"
                )
                return
            args.append(f"flags={value}")
        else:
            console.print(f"[yellow]Warning: Unknown option: {key}[/yellow]")
            args.append(f"{key}={value}")

    if dry_run:
        _scontrol_output(args, verbose, True)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("nodes", nargs=-1, required=True)
@click.option("--reason", "-r", default=None, help="Reason for draining nodes")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def drain(
    ctx: click.Context,
    nodes: Tuple[str, ...],
    reason: Optional[str] = None,
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Drain nodes (set state to drain). Reason: --reason, -r, or reason=VALUE.

    Supports node filters with optional exclusion (prefix with not:):
    - partition=NAME, not:partition=NAME
    - state=STATE, not:state=STATE
    - user=USER, not:user=USER
    - reservation=NAME, not:reservation=NAME

    \b
    Examples:
      slurm-cli drain node001
      slurm-cli drain node[001-010]
      slurm-cli drain node001 --reason="Maintenance"
      slurm-cli drain node001 -r "Hardware issue"
      slurm-cli drain node001 reason="Scheduled maintenance"
      slurm-cli drain partition=gpu reason="GPU maintenance"
      slurm-cli drain partition=gpu not:reservation=maint \
          reason="Drain except reserved"
      slurm-cli drain state=idle not:user=admin \
          reason="Idle nodes except admin's"
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Parse reason= from positional arguments
    args_list = list(nodes)
    inline_reason = None
    node_args = []
    for arg in args_list:
        if arg.lower().startswith("reason="):
            inline_reason = arg.split("=", 1)[1]
        else:
            node_args.append(arg)

    # Resolve node filters with exclusions
    resolved_nodes, other_args = resolve_node_filters(node_args, verbose)

    if not resolved_nodes:
        console.print("[red]Error: No nodes specified or all excluded[/red]")
        return

    # Convert set to sorted list for consistent output
    actual_nodes = sorted(resolved_nodes)

    # Use --reason option if provided, otherwise use inline reason=
    final_reason = reason if reason is not None else inline_reason

    # Join nodes with comma for scontrol
    nodelist = ",".join(actual_nodes)
    args = ["scontrol", "update", f"nodename={nodelist}", "state=drain"]

    if final_reason:
        args.append(f"reason={final_reason}")

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print(f"[green]Drained node(s): {nodelist}[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("nodes", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def undrain(
    ctx: click.Context,
    nodes: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Undrain nodes (set state to resume).

    Supports node filters with optional exclusion (prefix with not:):
    - partition=NAME, not:partition=NAME
    - state=STATE, not:state=STATE
    - user=USER, not:user=USER
    - reservation=NAME, not:reservation=NAME

    \b
    Examples:
      slurm-cli undrain node001
      slurm-cli undrain node001 node002 node003
      slurm-cli undrain node[001-010]
      slurm-cli undrain partition=gpu
      slurm-cli undrain state=drain
      slurm-cli undrain state=drain not:reservation=maint
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Resolve node filters with exclusions
    resolved_nodes, other_args = resolve_node_filters(list(nodes), verbose)

    if not resolved_nodes:
        console.print("[red]Error: No nodes specified or all excluded[/red]")
        return

    # Convert set to sorted list for consistent output
    actual_nodes = sorted(resolved_nodes)

    # Join nodes with comma for scontrol
    nodelist = ",".join(actual_nodes)
    args = [
        "scontrol",
        "update",
        f"nodename={nodelist}",
        "state=resume",
    ]

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print(f"[green]Undrained node(s): {nodelist}[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("nodes", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def reboot(
    ctx: click.Context,
    nodes: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Reboot nodes.

    Supports optional flags and node filters with exclusions:
    - asap - Reboot as soon as possible
    - nextstate=RESUME|DOWN - State after reboot
    - reason=<reason> - Reason for reboot
    - ALL - Reboot all nodes
    - Node filters: partition=, state=, user=, reservation=
    - Exclusions: not:partition=, not:state=, not:user=, not:reservation=

    \b
    Examples:
      slurm-cli reboot node001
      slurm-cli reboot node[001-010]
      slurm-cli reboot asap node001
      slurm-cli reboot nextstate=DOWN reason="Kernel update" node001
      slurm-cli reboot partition=gpu reason="GPU firmware update"
      slurm-cli reboot ALL
      slurm-cli reboot partition=gpu not:reservation=maint
    """
    dry_run = get_dry_run(ctx, dry_run)
    args_list = list(nodes)
    asap_flag = False
    nextstate = None
    inline_reason = None
    node_args = []

    for arg in args_list:
        arg_lower = arg.lower()
        if arg_lower == "asap":
            asap_flag = True
        elif arg_lower.startswith("nextstate="):
            nextstate = arg.split("=", 1)[1].upper()
            if nextstate not in ("RESUME", "DOWN"):
                console.print(
                    f"[red]Error: nextstate must be RESUME or DOWN, "
                    f"got: {nextstate}[/red]"
                )
                return
        elif arg_lower.startswith("reason="):
            inline_reason = arg.split("=", 1)[1]
        else:
            node_args.append(arg)

    # Check for ALL keyword
    is_all = any(arg.upper() == "ALL" for arg in node_args)
    if is_all:
        nodelist = "ALL"
    else:
        # Resolve node filters with exclusions
        resolved_nodes, other_args = resolve_node_filters(node_args, verbose)

        if not resolved_nodes:
            console.print("[red]Error: No nodes specified or all excluded[/red]")
            return

        # Convert set to sorted list for consistent output
        actual_nodes = sorted(resolved_nodes)
        nodelist = ",".join(actual_nodes)

    # Build scontrol reboot command
    args = ["scontrol", "reboot"]

    if asap_flag:
        args.append("asap")

    if nextstate:
        args.append(f"nextstate={nextstate}")

    if inline_reason:
        args.append(f"reason={inline_reason}")

    args.append(nodelist)

    if dry_run:
        features.preview_slurm(args)
        return

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print(f"[green]Rebooting node(s): {nodelist}[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("nodes", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def cancel_reboot(
    ctx: click.Context,
    nodes: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Cancel pending reboot on nodes.

    Supports node filters with optional exclusion (prefix with not:):
    - partition=NAME, not:partition=NAME
    - state=STATE, not:state=STATE
    - user=USER, not:user=USER
    - reservation=NAME, not:reservation=NAME

    \b
    Examples:
      slurm-cli cancel-reboot node001
      slurm-cli cancel-reboot node[001-010]
      slurm-cli cancel-reboot partition=gpu
      slurm-cli cancel-reboot partition=gpu not:reservation=maint
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Resolve node filters with exclusions
    resolved_nodes, other_args = resolve_node_filters(list(nodes), verbose)

    if not resolved_nodes:
        console.print("[red]Error: No nodes specified or all excluded[/red]")
        return

    # Convert set to sorted list for consistent output
    actual_nodes = sorted(resolved_nodes)
    nodelist = ",".join(actual_nodes)

    args = ["scontrol", "cancel_reboot", nodelist]

    if verbose:
        console.print(f"[dim]Running: {' '.join(args)}[/dim]")

    if dry_run:
        features.preview_slurm(args)
        return

    try:
        result = run_slurm(
            args,
            capture_output=True,
            text=True,
            check=True,
        )
        if result.stdout:
            console.print(result.stdout.strip())
        console.print(f"[green]Cancelled reboot for node(s): {nodelist}[/green]")
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error: {e.stderr.strip() or e}[/red]")
    except FileNotFoundError:
        console.print("[red]Error: scontrol not found[/red]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("jobs", nargs=-1, required=True)
@click.option(
    "--user",
    "-u",
    is_flag=True,
    help="Use user hold (uhold) - only job owner or admin can release",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def hold(
    ctx: click.Context,
    jobs: Tuple[str, ...],
    user: bool = False,
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Hold jobs (prevent them from starting).

    Use --user/-u for user hold (scontrol uhold) which can only be
    released by the job owner or an administrator.

    Supports job filters with optional exclusion (prefix with not:):
    - user=USER, not:user=USER
    - account=ACCOUNT, not:account=ACCOUNT
    - partition=PARTITION, not:partition=PARTITION
    - state=STATE, not:state=STATE
    - name=PATTERN, not:name=PATTERN

    \b
    Examples:
      slurm-cli hold 12345
      slurm-cli hold 12345 12346 12347
      slurm-cli hold user=john
      slurm-cli hold partition=gpu not:user=admin
      slurm-cli hold -u 12345              # user hold
    """
    dry_run = get_dry_run(ctx, dry_run)
    if any(arg.lower().startswith("reason=") for arg in jobs):
        raise click.UsageError(
            "Custom hold reasons are not supported by scontrol hold."
        )
    job_ids_set, other_args = resolve_job_filters(list(jobs), verbose)
    job_ids = sorted(job_ids_set)

    if not job_ids:
        console.print("[red]Error: No jobs specified or found[/red]")
        return

    hold_cmd = "uhold" if user else "hold"
    args = ["scontrol", hold_cmd]
    _scontrol_job_list(args, job_ids, verbose, dry_run)

    if job_ids and not dry_run:
        hold_type = "User held" if user else "Held"
        console.print(f"[green]{hold_type} job(s): {', '.join(job_ids)}[/green]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("jobs", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def release(
    ctx: click.Context,
    jobs: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Release held jobs (allow them to start).

    Supports job filters with optional exclusion (prefix with not:):
    - user=USER, not:user=USER
    - account=ACCOUNT, not:account=ACCOUNT
    - partition=PARTITION, not:partition=PARTITION
    - state=STATE, not:state=STATE
    - name=PATTERN, not:name=PATTERN

    \b
    Examples:
      slurm-cli release 12345
      slurm-cli release 12345 12346 12347
      slurm-cli release user=john
      slurm-cli release state=pending
      slurm-cli release partition=gpu not:user=admin
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Resolve job filters with exclusion support
    job_ids_set, other_args = resolve_job_filters(list(jobs), verbose)
    job_ids = sorted(job_ids_set)

    if not job_ids:
        console.print("[red]Error: No jobs specified or found[/red]")
        return

    _scontrol_job_list(["scontrol", "release"], job_ids, verbose, dry_run)

    if job_ids and not dry_run:
        console.print(f"[green]Released job(s): {', '.join(job_ids)}[/green]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("jobs", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def top(
    ctx: click.Context,
    jobs: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Move jobs to the top of the queue.

    Supports job filters with optional exclusion (prefix with not:):
    - user=USER, not:user=USER
    - account=ACCOUNT, not:account=ACCOUNT
    - partition=PARTITION, not:partition=PARTITION
    - state=STATE, not:state=STATE
    - name=PATTERN, not:name=PATTERN

    \b
    Examples:
      slurm-cli top 12345
      slurm-cli top 12345 12346 12347
      slurm-cli top user=john
      slurm-cli top partition=gpu not:user=admin
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Resolve job filters with exclusion support
    job_ids_set, other_args = resolve_job_filters(list(jobs), verbose)
    job_ids = sorted(job_ids_set)

    if not job_ids:
        console.print("[red]Error: No jobs specified or found[/red]")
        return

    # scontrol top takes comma-separated job list
    job_list = ",".join(job_ids)
    _scontrol_job_list(["scontrol", "top"], job_ids, verbose, dry_run)
    if not dry_run:
        console.print(f"[green]Moved to top: {job_list}[/green]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("jobs", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def requeue(
    ctx: click.Context,
    jobs: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Requeue jobs (restart from beginning).

    Supports job filters with optional exclusion (prefix with not:):
    - user=USER, not:user=USER
    - account=ACCOUNT, not:account=ACCOUNT
    - partition=PARTITION, not:partition=PARTITION
    - state=STATE, not:state=STATE
    - name=PATTERN, not:name=PATTERN

    \b
    Examples:
      slurm-cli requeue 12345
      slurm-cli requeue 12345 12346 12347
      slurm-cli requeue user=john
      slurm-cli requeue state=failed
      slurm-cli requeue partition=gpu not:state=running
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Resolve job filters with exclusion support
    job_ids_set, other_args = resolve_job_filters(list(jobs), verbose)
    job_ids = sorted(job_ids_set)

    if not job_ids:
        console.print("[red]Error: No jobs specified or found[/red]")
        return

    _scontrol_job_list(["scontrol", "requeue"], job_ids, verbose, dry_run)

    if job_ids and not dry_run:
        console.print(f"[green]Requeued job(s): {', '.join(job_ids)}[/green]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("jobs", nargs=-1, required=True)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be done without making changes",
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.pass_context
def suspend(
    ctx: click.Context,
    jobs: Tuple[str, ...],
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Suspend running jobs.

    Supports job filters with optional exclusion (prefix with not:):
    - user=USER, not:user=USER
    - account=ACCOUNT, not:account=ACCOUNT
    - partition=PARTITION, not:partition=PARTITION
    - state=STATE, not:state=STATE
    - name=PATTERN, not:name=PATTERN

    \b
    Examples:
      slurm-cli suspend 12345
      slurm-cli suspend 12345 12346 12347
      slurm-cli suspend user=john
      slurm-cli suspend partition=gpu
      slurm-cli suspend partition=gpu not:user=admin
    """
    dry_run = get_dry_run(ctx, dry_run)
    # Resolve job filters with exclusion support
    job_ids_set, other_args = resolve_job_filters(list(jobs), verbose)
    job_ids = sorted(job_ids_set)

    if not job_ids:
        console.print("[red]Error: No jobs specified or found[/red]")
        return

    _scontrol_job_list(["scontrol", "suspend"], job_ids, verbose, dry_run)

    if job_ids and not dry_run:
        console.print(f"[green]Suspended job(s): {', '.join(job_ids)}[/green]")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument("word", required=False)
@click.argument("subcommand", required=False)
@common_options
@click.pass_context
def help(
    ctx: click.Context,
    word: Optional[str] = None,
    subcommand: Optional[str] = None,
    style: Optional[str] = None,
    pretty: bool = False,
    json: bool = False,
    csv: bool = False,
    zebra: Optional[bool] = None,
    delimiter: Optional[str] = None,
    **kwargs,
) -> None:
    """Show FULL help information and available resources."""
    if subcommand and word:
        word = resolve_command_alias(word)
        print_help(f"{word} {subcommand}", ctx)
        return
    if word:
        word = word.lower()
        selected = main.commands.get(word) or main.commands.get(
            resolve_command_alias(word)
        )
        if selected is not None and not selected.hidden:
            with click.Context(
                selected, info_name=word, parent=ctx.find_root()
            ) as command_ctx:
                click.echo(command_ctx.get_help())
            return
        suggestions = get_close_matches(
            word,
            [name for name, command in main.commands.items() if not command.hidden],
            n=10,
        )

        if suggestions:
            zebra_val = get_zebra(ctx, zebra)
            table = Table(
                title=f"Suggestions for '{word}'",
                box=SIMPLE_HEAVY,
                pad_edge=False,
                padding=(0, 0),
                row_styles=get_row_styles(zebra_val),
            )
            table.add_column("Suggestion", style="cyan")
            table.add_column("Type", style="magenta")

            for suggestion in suggestions:
                table.add_row(suggestion, "command")

            console.print(table)
        else:
            console.print(
                f"[yellow]No suggestions found for '{word}'[/yellow]"
            )  # noqa: E501
    else:
        # Show the main CLI help (from parent context)
        parent_ctx = ctx.parent
        if parent_ctx:
            click.echo(parent_ctx.get_help())
        else:
            # Fallback to current context if no parent
            click.echo(ctx.get_help())

        # Add resource list below with zebra option
        zebra_val = get_zebra(ctx, zebra)
        show_command_help_with_resources(zebra_override=zebra_val)


@click.command(context_settings=CONTEXT_SETTINGS)
@click.pass_context
def recheck_features(ctx: click.Context) -> None:
    """Refresh saved Slurm command/option checks and print the result as JSON."""
    if get_dry_run(ctx):
        features.preview_feature_checks(
            bool(ctx.find_root().params.get("inspect_commands"))
        )
        return
    click.echo(json.dumps(get_features(refresh=True), indent=2, sort_keys=True))


@click.command(hidden=True)
def completion_cache_directory() -> None:
    """Return the current private cache path without contacting Slurm."""
    click.echo(Resource.cache_directory())


# Register commands when module is imported
register_commands()


if __name__ == "__main__":
    main()
