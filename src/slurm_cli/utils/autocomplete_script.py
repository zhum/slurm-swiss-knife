"""Bash autocomplete script generator for slurm-cli.

The script is built from the click command tree (options), the COMMANDS and
RESOURCES tables and each resource's own ``generate_autocomplete_options``.
Bash braces inside the f-strings are doubled (``{{`` / ``}}``).
"""

from typing import Any

import click

from .accounts import Account
from .associations import Association
from .autocomplete_helpers import get_common_autocomplete_functions
from .config import ROUTES
from .coordinators import Coordinator
from .events import Event
from .features import command_supported, supports, supports_tres_update
from .jobs import Job
from .nodes import Node
from .partition_stats import FIELDS as PSTATS_FIELDS
from .partitions import Partition
from .prefix_utils import (
    generate_bash_command_case,
    generate_bash_resource_case,
    get_all_command_names,
)
from .profiles import DEFAULT_PROFILES, HEADER_MODES
from .qos import Qos
from .reservations import Reservation
from .sacct import supported_fields as supported_sacct_fields
from .users import User

STYLE_OPTIONS = ["pretty", "json", "csv"]


def print_autocomplete_script(main_cmd: Any) -> None:
    """Print the bash autocomplete script for the click group ``main_cmd``."""
    # Dynamically extract options from the main CLI group
    short_opts = []
    long_opts = []
    option_handlers = []

    # Extract all options from the main command
    for param in main_cmd.params:
        if isinstance(param, click.Option):
            opts = param.opts
            param_name = param.name

            # Collect short and long option names
            for opt in opts:
                if opt.startswith("--"):
                    long_opts.append(opt)
                elif opt.startswith("-"):
                    short_opts.append(opt)

            # Generate handler cases
            opts_pattern = "|".join(opts)

            # Special handling for options with arguments
            if isinstance(param.type, click.Choice):
                choices = " ".join(param.type.choices)
                option_handlers.append(
                    f"""        {opts_pattern})
            if [[ $((i+1)) -lt ${{#COMP_WORDS[@]}} ]]; then
                opts[{param_name}]="${{COMP_WORDS[$((i+1))]}}"
                ((i++))
            else
                COMPREPLY=($(compgen -W "{choices}" -- "$cur"))
                return
            fi
            ;;"""
                )
            elif param.is_flag:
                option_handlers.append(
                    f"""        {opts_pattern})
            opts[{param_name}]="1"
            ;;"""
                )
            elif param.type.name in ["text", "int", "float"]:
                option_handlers.append(
                    f"""        {opts_pattern})
            if [[ $((i+1)) -lt ${{#COMP_WORDS[@]}} ]]; then
                opts[{param_name}]="${{COMP_WORDS[$((i+1))]}}"
                ((i++))
            fi
            ;;"""
                )

    # Build the options string for completion
    all_opts_str = " ".join(short_opts + long_opts)

    # Generate the handler switch case
    handlers_str = "\n".join(option_handlers)

    # Generate command case patterns from COMMANDS config
    command_case_patterns = generate_bash_command_case()
    all_commands_str = get_all_command_names()

    # Generate resource case patterns from RESOURCES config
    resource_case_patterns = generate_bash_resource_case()
    create_resources = list(ROUTES["create"])
    delete_resources = [*create_resources, "jobs"]
    update_resources = [r for r in delete_resources if r != "coordinators"]
    tres_update_supported = supports_tres_update()
    if tres_update_supported:
        update_resources.append("tres")
    header_modes = " ".join(HEADER_MODES)
    pstats_fields = " ".join(f for f in PSTATS_FIELDS if not f.startswith("<"))
    # all_resources_str = get_all_resource_names()

    # Print the script with proper escaping for bash variables
    print(
        f"""
# Reservation autocomplete function
_slurm_cli_initialize_autocomplete() {{
    _slurm_cache_context || _SLURM_CACHE_DIR=""

    # Check for optional CLI options and print their values for debugging
    local -A opts=()
    local i=1
    local cur="${{COMP_WORDS[COMP_CWORD]}}"
    local prev="${{COMP_WORDS[COMP_CWORD-1]}}"

    while [[ $i -lt ${{COMP_CWORD}} ]]; do
        arg="${{COMP_WORDS[$i]}}"
        case "$arg" in
{handlers_str}
        *)
            break
            ;;
        esac
        ((i++))
    done

    # Get command and resource name if any
    local cmd=""
    local resource=""
    cmd="${{COMP_WORDS[$i]}}"

    # Find resource by skipping over any options (words starting with -)
    local j=$((i+1))
    while [[ $j -lt ${{#COMP_WORDS[@]}} ]]; do
        local word="${{COMP_WORDS[$j]}}"
        if [[ "$word" != -* ]]; then
            resource="$word"
            break
        fi
        # Skip option value if this option takes an argument
        case "$word" in
            --style|--delimiter|-d|-t|--cache-timeout)
                ((j++))
                ;;
        esac
        ((j++))
    done
    # echo -e "\\nCOMP_CWORD=$COMP_CWORD; i=$i j=$j \\
    # COMP_WORDS=${{COMP_WORDS[@]}} \\
    # Current=${{COMP_WORDS[COMP_CWORD]}} cmd=$cmd resource=$resource"

    # Guess the command by prefix - generated from COMMANDS config
    local guessed="no"
    case "$cmd" in
{command_case_patterns}
        *)
            ;;
    esac
    local profile_opt="$prev" profile_prefix="" profile_value="$cur"
    case "$cur" in
        --profile=*|-P=*)
            profile_prefix="${{cur%%=*}}="
            profile_opt="${{cur%%=*}}"
            profile_value="${{cur#*=}}"
            ;;
        =) profile_value="" ;;
        *)
            if [[ "$prev" == "=" && $COMP_CWORD -ge 2 ]]; then
                profile_opt="${{COMP_WORDS[COMP_CWORD-2]}}"
            fi
            ;;
    esac
    if [[ "$profile_opt" == "--profile" || ( "$profile_opt" == "-P" && "$cmd" != "sacct" ) ]]; then
        local profile
        COMPREPLY=()
        while IFS= read -r profile; do
            if [[ -n "$profile" && "$profile" == "$profile_value"* ]]; then
                COMPREPLY+=("$profile_prefix$profile")
            fi
        done < <(
            {{
                printf '%s\\n' {' '.join(DEFAULT_PROFILES)}
                local profile_file
                for profile_file in /etc/slurm/cli.profiles "$HOME/.config/slurm-cli.profiles"; do
                    if [[ -r "$profile_file" && -f "$profile_file" ]]; then
                        sed -nE 's/^[[:space:]]*[[]profile:[[:space:]]*(.+)[]][[:space:]]*$/\\1/; t profile
                            b
                            :profile
                            s/[[:space:]]+$//
                            p' "$profile_file"
                    fi
                done
            }} | sort -u
        )
        compopt +o default +o bashdefault 2>/dev/null
        return 0
    fi

    if [[ $i -eq $COMP_CWORD && "$cur" == -* ]]; then
        COMPREPLY=($(compgen -W "{all_opts_str}" -- "$cur"))
        return
    fi

    if [[ $i == $((COMP_CWORD)) ]]; then
        if [[ $guessed != "no" ]]; then
            COMPREPLY=($(compgen -W "$guessed" -- "$cur"))
            return
        else
            COMPREPLY=($(compgen -W "{all_commands_str} {all_opts_str}" -- "$cur"))
            return
        fi
    fi

    # Handle standalone commands that don't take resource arguments
    if [[ "$cmd" == "show" && $j -lt $COMP_CWORD ]]; then
        case "$resource" in
            drainedtres|topoconf) cmd="$resource" ;;
        esac
    fi
    case "$cmd" in
        sbatch)
            [[ $prev == --kv ]] && return
            if [[ $cur == -* ]]; then
                COMPREPLY=($(compgen -W "{'--kv' if supports(['sbatch', '--kv']) else ''} --dry-run -v --verbose -h --help" -- "$cur"))
            else
                mapfile -t COMPREPLY < <(compgen -f -- "$cur")
            fi
            return
            ;;
        sacct)
            local sacct_cur="$cur" sacct_prefix="" sacct_partial="" sacct_fields=""
            local format_opt="$prev"
            if [[ "$prev" == "=" && $COMP_CWORD -ge 2 ]]; then
                format_opt="${{COMP_WORDS[COMP_CWORD-2]}}"
            fi
            if [[ $cur == --format=* ]]; then
                sacct_prefix="--format="
                sacct_cur="${{cur#--format=}}"
            elif [[ $format_opt != --format && $format_opt != -o ]]; then
                case "$prev" in
                    --jobs|-j|--starttime|-S|--endtime|-E|--user|-u) return ;;
                esac
                COMPREPLY=($(compgen -W "--format -o --jobs -j --starttime -S --endtime -E --user -u --parsable2 -P --noheader -n {'--kv' if supports(['sacct', '--kv']) else ''} --list-fields --dry-run -v --verbose -h --help" -- "$cur"))
                return
            fi
            [[ "$sacct_cur" == "=" ]] && sacct_cur=""
            local sacct_selected=","
            if [[ $sacct_cur == *,* ]]; then
                sacct_selected=",${{sacct_cur%,*}},"
                sacct_prefix+="${{sacct_cur%,*}},"
            fi
            sacct_partial="${{sacct_cur##*,}}"
            for field in {' '.join(supported_sacct_fields())}; do
                [[ "${{sacct_selected,,}}" != *",${{field,,}},"* ]] && sacct_fields+=" $field"
            done
            COMPREPLY=($(compgen -W "$sacct_fields" -- "$sacct_partial"))
            COMPREPLY=("${{COMPREPLY[@]/#/$sacct_prefix}}")
            return
            ;;
        load)
            if [[ $cur == -* ]]; then
                COMPREPLY=($(compgen -W "{'--declarative' if supports(['sacctmgr', 'load', 'declarative']) else ''} --yes -y --dry-run -v --verbose -h --help" -- "$cur"))
            else
                mapfile -t COMPREPLY < <(compgen -f -- "$cur")
            fi
            return
            ;;
        swait)
            [[ $prev == --timeout ]] && return
            COMPREPLY=($(compgen -W "{' '.join(flag for flag in ('--follow', '--timeout', '--quiet', '--verbose') if supports(['swait', flag]))} --dry-run -h --help" -- "$cur"))
            return
            ;;
        tasknode)
            COMPREPLY=($(compgen -W "task= --dry-run -v --verbose -h --help" -- "$cur"))
            return
            ;;
        getent|listjobs|liststeps)
            COMPREPLY=($(compgen -W "$(_slurm_cache_nodes) --dry-run -v --verbose -h --help" -- "$cur"))
            return
            ;;
        version|ping|reconfigure|takeover)
            # These commands take -v/--verbose and -h/--help options
            COMPREPLY=($(compgen -W "-v --verbose -h --help" -- "$cur"))
            return
            ;;
        token)
            # Token command takes lifespan= and username= options
            if [[ "$cur" == *=* ]]; then
                local key="${{cur%%=*}}"
                local val="${{cur#*=}}"
                case "$key" in
                    lifespan)
                        COMPREPLY=($(compgen -W "lifespan=1h lifespan=30m lifespan=1:00:00 lifespan=infinite" -- "$cur"))
                        ;;
                    username)
                        local users="$(_slurm_cache_users)"
                        COMPREPLY=($(compgen -W "${{users// / username=}}" -- "$cur"))
                        [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/username=}}")
                        ;;
                esac
            else
                COMPREPLY=($(compgen -W "lifespan= username= -v --verbose -h --help" -- "$cur"))
            fi
            return
            ;;
        assoc_mgr)
            # assoc_mgr command takes users=, accounts=, qos=, flags= options
            local assoc_flags="users assoc qos"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--verbose --dry-run --help" -- "$cur"))
            # Handle users=account= filter - only when cur is part of the filter
            elif [[ "$cur" == users=account=* ]]; then
                # cur contains full users=account=... pattern
                local cached_accounts="$(_slurm_cache_accounts)"
                local acct_val="${{cur#users=account=}}"
                COMPREPLY=($(compgen -W "$cached_accounts" -- "$acct_val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/users=account=}}")
            elif [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "account" && "$COMP_LINE" == *users=account=* ]]; then
                # Bash split: users = account = <value>
                local cached_accounts="$(_slurm_cache_accounts)"
                COMPREPLY=($(compgen -W "$cached_accounts" -- "$cur"))
            elif _slurm_parse_keyval "$cur" "$prev"; then
                case "$_key" in
                    flags)
                        _slurm_complete_value "$assoc_flags" "$_key" "$_val" "$cur"
                        ;;
                    users)
                        # Show account= filter first, then users
                        local cached_users="$(_slurm_cache_users)"
                        COMPREPLY=($(compgen -W "account= $cached_users" -- "$_val"))
                        [[ $cur == *=* && ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/users=}}")
                        ;;
                    accounts)
                        _slurm_complete_value "$(_slurm_cache_accounts)" "$_key" "$_val" "$cur"
                        ;;
                    qos)
                        _slurm_complete_value "$(_slurm_cache_qos)" "$_key" "$_val" "$cur"
                        ;;
                esac
            else
                COMPREPLY=($(compgen -W "users= accounts= qos= flags= -v --verbose --dry-run -h --help" -- "$cur"))
            fi
            return
            ;;
        drain)
            # Drain command takes nodes, filters (with optional - prefix for exclusion),
            # and optional --reason/-r or reason=
            local node_filters="partition= state= user= reservation= drain= drainreason="
            local neg_filters="not:partition= not:state= not:user= not:reservation= not:drain= not:drainreason="
            local node_states="idle alloc drain down mixed comp"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--reason --verbose --help" -- "$cur"))
            elif [[ "$prev" == "-r" || "$prev" == "--reason" ]]; then
                # Reason value - no completion
                return
            elif [[ "$cur" == reason=* ]] || [[ "$prev" == "reason" && "${{COMP_WORDS[COMP_CWORD-1]}}" == "=" ]]; then
                # reason= value - no completion
                return
            # Exclusion filters with not: prefix (handle both "cur=not:filter=val" and bash splitting on =)
            elif [[ "$cur" == not:partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:partition" ]]; then
                local val="${{cur#not:partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
            elif [[ "$cur" == not:state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:state" ]]; then
                local val="${{cur#not:state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
            elif [[ "$cur" == not:user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:user" ]]; then
                local val="${{cur#not:user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
            elif [[ "$cur" == not:reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:reservation" ]]; then
                local val="${{cur#not:reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:reservation=}}")
            elif [[ "$cur" == not:drain=* ]]; then
                COMPREPLY=("not:drain=REGEXP")
            # Positive filters
            elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
                local val="${{cur#partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
            elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
                local val="${{cur#state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
            elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
                local val="${{cur#user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
            elif [[ "$cur" == reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "reservation" ]]; then
                local val="${{cur#reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/reservation=}}")
            elif [[ "$cur" == drain=* ]]; then
                COMPREPLY=("drain=REGEXP")
            else
                local cached_nodes="$(_slurm_cache_nodes)"
                COMPREPLY=($(compgen -W "$node_filters $neg_filters reason= -r --reason -v --verbose -h --help $cached_nodes" -- "$cur"))
            fi
            return
            ;;
        undrain)
            # Undrain command takes nodes and filters (with optional - prefix for exclusion)
            local node_filters="partition= state= user= reservation= drain= drainreason="
            local neg_filters="not:partition= not:state= not:user= not:reservation= not:drain= not:drainreason="
            local node_states="idle alloc drain down mixed comp"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--verbose --help" -- "$cur"))
            # Exclusion filters with not: prefix (handle both "cur=not:filter=val" and bash splitting on =)
            elif [[ "$cur" == not:partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:partition" ]]; then
                local val="${{cur#not:partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
            elif [[ "$cur" == not:state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:state" ]]; then
                local val="${{cur#not:state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
            elif [[ "$cur" == not:user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:user" ]]; then
                local val="${{cur#not:user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
            elif [[ "$cur" == not:reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:reservation" ]]; then
                local val="${{cur#not:reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:reservation=}}")
            elif [[ "$cur" == not:drain=* ]]; then
                COMPREPLY=("not:drain=REGEXP")
            # Positive filters
            elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
                local val="${{cur#partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
            elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
                local val="${{cur#state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
            elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
                local val="${{cur#user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
            elif [[ "$cur" == reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "reservation" ]]; then
                local val="${{cur#reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/reservation=}}")
            elif [[ "$cur" == drain=* ]]; then
                COMPREPLY=("drain=REGEXP")
            else
                local cached_nodes="$(_slurm_cache_nodes)"
                COMPREPLY=($(compgen -W "$node_filters $neg_filters -v --verbose -h --help $cached_nodes" -- "$cur"))
            fi
            return
            ;;
        reboot)
            # Reboot command takes nodes, filters, asap, nextstate=, reason=
            local node_filters="partition= state= user= reservation= drain= drainreason="
            local neg_filters="not:partition= not:state= not:user= not:reservation= not:drain= not:drainreason="
            local node_states="idle alloc drain down mixed comp"
            local nextstates="RESUME DOWN"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--verbose --help" -- "$cur"))
            elif [[ "$cur" == nextstate=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "nextstate" ]]; then
                local val="${{cur#nextstate=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$nextstates" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/nextstate=}}")
            elif [[ "$cur" == reason=* ]] || [[ "$prev" == "reason" && "${{COMP_WORDS[COMP_CWORD-1]}}" == "=" ]]; then
                # reason= value - no completion
                return
            # Exclusion filters with not: prefix
            elif [[ "$cur" == not:partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:partition" ]]; then
                local val="${{cur#not:partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
            elif [[ "$cur" == not:state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:state" ]]; then
                local val="${{cur#not:state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
            elif [[ "$cur" == not:user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:user" ]]; then
                local val="${{cur#not:user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
            elif [[ "$cur" == not:reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:reservation" ]]; then
                local val="${{cur#not:reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:reservation=}}")
            elif [[ "$cur" == not:drain=* ]]; then
                COMPREPLY=("not:drain=REGEXP")
            # Positive filters
            elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
                local val="${{cur#partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
            elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
                local val="${{cur#state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
            elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
                local val="${{cur#user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
            elif [[ "$cur" == reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "reservation" ]]; then
                local val="${{cur#reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/reservation=}}")
            elif [[ "$cur" == drain=* ]]; then
                COMPREPLY=("drain=REGEXP")
            else
                local cached_nodes="$(_slurm_cache_nodes)"
                COMPREPLY=($(compgen -W "ALL asap nextstate= reason= $node_filters $neg_filters -v --verbose -h --help $cached_nodes" -- "$cur"))
            fi
            return
            ;;
        cancel-reboot)
            # Cancel reboot command takes nodes and filters
            local node_filters="partition= state= user= reservation= drain= drainreason="
            local neg_filters="not:partition= not:state= not:user= not:reservation= not:drain= not:drainreason="
            local node_states="idle alloc drain down mixed comp"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--verbose --help" -- "$cur"))
            # Exclusion filters with not: prefix
            elif [[ "$cur" == not:partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:partition" ]]; then
                local val="${{cur#not:partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
            elif [[ "$cur" == not:state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:state" ]]; then
                local val="${{cur#not:state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
            elif [[ "$cur" == not:user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:user" ]]; then
                local val="${{cur#not:user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
            elif [[ "$cur" == not:reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:reservation" ]]; then
                local val="${{cur#not:reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:reservation=}}")
            elif [[ "$cur" == not:drain=* ]]; then
                COMPREPLY=("not:drain=REGEXP")
            # Positive filters
            elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
                local val="${{cur#partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
            elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
                local val="${{cur#state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$node_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
            elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
                local val="${{cur#user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
            elif [[ "$cur" == reservation=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "reservation" ]]; then
                local val="${{cur#reservation=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local reservations="$(_slurm_cache_reservations)"
                COMPREPLY=($(compgen -W "$reservations" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/reservation=}}")
            elif [[ "$cur" == drain=* ]]; then
                COMPREPLY=("drain=REGEXP")
            else
                local cached_nodes="$(_slurm_cache_nodes)"
                COMPREPLY=($(compgen -W "$node_filters $neg_filters -v --verbose -h --help $cached_nodes" -- "$cur"))
            fi
            return
            ;;
        hold)
            # Hold command takes job IDs and job filters
            local job_filters="user= account= partition= state= name="
            local neg_job_filters="not:user= not:account= not:partition= not:state= not:name="
            local job_states="pending running suspended"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--user --verbose --help" -- "$cur"))
            elif [[ "$cur" == -* && "${{#cur}}" -eq 2 ]]; then
                COMPREPLY=($(compgen -W "-u -v -h" -- "$cur"))
            # Exclusion filters with not: prefix
            elif [[ "$cur" == not:user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:user" ]]; then
                local val="${{cur#not:user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$cached_users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
            elif [[ "$cur" == not:account=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:account" ]]; then
                local val="${{cur#not:account=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_accounts="$(_slurm_cache_accounts)"
                COMPREPLY=($(compgen -W "$cached_accounts" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:account=}}")
            elif [[ "$cur" == not:partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:partition" ]]; then
                local val="${{cur#not:partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
            elif [[ "$cur" == not:state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:state" ]]; then
                local val="${{cur#not:state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$job_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
            # Positive filters
            elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
                local val="${{cur#user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$cached_users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
            elif [[ "$cur" == account=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "account" ]]; then
                local val="${{cur#account=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_accounts="$(_slurm_cache_accounts)"
                COMPREPLY=($(compgen -W "$cached_accounts" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/account=}}")
            elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
                local val="${{cur#partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
            elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
                local val="${{cur#state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$job_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
            else
                local cached_jobs="$(_slurm_cache_jobs)"
                COMPREPLY=($(compgen -W "$job_filters $neg_job_filters -v --verbose -h --help $cached_jobs" -- "$cur"))
            fi
            return
            ;;
        release|top|requeue|suspend)
            # Job control commands take job IDs and job filters
            local job_filters="user= account= partition= state= name="
            local neg_job_filters="not:user= not:account= not:partition= not:state= not:name="
            local job_states="pending running suspended"
            if [[ "$cur" == --* ]]; then
                COMPREPLY=($(compgen -W "--verbose --help" -- "$cur"))
            # Exclusion filters with not: prefix
            elif [[ "$cur" == not:user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:user" ]]; then
                local val="${{cur#not:user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$cached_users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:user=}}")
            elif [[ "$cur" == not:account=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:account" ]]; then
                local val="${{cur#not:account=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_accounts="$(_slurm_cache_accounts)"
                COMPREPLY=($(compgen -W "$cached_accounts" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:account=}}")
            elif [[ "$cur" == not:partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:partition" ]]; then
                local val="${{cur#not:partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:partition=}}")
            elif [[ "$cur" == not:state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "not:state" ]]; then
                local val="${{cur#not:state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$job_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/not:state=}}")
            # Positive filters
            elif [[ "$cur" == user=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "user" ]]; then
                local val="${{cur#user=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_users="$(_slurm_cache_users)"
                COMPREPLY=($(compgen -W "$cached_users" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/user=}}")
            elif [[ "$cur" == account=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "account" ]]; then
                local val="${{cur#account=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_accounts="$(_slurm_cache_accounts)"
                COMPREPLY=($(compgen -W "$cached_accounts" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/account=}}")
            elif [[ "$cur" == partition=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "partition" ]]; then
                local val="${{cur#partition=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                local cached_partitions="$(_slurm_cache_partitions)"
                COMPREPLY=($(compgen -W "$cached_partitions" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/partition=}}")
            elif [[ "$cur" == state=* ]] || [[ "$prev" == "=" && "${{COMP_WORDS[COMP_CWORD-2]}}" == "state" ]]; then
                local val="${{cur#state=}}"
                [[ "$prev" == "=" ]] && val="$cur"
                COMPREPLY=($(compgen -W "$job_states" -- "$val"))
                [[ ${{#COMPREPLY[@]}} -gt 0 && "$cur" == *=* ]] && COMPREPLY=("${{COMPREPLY[@]/#/state=}}")
            else
                local cached_jobs="$(_slurm_cache_jobs)"
                COMPREPLY=($(compgen -W "$job_filters $neg_job_filters -v --verbose -h --help $cached_jobs" -- "$cur"))
            fi
            return
            ;;
        schedloglevel)
            # schedloglevel takes an optional level value
            COMPREPLY=($(compgen -W "0 1 yes no y n on off --dry-run -v --verbose -h --help" -- "$cur"))
            return
            ;;
        setdebug|sd)
            local debug_levels="quiet fatal error info verbose debug debug2 debug3 debug4 debug5"
            local level_set="no"
            for ((k=2; k<COMP_CWORD; k++)); do
                local w="${{COMP_WORDS[k]}}"
                case "$w" in
                    quiet|fatal|error|info|verbose|debug|debug2|debug3|debug4|debug5)
                        level_set="yes" ;;
                esac
            done
            if [[ "$level_set" == "no" ]]; then
                COMPREPLY=($(compgen -W "$debug_levels --dry-run -v --verbose -h --help" -- "$cur"))
            elif _slurm_parse_keyval "$cur" "$prev"; then
                case "$_key" in
                    nodes)
                        _slurm_complete_nodes_value "$_val" "$cur" "$_key" ;;
                    state|partition|user|reservation|drain)
                        if [[ "${{COMP_WORDS[COMP_CWORD-4]}}" == "nodes" ]] || \\
                           [[ "$cur" == "=" && "${{COMP_WORDS[COMP_CWORD-3]}}" == "nodes" ]]; then
                            _slurm_complete_nodes_value "$_key=$_val" "" "nodes"
                        fi ;;
                esac
            else
                COMPREPLY=($(compgen -W "nodes= --dry-run -v --verbose -h --help" -- "$cur"))
                compopt -o nospace 2>/dev/null
            fi
            return
            ;;
        setdebugflags|sdf)
            local debug_flags="Accrue Agent AuditRPCs Backfill BackfillMap BurstBuffer Cgroup CPU_Bind CpuFrequency Data DBD_Agent Dependency Elasticsearch Energy Federation FrontEnd Gang Gres GLOB_SILENCE Hetjob JobAccountGather JobComp JobContainer License Network NetworkRaw NO_CONF_HASH NodeFeatures Power Priority Profile Protocol Reservation Route Script SelectType Steps Switch TLS TraceJobs Triggers WorkQueue"
            if [[ "$cur" == +* ]]; then
                local partial="${{cur:1}}"
                COMPREPLY=($(compgen -W "$debug_flags" -- "$partial"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/+}}")
            elif [[ "$cur" =~ ^-[A-Z] ]] || [[ "$cur" == "-" ]]; then
                local partial="${{cur:1}}"
                COMPREPLY=($(compgen -W "$debug_flags" -- "$partial"))
                [[ ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/-}}")
            elif _slurm_parse_keyval "$cur" "$prev"; then
                case "$_key" in
                    nodes)
                        _slurm_complete_nodes_value "$_val" "$cur" "$_key" ;;
                    state|partition|user|reservation|drain)
                        if [[ "${{COMP_WORDS[COMP_CWORD-4]}}" == "nodes" ]] || \\
                           [[ "$cur" == "=" && "${{COMP_WORDS[COMP_CWORD-3]}}" == "nodes" ]]; then
                            _slurm_complete_nodes_value "$_key=$_val" "" "nodes"
                        fi ;;
                esac
            else
                COMPREPLY=($(compgen -W "nodes= --dry-run -v --verbose -h --help" -- "$cur"))
                compopt -o nospace 2>/dev/null
            fi
            return
            ;;
        drainedtres)
            COMPREPLY=($(compgen -W "TresName= NodeName= {'--exact' if supports(['scontrol', '--exact', 'show', 'drainedtres']) else ''} --dry-run -v --verbose -h --help" -- "$cur"))
            return
            ;;
        bbstat|burstbuffer|daemons|dwstat|topology|topoconf)
            COMPREPLY=($(compgen -W "--dry-run -v --verbose -h --help" -- "$cur"))
            return
            ;;
        pstats)
            # "--opt=<TAB>" makes "=" its own word: the option is the previous word
            local opt="$prev" val="$cur"
            if [[ "$cur" == "=" ]]; then
                val=""
            elif [[ "$prev" == "=" ]]; then
                opt="${{COMP_WORDS[COMP_CWORD-2]}}"
            fi
            case "$opt" in
                --header)
                    COMPREPLY=($(compgen -W "{header_modes}" -- "$val"))
                    return ;;
                --style)
                    COMPREPLY=($(compgen -W "{' '.join(STYLE_OPTIONS)}" -- "$val"))
                    return ;;
                --delimiter|-d)
                    return ;;
                --profile-str|--format|-o)
                    # comma-separated field names (sort marks and templates are not completed)
                    local prefix="" partial="$val" selected=""
                    if [[ "$val" == *,* ]]; then
                        prefix="${{val%,*}},"
                        partial="${{val##*,}}"
                        selected=",${{val%,*}},"
                    fi
                    local remaining=""
                    for f in {pstats_fields}; do
                        [[ "$selected" != *",$f,"* ]] && remaining="$remaining $f"
                    done
                    COMPREPLY=($(compgen -W "$remaining" -- "$partial"))
                    [[ -n "$prefix" && ${{#COMPREPLY[@]}} -gt 0 ]] && COMPREPLY=("${{COMPREPLY[@]/#/$prefix}}")
                    return ;;
            esac
            if [[ "$cur" == -* ]]; then
                COMPREPLY=($(compgen -W "-u --users -a --accounts -s --states -U --by-user --header -H --no-header -o --format --profile-str -P --profile -j --json --csv -p --pretty -z --zebra -d --delimiter --style -h --help" -- "$cur"))
            else
                COMPREPLY=($(compgen -W "$(_slurm_cache_partitions)" -- "$cur"))
            fi
            return
            ;;
        autocomplete|help|resources)
            # These commands take -h/--help option
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
    esac

    i=$((i+1))
    guessed="no"
    # Resource matching - generated from RESOURCES config
    case "$resource" in
{resource_case_patterns}
    esac

    local write_resources=""
    case "$cmd" in
        create) write_resources="{' '.join(create_resources)}" ;;
        update) write_resources="{' '.join(update_resources)}" ;;
        delete) write_resources="{' '.join(delete_resources)}" ;;
    esac
    if [[ -n "$write_resources" && "$guessed" != "no" && " $write_resources " != *" $guessed "* ]]; then
        return 0
    fi

    if [[ "$cmd" == "update" && "$guessed" == "tres" ]]; then
        {'true' if tres_update_supported else 'false'} || return
        local _op="="
        if [[ $j -ge $COMP_CWORD ]]; then
            COMPREPLY=($(compgen -W "tres" -- "$cur"))
            return
        fi
        if _slurm_parse_keyval "$cur" "$prev"; then
            case "$_key" in
                action) _slurm_complete_value "Drain Resume SetDrain" "$_key" "$_val" "$cur" ;;
                index|uuid|count) _slurm_complete_value "ALL" "$_key" "$_val" "$cur" ;;
                tresname) _slurm_complete_value "gres/gpu cpu mem" "$_key" "$_val" "$cur" ;;
            esac
            return
        fi
        COMPREPLY=($(compgen -W "TresName= NodeName= Action= Index= Uuid= Count= Reason= --dry-run -v --verbose -h --help" -- "$cur"))
        return
    fi

    # echo "i=$i j=$j COMP_CWORD=$COMP_CWORD \\
    # guessed=$guessed resource=$resource"

    # If resource is empty or we're completing the resource position,
    # show resource list
    if [[ -z "$resource" ]] || [[ $j -ge $COMP_CWORD ]]; then
        if [[ "$guessed" == "dumps" || "$guessed" == "archive" ]]; then
            return 0
        fi
        if [[ $guessed != "no" ]]; then
            COMPREPLY=($(compgen -W "$guessed" -- "$cur"))
            return
        elif [[ -n "$write_resources" ]]; then
            COMPREPLY=($(compgen -W "$write_resources" -- "$cur"))
            return
        else
            # Base resources for all commands
            local all_resources="reservations nodes partitions accounts \\
                qos users coordinators problems stats associations resources \\
                licenses bad runawayjobs tres transactions jobs"
            # Events are read-only, only available for show command
            if [[ "$cmd" == "show" ]]; then
                all_resources="$all_resources events {' '.join(name for name in ('drainedtres', 'topoconf') if command_supported(name))}"
            fi
            COMPREPLY=($(compgen -W "$all_resources" -- "$cur"))
            return
        fi
    fi

    # Handle options that come after the resource
    # Check if previous word needs a value
    case "$prev" in
        --style)
            COMPREPLY=($(compgen -W "{' '.join(STYLE_OPTIONS)}" -- "$cur"))
            return
            ;;
        =)
            # Handle --header=value format (when = is a separate word)
            if [[ ${{COMP_CWORD}} -ge 2 ]]; then
                local opt="${{COMP_WORDS[COMP_CWORD-2]}}"
                if [[ "$opt" == "--header" ]]; then
                    COMPREPLY=($(compgen -W "{header_modes}" -- "$cur"))
                    return
                fi
            fi
            ;;
        --header)
            [[ "$cur" == "=" ]] && cur=""
            COMPREPLY=($(compgen -W "{header_modes}" -- "$cur"))
            return
            ;;
        --delimiter|-d|--cache-timeout|-t)
            # These options need a value, no completion
            return
            ;;
        --profile-str|--format|-o)
            # Complete with available fields for the resource
            local fields=""
            case "$guessed" in
                jobs) fields="kv job_id name user_name account partition job_state time_limit endlimit node_count nodes cpus gres submit_time start_time end_time priority reason command working_directory" ;;
                nodes) fields="name state cpus real_memory gres partitions features reason alloc_cpus alloc_memory cert_flags drained_tres gres_chunks hres kv max_drained_tres parameters suspend_time tls_cert_last_renewal topology" ;;
                partitions) fields="kv partitionname defsegmentsize state nodes totalnodes totalcpus maxtime default defaulttime defmempercpu defmempernode allowgroups allowaccounts allowqos denyaccounts denyqos maxnodes minnodes maxcpuspernode maxcpuspersocket maxmempercpu maxmempernode prioritytier priorityjobfactor preemptmode gracetime oversubscribe overtimelimit qos alternate allocnodes cpubind disablerootjobs exclusive exclusiveuser hidden jobdefaults lln powerdownonidle reqresv rootonly shared tresbillingweights" ;;
                accounts) fields="name description organization coordinators flags" ;;
                users) fields="name default_account admin_level coordinators default_qos" ;;
                qos) fields="name id priority max_wall max_jobs max_submit flags preempt preempt_mode grace_time max_jobs_count max_tres_minutes_total tres_decay_half_life" ;;
                reservations) fields="kv name start_time end_time nodes users accounts partition state flags" ;;
                associations) fields="account user cluster partition parent_account qos default_qos shares grp_jobs grp_submit tres_decay_half_life" ;;
                coordinators) fields="account name" ;;
                events) fields="time cluster node state reason user" ;;
            esac
            if [[ -n "$fields" ]]; then
                # Handle comma-separated fields: filter out already selected ones
                local prefix="" partial=""
                if [[ "$cur" == *,* ]]; then
                    prefix="${{cur%,*}},"
                    partial="${{cur##*,}}"
                    # Filter out already selected fields
                    local selected="${{cur%,*}}"
                    local remaining=""
                    for f in $fields; do
                        if [[ ",$selected," != *",$f,"* ]]; then
                            remaining="$remaining $f"
                        fi
                    done
                    fields="$remaining"
                else
                    partial="$cur"
                fi
                COMPREPLY=($(compgen -W "$fields" -- "$partial"))
                # Add prefix to each completion
                if [[ -n "$prefix" ]]; then
                    COMPREPLY=("${{COMPREPLY[@]/#/$prefix}}")
                fi
            fi
            return
            ;;
    esac

    # If current word starts with -, show options
    if [[ "$cur" == -* ]]; then
        COMPREPLY=($(compgen -W "{all_opts_str}" -- "$cur"))
        return
    fi

    # command current_autocomplete_word_index
    # Use guessed (full name) instead of resource (partial name)
    # Check if the autocomplete function exists before calling it
    if type "_slurm_cli_${{guessed}}_autocomplete" &>/dev/null; then
        _slurm_cli_${{guessed}}_autocomplete "$cmd" "$j"
    fi

    # echo "${{COMP_REPLY[@]}}"
}}
"""
    )  # noqa: E501  # noqa: E501
    # Print common helper functions first
    print(get_common_autocomplete_functions())
    # Print resource-specific autocomplete functions
    print(Reservation.generate_autocomplete_options())
    print(Qos.generate_autocomplete_options())
    print(Account.generate_autocomplete_options())
    print(Association.generate_autocomplete_options())
    print(Coordinator.generate_autocomplete_options())
    print(Event.generate_autocomplete_options())
    print(Job.generate_autocomplete_options())
    print(User.generate_autocomplete_options())
    print(Partition.generate_autocomplete_options())
    print(Node.generate_autocomplete_options())
    print(
        """
# Register the completion function for various invocation methods
complete -o default -o bashdefault -o nosort -F _slurm_cli_initialize_autocomplete slurm-cli
complete -o default -o bashdefault -o nosort -F _slurm_cli_initialize_autocomplete ./slurm-cli
    """
    )  # noqa: E501
