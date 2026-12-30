"""Node filter utilities for selecting nodes by various criteria.

Supports filtering nodes by:
- partition=<name> - nodes from a specific partition
- state=<state> - nodes with a specific state
- user=<username> - nodes running jobs by a specific user
- reservation=<name> - nodes in a specific reservation
- drainreason=<regex> - nodes with drain reason matching regex pattern

Prefix with 'not:' to exclude nodes matching the filter:
- not:partition=<name> - exclude nodes from a specific partition
- not:state=<state> - exclude nodes with a specific state
- not:user=<username> - exclude nodes running jobs by a specific user
- not:reservation=<name> - exclude nodes in a specific reservation
- not:drainreason=<regex> - exclude nodes with reason matching regex

Filter syntax can be used anywhere node names are expected, e.g.:
- slurm-cli update reservations test nodes=partition=cpu
- slurm-cli update nodes state=drain partition=gpu
- slurm-cli drain partition=gpu not:reservation=maint
- slurm-cli drain drainreason="Not responding"
"""

import json
import re
import subprocess
from typing import List, Optional, Set, Tuple

import click

from . import features
from .features import run_slurm
from .hostlist import expand_hostlist
from .utils import console

# Filter prefixes that indicate a node filter expression
NODE_FILTER_PREFIXES = [
    "partition=",
    "state=",
    "user=",
    "reservation=",
    "drain=",
    "drainreason=",
]

# Available node states for completion
NODE_STATES = [
    "idle",
    "alloc",
    "drain",
    "down",
    "mixed",
    "comp",
]


def is_node_filter(value: str) -> bool:
    """Check if a value is a node filter expression or special keyword.

    Recognizes both positive filters (partition=gpu) and negative/exclusion
    filters (not:partition=gpu). Uses 'not:' prefix to avoid conflicts with
    CLI option parsing (-) and bash tilde expansion (~).
    """
    if not value:
        return False
    value_lower = value.lower()
    # Check for ALL keyword
    if value_lower == "all":
        return True
    # Handle negative filter prefix (not:)
    if value_lower.startswith("not:"):
        value_lower = value_lower[4:]
    return any(value_lower.startswith(p) for p in NODE_FILTER_PREFIXES)


def resolve_node_filter(filter_expr: str, verbose: bool = False) -> Optional[str]:
    """Resolve a node filter expression to a comma-separated list of nodes.

    Args:
        filter_expr: Filter expression like "partition=cpu", "state=idle",
                     or "ALL" for all nodes
        verbose: Print debug information

    Returns:
        Comma-separated list of node names, or None if no nodes match
    """
    if not filter_expr:
        return None

    filter_lower = filter_expr.lower()

    # Handle ALL keyword - return "ALL" as-is (Slurm understands it)
    if filter_lower == "all":
        if verbose:
            console.print("[dim]Using ALL nodes[/dim]")
        return "ALL"

    # Parse filter type and value
    if filter_lower.startswith("partition="):
        return _get_nodes_by_partition(filter_expr[10:], verbose)
    elif filter_lower.startswith("state="):
        return _get_nodes_by_state(filter_expr[6:], verbose)
    elif filter_lower.startswith("user="):
        return _get_nodes_by_user(filter_expr[5:], verbose)
    elif filter_lower.startswith("reservation="):
        return _get_nodes_by_reservation(filter_expr[12:], verbose)
    elif filter_lower.startswith("drain="):
        return _get_nodes_by_reason(filter_expr[6:], verbose)
    elif filter_lower.startswith("drainreason="):
        return _get_nodes_by_reason(filter_expr[12:], verbose)
    else:
        # Not a filter, return as-is
        return filter_expr


