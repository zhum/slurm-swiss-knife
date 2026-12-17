# Output Profiles

Output profiles allow you to customize how slurm-cli displays resource information.

## Profile Basics

Profiles control:

- Which columns are displayed
- Column order
- Value formatting and styling
- Template-based custom output

## Using Profiles

### Named Profiles

Use predefined profiles with `--profile`:

```bash
slurm-cli show partitions --profile=compact
slurm-cli show users --profile=detailed
```

### Inline Profiles

Specify profile options inline with `--profile-str`:

```bash
# Show specific columns
slurm-cli show users --profile-str='users.columns=name,adminlevel'

# Show all columns
slurm-cli show qos --profile-str='*'

# Custom template
slurm-cli show accounts --profile-str='accounts.template=[cyan]{name}[/] - {description}'
```

## Profile Configuration Files

Profiles are loaded from:

1. `/etc/slurm/cli.profiles` (system-wide)
2. `~/.config/slurm-cli.profiles` (user-specific)

The wheel and source distribution include `slurm_cli/slurm-cli.profiles`,
with every built-in profile commented out and extra examples for sorted jobs,
conditional reservation summaries, and aligned output. To copy it to your user
configuration using the Python environment where slurm-cli is installed:

```bash
python3 - <<'PY'
from importlib.resources import files
from pathlib import Path

target = Path.home() / ".config" / "slurm-cli.profiles"
target.parent.mkdir(parents=True, exist_ok=True)
with target.open("x", encoding="utf-8") as output:
    output.write(files("slurm_cli").joinpath("slurm-cli.profiles").read_text(encoding="utf-8"))
print(target)
PY
```

This refuses to overwrite an existing file. Uncomment a `[profile:NAME]` header
and the desired settings, then select it with `slurm-cli -P NAME show jobs`.
Editing `[profile:default]` changes the default output. Package installation
does not write to your home directory.

See the [executable example](profiles-demo.md) for a demonstration in a temporary
configuration directory.

### Configuration Syntax

```ini
# Profile name in brackets
[profile:compact]
# Resource-specific settings
partitions.columns=name,state,nodes
qos.columns=name,priority
users.columns=name,adminlevel

[profile:detailed]
partitions.columns=name,state,nodes,cpus,memory,timelimit
users.columns=name,adminlevel,default.account,associations

[profile:oneline]
partitions.template=[cyan]{name}[/]: {state} ({nodes} nodes)
```

## Profile Options

### Columns

Specify which columns to display:

```bash
# Comma-separated column names
--profile-str='users.columns=name,adminlevel,default.account'

# All columns
--profile-str='*'
```

### Templates

Use Rich markup for formatted output:

```bash
# Basic template
--profile-str='users.template={name} - {adminlevel}'

# With colors
--profile-str='users.template=[cyan]{name}[/] ([yellow]{adminlevel}[/])'

# Multi-line
--profile-str='users.template={name}\n  Admin: {adminlevel}\n  Account: {default.account}'
```

#### Field width

`{field:WIDTH}` pads a field so template output lines up. `WIDTH` is
`[-|+|=]N[!][+]`:

| Part | Meaning |
|------|---------|
| `-N` / `+N` / `=N` | Left (default), right or center alignment in `N` characters |
| `N!` | Truncate values longer than `N` (otherwise the field expands) |
| `N+` | `N` is a minimum; the width becomes the widest value over all rows |
| `::` | Shortcut for `0+`: width of the widest value. Alignment goes after (`::+`) or between (`:+:`) |

```bash
--profile-str='users.template={name:-12+} {default_account:+8!}'

# Auto width, right-aligned account
--profile-str='users.template={name::} {default_account::+}'
```

#### Header line

Templates print no header by default. Ask for one on the command line, in a profile or
in the environment:

| Setting | Effect |
|---------|--------|
| `--header=MODE` | `full`, `short`, `trunc` or `none` |
| `-H` | Same as `--header=full` |
| `--no-header` | Same as `--header=none` |
| `resource.header=MODE` | In an inline string or profile file |
| `resource.titles.FIELD=Full\|Short` | Override a title (`Full` alone sets only the full title) |
| `SLURM_CLI_HEADER=MODE` | Environment default |

Precedence: command line, inline string, profile file, environment.

| Mode | Titles | Column width |
|------|--------|--------------|
| `full` | `State`, `Nodes Idle` | A title widens its column |
| `short` | `STAT`, `NOID` | A title widens its column |
| `trunc` | Full titles | Titles do not widen: cut to the width of the field |

```bash
slurm-cli pstats -H -o '{name::} {state::} {nodes_idle::+} {cpu_free::+}'
slurm-cli show nodes --header=short -o '{name::} {state::}'
slurm-cli pstats --header=trunc -o '{name:-8} {state:-3}'
slurm-cli show nodes -o 'nodes.header=full;nodes.titles.name=Host|H;{name::}'
```

How it works:

- Fields get automatic width, so titles line up: `{f}` acts as `{f::}` and `{f:N}` as `{f:N+}`.
  A field with `!` keeps its fixed width and its title is cut to it.
- Literal text between fields is blank in the header; `{?field ...}` blocks are skipped.
- No header is printed for multi-line templates or when there is nothing to show.
- Titles are the field name with spaces (`nodes_idle` is `Nodes Idle`, `TotalCPUs` is
  `Total CPUs`). Built-in short titles are curated for the known fields (`job_id` is `JOBID`,
  `grp_tres` is `GRPTR`, ...; see `src/slurm_cli/utils/titles.py`); other fields get the first 4
  letters of a one-word name, or the first 2 letters of each word (`nodes_idle` is `NOID`).
  Profiles can override both with `RESOURCE.titles.FIELD=Full|Short`.
- For `pstats` the header mode also applies to tables and CSV (default there: `full`).

### Styles

Apply Rich styles to columns:

```bash
--profile-str='users.styles.name=cyan bold,users.styles.adminlevel=yellow'
```

### Sorting

Add `+` or `-` suffix to a column name to sort by that column:

```bash
# Sort by name ascending
slurm-cli show accounts --profile-str='name+,description'

# Sort by priority descending
slurm-cli show qos --profile-str='priority-,name'

# Sort jobs by job_id descending
slurm-cli show jobs --profile-str='job_id-,user_name,job_state'
```

Only the first column with a sort marker is used for sorting.

In configuration files:

```ini
[sorted]
accounts.columns=name+,description,organization
qos.columns=priority-,name,flags
jobs.columns=job_id-,user_name,partition,job_state
```

**Note:** For hierarchical resources (like associations in tree mode), sorting is applied within each hierarchy level independently.

## Available Fields by Resource

### Users

| Field | Description |
|-------|-------------|
| `name` | Username |
| `adminlevel` / `administrator_level` | Admin level (None/Admin/Operator) |
| `default.account` | Default account |
| `default.wckey` | Default WCKey |
| `associations` | User associations |

### Accounts

| Field | Description |
|-------|-------------|
| `name` | Account name |
| `description` | Account description |
| `organization` | Organization name |
| `coordinators` | Account coordinators |
| `parent` | Parent account |

### QoS

| Field | Description |
|-------|-------------|
| `name` | QoS name |
| `id` | QoS ID |
| `priority` | Priority value |
| `usage_factor` | Usage factor |
| `flags` | QoS flags |
| `preempt_mode` | Preemption mode |
| `max_wall` | Max wall time |
| `max_jobs_per_user` | Max jobs per user |
| `max_tres_per_job` | Max TRES per job |

### Partitions

| Field | Description |
|-------|-------------|
| `name` | Partition name |
| `state` | Partition state |
| `nodes` | Number of nodes |
| `NodeSets` | NodeSet names or `ALL` from Slurm's `NodeSets` field; empty when absent |
| `cpus` | Total CPUs |
| `memory` | Total memory |
| `timelimit` | Default time limit |
| `maxtime` | Maximum time limit |

`NodeSets=ALL` is omitted from standard pretty output. Named NodeSets are
displayed normally. JSON and CSV retain the reported value. Select the field
explicitly with columns or a template:

```bash
slurm-cli show partitions -o 'partitions.columns=partitionname,NodeSets'
slurm-cli show partitions -o 'partitions.template={PartitionName}: {NodeSets}'
```

Templates render an absent value as `-`. Use `{?NodeSets NodeSets: {NodeSets}}`
to omit the text when the field is absent or equals `ALL`.
Both `--list-fields=partitions` and `show partitions --list-fields` describe it.