def _get_nodes_by_partition(partition: str, verbose: bool = False) -> str:
    """Get nodes belonging to a specific partition."""
    if not features.supports(["scontrol", "show", "partition", "--json"]):
        return _get_nodes_by_partition_text(partition, verbose)
    try:
        result = run_slurm(
            ["scontrol", "show", "partition", partition, "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)
        partitions = data.get("partitions", [])
        if not partitions:
            if verbose:
                console.print(f"[yellow]No partition '{partition}' found[/yellow]")
            return ""

        # Get nodes from partition
        nodes = partitions[0].get("nodes", {})
        if isinstance(nodes, dict):
            # Handle structured node format
            node_list = nodes.get("nodes", "")
        else:
            node_list = nodes

        if verbose:
            console.print(f"[dim]Nodes from partition '{partition}': {node_list}[/dim]")
        return node_list
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc
    except json.JSONDecodeError:
        # Try non-JSON fallback
        return _get_nodes_by_partition_text(partition, verbose)


def _get_nodes_by_partition_text(partition: str, verbose: bool = False) -> str:
    """Get nodes from partition using text output (fallback)."""
    try:
        result = run_slurm(
            ["sinfo", "-p", partition, "-h", "-o", "%N"],
            capture_output=True,
            text=True,
            check=True,
        )
        nodes = result.stdout.strip()
        if verbose:
            console.print(f"[dim]Nodes from partition '{partition}': {nodes}[/dim]")
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc


def _get_nodes_by_state(state: str, verbose: bool = False) -> str:
    """Get nodes with a specific state."""
    if not features.supports(["scontrol", "show", "nodes", "--json"]):
        return _get_nodes_by_state_text(state, verbose)
    try:
        # Use scontrol with JSON for reliable parsing
        result = run_slurm(
            ["scontrol", "show", "nodes", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)
        state_lower = state.lower()
        node_set = set()
        for node in data.get("nodes", []):
            node_state = node.get("state", [])
            # state can be a list like ["IDLE"] or ["ALLOCATED", "DRAIN"]
            if isinstance(node_state, list):
                state_strs = [s.lower() for s in node_state]
            else:
                state_strs = [str(node_state).lower()]
            # Match if any state component matches
            for s in state_strs:
                if state_lower in s or s.startswith(state_lower):
                    node_set.add(node.get("name", ""))
                    break
        nodes = ",".join(sorted(node_set))
        if verbose:
            console.print(f"[dim]Nodes with state '{state}': {nodes}[/dim]")
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc
    except json.JSONDecodeError:
        return _get_nodes_by_state_text(state, verbose)


def _get_nodes_by_state_text(state: str, verbose: bool = False) -> str:
    """Get nodes by state using text output (fallback)."""
    try:
        result = run_slurm(
            ["sinfo", "-t", state, "-h", "-N", "-o", "%N"],
            capture_output=True,
            text=True,
            check=True,
        )
        node_set = set()
        for line in result.stdout.strip().split("\n"):
            if line.strip():
                node_set.add(line.strip())
        nodes = ",".join(sorted(node_set))
        if verbose:
            console.print(f"[dim]Nodes with state '{state}': {nodes}[/dim]")
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc


def _get_nodes_by_user(user: str, verbose: bool = False) -> str:
    """Get nodes running jobs by a specific user."""
    if not features.supports(["squeue", "-u", user, "--json"]):
        return _get_nodes_by_user_text(user, verbose)
    try:
        # Use JSON output for reliable parsing
        result = run_slurm(
            ["squeue", "-u", user, "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)
        # Collect unique nodes from all jobs
        node_set = set()
        for job in data.get("jobs", []):
            nodes = job.get("nodes", "")
            if isinstance(nodes, str) and nodes:
                node_set.update(expand_hostlist(nodes))

        nodes = ",".join(sorted(node_set))
        if verbose:
            console.print(f"[dim]Nodes used by user '{user}': {nodes}[/dim]")
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc
    except json.JSONDecodeError:
        # Fallback to text parsing
        return _get_nodes_by_user_text(user, verbose)


def _get_nodes_by_user_text(user: str, verbose: bool = False) -> str:
    """Get nodes by user using text output (fallback)."""
    try:
        result = run_slurm(
            ["squeue", "-u", user, "-h", "-o", "%N"],
            capture_output=True,
            text=True,
            check=True,
        )
        node_set = set()
        for line in result.stdout.strip().split("\n"):
            if line.strip():
                node_set.add(line.strip())

        nodes = ",".join(sorted(node_set))
        if verbose:
            console.print(f"[dim]Nodes used by user '{user}': {nodes}[/dim]")
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc


def _get_nodes_by_reservation(reservation: str, verbose: bool = False) -> str:
    """Get nodes in a specific reservation."""
    if not features.supports(["scontrol", "show", "reservation", "--json"]):
        return _get_nodes_by_reservation_text(reservation, verbose)
    try:
        result = run_slurm(
            ["scontrol", "show", "reservation", reservation, "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)
        reservations = data.get("reservations", [])
        if not reservations:
            if verbose:
                console.print(f"[yellow]No reservation '{reservation}' found[/yellow]")
            return ""

        nodes = reservations[0].get("node_list", "")
        if verbose:
            console.print(f"[dim]Nodes in reservation '{reservation}': {nodes}[/dim]")
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc
    except json.JSONDecodeError:
        return _get_nodes_by_reservation_text(reservation, verbose)


def _get_nodes_by_reservation_text(reservation: str, verbose: bool = False) -> str:
    """Get nodes from reservation using text output (fallback)."""
    try:
        result = run_slurm(
            ["scontrol", "show", "reservation", reservation],
            capture_output=True,
            text=True,
            check=True,
        )
        # Parse Nodes= from output
        for line in result.stdout.split("\n"):
            if "Nodes=" in line:
                parts = line.split()
                for part in parts:
                    if part.startswith("Nodes="):
                        nodes = part[6:]
                        if verbose:
                            console.print(
                                f"[dim]Nodes in reservation "
                                f"'{reservation}': {nodes}[/dim]"
                            )
                        return nodes
        return ""
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc


def _get_nodes_by_reason(reason_pattern: str, verbose: bool = False) -> str:
    """Get nodes with reason matching a regex pattern.

    Args:
        reason_pattern: Regex pattern to match against node reason
        verbose: Print debug information

    Returns:
        Comma-separated list of matching node names
    """
    if not features.supports(["scontrol", "show", "nodes", "--json"]):
        return _get_nodes_by_reason_text(reason_pattern, verbose)
    try:
        # Use scontrol with JSON for reliable parsing
        result = run_slurm(
            ["scontrol", "show", "nodes", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)
        try:
            pattern = re.compile(reason_pattern, re.IGNORECASE)
        except re.error as exc:
            raise click.BadParameter(
                f"Invalid node filter regular expression: {exc}"
            ) from exc

        node_set = set()
        for node in data.get("nodes", []):
            reason = node.get("reason", "")
            if reason and pattern.search(reason):
                node_set.add(node.get("name", ""))

        nodes = ",".join(sorted(node_set))
        if verbose:
            console.print(
                f"[dim]Nodes matching reason '{reason_pattern}': " f"{nodes}[/dim]"
            )
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc
    except json.JSONDecodeError:
        return _get_nodes_by_reason_text(reason_pattern, verbose)


def _get_nodes_by_reason_text(reason_pattern: str, verbose: bool = False) -> str:
    """Get nodes by reason using text output (fallback)."""
    try:
        result = run_slurm(
            ["scontrol", "show", "nodes"],
            capture_output=True,
            text=True,
            check=True,
        )
        try:
            pattern = re.compile(reason_pattern, re.IGNORECASE)
        except re.error as exc:
            raise click.BadParameter(
                f"Invalid node filter regular expression: {exc}"
            ) from exc

        node_set = set()
        current_node = None
        for line in result.stdout.split("\n"):
            if line.startswith("NodeName="):
                # Extract node name
                parts = line.split()
                for part in parts:
                    if part.startswith("NodeName="):
                        current_node = part[9:]
                        break
            if "Reason=" in line and current_node:
                # Extract reason
                idx = line.find("Reason=")
                if idx >= 0:
                    reason = line[idx + 7 :].strip()
                    if pattern.search(reason):
                        node_set.add(current_node)

        nodes = ",".join(sorted(node_set))
        if verbose:
            console.print(
                f"[dim]Nodes matching reason '{reason_pattern}': " f"{nodes}[/dim]"
            )
        return nodes
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc


def resolve_nodes_value(value: str, verbose: bool = False) -> str:
    """Resolve a nodes value, handling both direct names and filters.

    Args:
        value: Node specification (names, range, or filter expression)
        verbose: Print debug information

    Returns:
        Resolved node specification (names or range)
    """
    if is_node_filter(value):
        resolved = resolve_node_filter(value, verbose)
        if not resolved:
            console.print(
                f"[yellow]Warning: No nodes matched filter '{value}'[/yellow]"
            )
            return ""
        return resolved
    return value


def _get_all_nodes(verbose: bool = False) -> Set[str]:
    """Get all nodes in the cluster."""
    try:
        result = run_slurm(
            ["scontrol", "show", "nodes", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)
        nodes = {node.get("name", "") for node in data.get("nodes", [])}
        nodes.discard("")
        return nodes
    except (
        subprocess.CalledProcessError,
        json.JSONDecodeError,
        OSError,
        subprocess.TimeoutExpired,
    ) as exc:
        raise click.ClickException(
            f"Cannot resolve node filter: {getattr(exc, 'stderr', None) or str(exc)}"
        ) from exc


def _expand_node_list(node_str: str) -> Set[str]:
    """Expand a Slurm hostlist for node selections."""
    return set(expand_hostlist(node_str))


def resolve_node_filters(
    args: List[str], verbose: bool = False
) -> Tuple[Set[str], List[str]]:
    """Resolve multiple node filters including exclusions.

    Handles:
    - Direct node names/ranges
    - Positive filters (partition=gpu, state=idle, etc.) - INTERSECTED
    - Negative filters (not:partition=gpu, not:state=drain, etc.)

    Multiple positive filters are INTERSECTED (AND logic):
    partition=gpu state=drain -> nodes that are in gpu AND drained

    Args:
        args: List of node specs and filters
        verbose: Print debug information

    Returns:
        Tuple of (resolved node set, list of unrecognized args)
    """
    # List of filter results to intersect
    include_filters: List[Set[str]] = []
    exclude_nodes: Set[str] = set()
    other_args: List[str] = []
    direct_nodes: Set[str] = set()
    has_exclusion = False

    for arg in args:
        if not arg:
            continue

        # Check for negative/exclusion filter (not: prefix)
        if arg.lower().startswith("not:"):
            if not is_node_filter(arg) or not arg.partition("=")[2]:
                raise click.BadParameter(f"Invalid node exclusion: {arg}")
            # Negative filter: not:partition=gpu, not:state=drain, etc.
            filter_expr = arg[4:]  # Remove leading 'not:'
            resolved = resolve_node_filter(filter_expr, verbose)
            has_exclusion = True
            if resolved and resolved != "ALL":
                exclude_nodes.update(_expand_node_list(resolved))
                if verbose:
                    console.print(
                        f"[dim]Excluding nodes from '{filter_expr}': "
                        f"{len(exclude_nodes)} nodes[/dim]"
                    )
        elif is_node_filter(arg):
            # Positive filter - add to list for intersection
            if arg.lower() == "all":
                include_filters.append(_get_all_nodes(verbose))
            else:
                resolved = resolve_node_filter(arg, verbose)
                if resolved and resolved != "ALL":
                    include_filters.append(_expand_node_list(resolved))
                elif resolved == "ALL":
                    include_filters.append(_get_all_nodes(verbose))
                else:
                    include_filters.append(set())
        elif "=" not in arg and not arg.lower().startswith("not:"):
            # Direct node name or range
            direct_nodes.update(_expand_node_list(arg))
        else:
            # Not a node filter, pass through
            other_args.append(arg)

    # Build result from filters
    if include_filters:
        # Intersect all positive filters (AND logic)
        include_nodes = include_filters[0]
        for filter_set in include_filters[1:]:
            include_nodes = include_nodes & filter_set
        # Add any direct nodes
        if direct_nodes:
            include_nodes = include_nodes | direct_nodes
    elif direct_nodes:
        # Only direct nodes
        include_nodes = direct_nodes
    elif has_exclusion:
        # Only exclusions, start with all nodes
        include_nodes = _get_all_nodes(verbose)
    else:
        # No filters at all
        include_nodes = set()

    # Apply exclusions
    result_nodes = include_nodes - exclude_nodes

    if verbose and exclude_nodes:
        console.print(f"[dim]After exclusions: {len(result_nodes)} nodes[/dim]")

    return result_nodes, other_args


def generate_node_filter_autocomplete() -> str:
    """Generate bash autocomplete script for node filters.

    Returns:
        Bash script fragment for node filter completion
    """
    states = " ".join(NODE_STATES)
    filters = " ".join(NODE_FILTER_PREFIXES)
    neg_filters = " ".join(f"not:{p}" for p in NODE_FILTER_PREFIXES)

    return f"""
# Node filter completion helper
_slurm_complete_node_filter() {{
    local cur="$1"
    local prev="$2"
    local cached_nodes="$(_slurm_cache_nodes)"
    local cached_partitions="$(_slurm_cache_partitions)"
    local node_filters="{filters}"
    local neg_filters="{neg_filters}"
    local node_states="{states}"

    # Handle negative filters (not: prefix)
    if [[ "$cur" == not:partition=* ]]; then
        local val="${{cur#not:partition=}}"
        COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
        return 0
    elif [[ "$cur" == not:state=* ]]; then
        local val="${{cur#not:state=}}"
        COMPREPLY=($(compgen -W "$node_states" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
        return 0
    elif [[ "$cur" == not:user=* ]]; then
        local val="${{cur#not:user=}}"
        local users="$(_slurm_cache_users)"
        COMPREPLY=($(compgen -W "$users" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
        return 0
    elif [[ "$cur" == not:reservation=* ]]; then
        local val="${{cur#not:reservation=}}"
        local reservations="$(_slurm_cache_reservations)"
        COMPREPLY=($(compgen -W "$reservations" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:reservation=}}")
        return 0
    elif [[ "$cur" == not:drain=* ]]; then
        COMPREPLY=("not:drain=REGEXP")
        return 0
    elif [[ "$cur" == not:drainreason=* ]]; then
        COMPREPLY=("not:drainreason=REGEXP")
        return 0
    # Handle positive filters
    elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
        local val="${{cur#partition=}}"
        [[ "$prev" == "=" ]] && val="$cur"
        COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
        return 0
    elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
        local val="${{cur#state=}}"
        [[ "$prev" == "=" ]] && val="$cur"
        COMPREPLY=($(compgen -W "$node_states" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
        return 0
    elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
        local val="${{cur#user=}}"
        [[ "$prev" == "=" ]] && val="$cur"
        local users="$(_slurm_cache_users)"
        COMPREPLY=($(compgen -W "$users" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
        return 0
    elif [[ "$cur" == reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "reservation" ]]; then
        local val="${{cur#reservation=}}"
        [[ "$prev" == "=" ]] && val="$cur"
        local reservations="$(_slurm_cache_reservations)"
        COMPREPLY=($(compgen -W "$reservations" -- "$val"))
        [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/reservation=}}")
        return 0
    elif [[ "$cur" == drain=* ]]; then
        COMPREPLY=("drain=REGEXP")
        return 0
    elif [[ "$cur" == drainreason=* ]]; then
        COMPREPLY=("drainreason=REGEXP")
        return 0
    fi

    # Default: show nodes and filter options
    COMPREPLY=($(compgen -W "$cached_nodes $node_filters $neg_filters" -- "$cur"))
    return 0
}}
"""  # noqa: E501