### Partition statistics (pstats)

Resource name: `pstats` (e.g. `-o 'pstats.columns=name,cpu_free'`; a bare list or
template is applied to `pstats` automatically). Default columns: `name`, `state`,
`nodes`, `nodes_*`, `cpu`, `cpu_free`, `gpu`, `gpu_free`, `mem`, `mem_free`, `jobs_*`.

| Field | Description |
|-------|-------------|
| `name` | Partition name (user name with `--by-user`) |
| `state`, `max_time` | Partition state and time limit |
| `nodes` | Total nodes |
| `nodes_idle`, `nodes_mixed`, `nodes_alloc`, `nodes_drain`, `nodes_down`, `nodes_other` | Nodes per state group |
| `cpu`, `gpu`, `mem` | `used/total` (memory in GiB) |
| `cpu_used`, `cpu_total`, `cpu_free` | CPUs in use / total / free |
| `gpu_used`, `gpu_total`, `gpu_free` | GPUs in use / total / free |
| `mem_used`, `mem_total`, `mem_free` | Memory GiB in use / total / free |
| `jobs_running`, `jobs_pending`, `jobs_other` | Jobs per state group |
| `users_total`, `users_running`, `users_pending`, `users_other` | Distinct users with jobs (any / running / pending / other) |
| `accounts_total`, `accounts_running`, `accounts_pending`, `accounts_other` | Same for accounts |

Free resources exclude idle capacity of drained and down nodes.

Additional fields with `--by-user` (`name`, `jobs_*`, `cpu_used` and `gpu_used` also apply):

| Field | Description |
|-------|-------------|
| `partition` | Using it gives one row per partition+user pair |
| `jobs` | Jobs as `running/pending/total` |
| `jobs_total` | All jobs |
| `nodes_running` | Distinct nodes used by running jobs |
| `nodes_pending` | Nodes requested by pending jobs (summed per job) |
| `cpus_running`, `cpus_pending` | CPUs of running / requested by pending jobs |
| `gpus_running`, `gpus_pending` | GPUs of running / requested by pending jobs |
| `partitions` | `partition:run/pend/other` for every partition |
| *(partition name)* | `run/pend/other` for that partition |

### Nodes

| Field | Description |
|-------|-------------|
| `name` | Node name |
| `state` | Node state |
| `cpus` | Number of CPUs |
| `memory` | Memory (MB) |
| `partitions` | Assigned partitions |
| `reason` | State reason |

### Reservations

| Field | Description |
|-------|-------------|
| `name` | Reservation name |
| `state` | Reservation state |
| `starttime` | Start time |
| `endtime` | End time |
| `duration` | Duration |
| `nodes` | Reserved nodes |
| `users` | Allowed users |

## Rich Markup Reference

Templates support Rich markup:

### Colors

```
[red]text[/]
[green]text[/]
[blue]text[/]
[cyan]text[/]
[yellow]text[/]
[magenta]text[/]
```

### Styles

```
[bold]text[/]
[italic]text[/]
[underline]text[/]
[strike]text[/]
```

### Combined

```
[bold cyan]text[/]
[red on white]text[/]
```

## Example Profiles

### Compact Admin View

```ini
[admin]
users.columns=name,adminlevel,default.account
users.styles.adminlevel=yellow
accounts.columns=name,organization,parent
qos.columns=name,priority,max_wall
```

### Detailed Output

```ini
[detailed]
partitions.template=[bold cyan]{name}[/]\n  State: {state}\n  Nodes: {nodes}\n  CPUs: {cpus}\n  Memory: {memory}
```

### CSV-Friendly

```ini
[export]
users.columns=name,adminlevel,default.account,associations
```

## Help Command

View available fields for any resource:

```bash
# List fields for a specific resource (global option)
slurm-cli --list-fields=users
slurm-cli --list-fields=jobs
slurm-cli --list-fields=partitions

# List fields for all resources
slurm-cli --list-fields

# List fields at show command level (recommended)
slurm-cli show jobs --list-fields
slurm-cli show nodes -L
slurm-cli show partitions --list-fields

# List all fields via show command
slurm-cli show --list-fields

# Alternative: use --profile-str=help with show command
slurm-cli show partitions --profile-str=help
slurm-cli show users --profile-str=help
```

