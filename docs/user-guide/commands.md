# Commands Overview

Slurm CLI provides a unified interface for managing Slurm resources through four main commands.

## Command Structure

```
slurm-cli <command> <resource> [name] [options] [key=value ...]
```

## Supported Slurm features

The first use checks installed Slurm commands, subcommands, and advertised flags,
then saves the result in the private Slurm CLI cache. Unsupported operations are
blocked, and available query optimizations and format fallbacks are selected
from that saved result. To refresh it after a cluster upgrade or a failed check:

```bash
slurm-cli recheck-features
```

The command prints a JSON capability report. See the [feature-check demo](slurm-features-demo.md)
for cache behavior, query selection, and limitations.

Resource data, event caches and completion lists are isolated by cluster/client
context. Changing the Slurm configuration, relevant environment variables or
client installation selects a separate cache. Legacy unscoped caches are ignored
and refreshed on demand. Regenerate and source installed Bash completion after
updating: `source <(slurm-cli autocomplete)`.

Empty positive node filters keep the selection empty. Job exclusions apply to
cancellation even with `user=` filters. Failed filter queries and invalid regular
expressions stop writes; native write failures return a nonzero exit status.
See the [executable safety demo](../development/audit-safety-demo.md).

## Automatic Resource Type Detection

When you specify an item name without a resource type, slurm-cli can automatically detect the resource type:

1. **By prefix**: Resource names are recognized by their prefix
   - `j*` → jobs
   - `part*` → partitions
   - `node*` → nodes
   - `user*` → users
   - `qos*` → qos
   - `acc*` → accounts
   - `res*` → reservations
   - `coord*` → coordinators
   - `ev*` → events
   - `lic*` → licenses

1. **By numeric ID**: Numeric values are recognized as job IDs
   - `12345` → job ID
   - `12345_1` → array job ID

1. **By cached item name**: If the name matches a known item from cache

```bash
# These are equivalent when 'gpu' is a known partition:
slurm-cli show gpu
slurm-cli show partitions gpu

# Job IDs are automatically detected:
slurm-cli show 12345
slurm-cli show jobs 12345
```

## Show Command

Display information about Slurm resources.

**Aliases:** `show`, `sh`, `s`, `list`, `get`

### Syntax

```bash
slurm-cli show <resource> [name] [filters...] [options]
```

### Options

| Option | Description |
|--------|-------------|
| `--json` | Output in JSON format |
| `--csv` | Output in CSV format |
| `--delimiter=CHAR` | CSV delimiter (default: `;`) |
| `--profile=NAME` | Use named output profile |
| `--profile-str=STR` | Inline profile specification |
| `--zebra` | Zebra striping for tables |
| `--tree`, `-T` | Hierarchical tree view (associations only) |
| `--indent=STR` | Indentation string for tree mode (default: two spaces) |
| `--force-cache-update` | Refresh cached data |

### Examples

```bash
# Show all partitions
slurm-cli show partitions

# Show specific partition
slurm-cli show partitions gpu

# Show in JSON format
slurm-cli show qos --json

# Show with filter
slurm-cli show users defaultaccount=myaccount

# Show all fields
slurm-cli show users --profile-str='*'
```

## Create Command

Create new Slurm resources.

**Aliases:** `create`, `c`, `add`, `new`

### Syntax

```bash
slurm-cli create <resource> <name> [key=value ...]
```

### Examples

```bash
# Create user
slurm-cli create users newuser account=myaccount defaultaccount=myaccount

# Create account
slurm-cli create accounts myaccount organization=myorg parent=root

# Create QoS
slurm-cli create qos highprio priority=100 maxwall=24:00:00

# Create reservation
slurm-cli create reservations myres starttime=now duration=1-00:00:00 \
    nodecnt=4 users=testuser

# Create with verbose output
slurm-cli create accounts newaccount --verbose
```

## Update Command

Modify existing Slurm resources.

**Aliases:** `update`, `u`, `edit`, `mod`, `modify`

### Syntax

Two modes are supported:

**Simple Mode (by name):**
```bash
slurm-cli modify <resource> <name> set key=value [key=value ...]
```

**WHERE/SET Mode (bulk update):**
```bash
slurm-cli modify <resource> where_key=value [...] set key=value [...]
```

### Options

| Option | Description |
|--------|-------------|
| `--yes`, `-y` | Skip confirmation prompt |
| `--dry-run` | Show what would be changed |
| `--verbose`, `-v` | Verbose output |

### Examples

```bash
# Simple update by name
slurm-cli modify users testuser set adminlevel=admin

# Update multiple fields
slurm-cli modify qos normal set priority=50 maxwall=48:00:00

# WHERE/SET mode - bulk update
slurm-cli modify users account=oldaccount set defaultaccount=newaccount

# Dry run - see what would change
slurm-cli modify qos priority=100 set priority=200 --dry-run

# Skip confirmation
slurm-cli modify accounts myaccount set description="Updated" --yes
```

## Delete Command

Remove Slurm resources.

**Aliases:** `delete`, `d`, `del`, `rm`, `remove`

### Syntax

```bash
slurm-cli delete <resource> <name> [options]
```

### Options

| Option | Description |
|--------|-------------|
| `--yes`, `-y` | Skip confirmation prompt |
| `--verbose`, `-v` | Verbose output |

### Examples

```bash
# Delete with confirmation
slurm-cli delete users olduser

# Delete without confirmation
slurm-cli delete users olduser --yes

# Short form
slurm-cli del qos oldqos -y
```

## Node Filter Syntax

When specifying nodes in commands (e.g., for partitions or reservations), you can use filter syntax instead of explicit node names:

| Filter | Description |
|--------|-------------|
| `partition=NAME` | All nodes from the specified partition |
| `state=STATE` | All nodes with the specified state (idle, alloc, drain, etc.) |
| `user=USERNAME` | All nodes running jobs by the specified user |
| `reservation=NAME` | All nodes in the specified reservation |
| `drain=REGEXP` | All nodes whose drain reason matches REGEXP (case-insensitive) |
| `drainreason=REGEXP` | Alias for `drain=` |

### Examples

```bash
# Update reservation to use all nodes from partition 'cpu'
slurm-cli update reservations maint nodes=partition=cpu

# Update partition to include nodes from another partition
slurm-cli update partitions backup nodes=partition=gpu

# Create reservation with idle nodes
slurm-cli create reservations idle_test nodes=state=idle starttime=now duration=1:00:00

# Show nodes used by a specific user
slurm-cli show nodes user=john
```

### Multiple Filters and Exclusions

Node filters support combining multiple filters and exclusions:

- **Multiple positive filters**: INTERSECTED (AND logic) - nodes must match ALL filters
- **Exclusion filters**: Use `not:` prefix to exclude nodes matching the filter

```bash
# Show drained nodes from gpu partition (nodes that are IN gpu AND have state drain)
slurm-cli show nodes partition=gpu state=drain

# Show drained nodes excluding those with hardware check reason
slurm-cli show nodes state=drain 'not:drainreason=HC.*'

# Show events for nodes in partition (filters work for events too)
slurm-cli show events partition=gpu

# Drain all idle nodes except those in a reservation
slurm-cli drain state=idle 'not:reservation=maint' reason="Taking offline"

# Undrain nodes by drain reason pattern
slurm-cli undrain drainreason="scheduled.*maintenance"

# Cancel reboot for nodes except those in maintenance
slurm-cli cancel-reboot partition=gpu 'not:reservation=maint'

# Complex filter: drained GPU nodes, exclude hardware checks, exclude reserved
slurm-cli show nodes partition=gpu state=drain 'not:drainreason=HC.*' 'not:reservation=maint'
```

The node filter is resolved at command execution time, so it always uses the current state of the cluster.

All commands that accept node lists support the full set of node filters: `show nodes`, `show events`, `drain`, `undrain`/`resume`, `reboot`, and `cancel-reboot`.

## Global Options

These options work with any command:

| Option | Description |
|--------|-------------|
| `--help`, `-h` | Show help message |
| `--version` | Show version |
| `--yes`, `-y` | Skip confirmations (delete/update) |
| `--dry-run` | Show what would be done without making changes |
| `--no-dry-run` | Override `SLURM_CLI_DRYRUN` env var |
| `--inspect`, `-i` | Print each native Slurm command to stderr before it runs |

Use `slurm-cli --inspect get jobs` to see the shell-quoted command alongside
the normal results. Capability checks are labeled separately. A cache hit
can return results without a native query. Add `--force-update` to refresh
cached resource data. JSON and CSV results still go to stdout.

See the [executable inspect example](../development/inspect-demo.md).

## Environment Variables

| Variable | Description |
|----------|-------------|
| `SLURM_CLI_DRYRUN` | Set to `y`, `yes`, `1`, or `true` to enable dry-run mode globally |

### Dry-Run Mode

Dry-run mode shows what would be done without making actual changes. It can be enabled in three ways:

1. **Environment variable**: `SLURM_CLI_DRYRUN=y`
1. **Global option**: `slurm-cli --dry-run ...`
1. **Command option**: `slurm-cli delete ... --dry-run`

The `--no-dry-run` option overrides the environment variable:

```bash
# Enable dry-run via env var
export SLURM_CLI_DRYRUN=y
slurm-cli delete users testuser  # Shows dry-run output

# Override to actually execute
slurm-cli --no-dry-run delete users testuser  # Actually deletes
```

Use `slurm-cli -i --dry-run get nodes` to preview the native listing command
without querying Slurm or reading cached nodes. `pstats` previews its node,
job, and partition queries in order. For read previews, specify the resource
type and use literal targets for selectors that would require a live lookup.
Use `slurm-cli -i --dry-run create qos testonly grpwall=1000` to preview the
exact `sacctmgr create` command. Create previews use the same argument handling
and validation as the corresponding write.
`slurm-cli -i --dry-run delete qos testonly` previews the exact deletion
command. For commands that act on several targets, inspection prints each
native command in order.
`slurm-cli -i autocomplete` reports `Slurm: no native command to run` on stderr
and keeps the generated Bash script on stdout. The same notice applies to other
local commands such as `help`, `resources`, and `skill`.
Write previews may read Slurm to resolve dynamic targets before displaying the
proposed change. First-run capability probes can still run when no report is
saved. `slurm-cli --dry-run recheck-features` lists the probe plan without
running Slurm or refreshing the saved report. Follow-up probes are marked
conditional because they depend on the client's help output.

## Command Aliases Reference

### Verb Aliases

| Command | Aliases |
|---------|---------|
| `show` | `sh`, `s`, `list`, `get` |
| `create` | `c`, `add`, `new` |
| `update` | `u`, `edit`, `mod`, `modify` |
| `delete` | `d`, `del`, `rm`, `remove` |

### Resource Aliases

| Resource | Aliases |
|----------|---------|
| `partitions` | `part`, `parts` |
| `nodes` | `node` |
| `users` | `user` |
| `accounts` | `acc`, `account` |
| `qos` | `q` |
| `reservations` | `res`, `reservation` |
| `associations` | `assoc`, `association` |
| `coordinators` | `coord`, `coordinator` |
| `events` | `event`, `ev` |

## Control Commands

These commands directly interact with the Slurm controller (slurmctld).

### Version

Show slurm-cli and Slurm version information.

**Aliases:** `version`, `ver`, `v`

```bash
slurm-cli version
slurm-cli ver
```

### Reconfigure

Force slurmctld to re-read its configuration file.

`update config ...` cannot edit configuration settings and returns an error,
including in dry-run mode. Edit the Slurm configuration through your site's
configuration management, then run `slurm-cli reconfigure` to reload it.
See the [executable read/configuration demo](../development/read-config-safety-demo.md).

**Aliases:** `reconfigure`, `reconf`, `rec`

```bash
slurm-cli reconfigure
slurm-cli reconf
slurm-cli rec -v  # verbose output
```

### Ping

Check if the Slurm controller is responding.

**Aliases:** `ping`, `pi`

```bash
slurm-cli ping
slurm-cli pi
```

### Takeover

Cause the backup slurmctld to take over as the primary controller.

**Aliases:** `takeover`, `tak`, `ta`

```bash
slurm-cli takeover
slurm-cli tak -v  # verbose output
```

**Note:** This command should only be run on a backup controller.

### Token

Generate a JWT authentication token.

**Aliases:** `token`, `tok`, `to`

```bash
# Generate token with default lifespan
slurm-cli token

# Generate token with 1 hour lifespan
slurm-cli token lifespan=1h

# Generate token with specific time format
slurm-cli token lifespan=1:30:00    # 1 hour 30 minutes
slurm-cli token lifespan=30m        # 30 minutes
slurm-cli token lifespan=2d         # 2 days

# Generate token for another user (requires admin)
slurm-cli token username=john

# Combine options
slurm-cli token lifespan=2h username=admin

# Generate token with unlimited lifespan
slurm-cli token lifespan=infinite
```

**Lifespan formats:**
| Format | Example | Description |
|--------|---------|-------------|
| Seconds | `3600` | Direct seconds |
| HH:MM:SS | `1:30:00` | Hours:minutes:seconds |
| MM:SS | `30:00` | Minutes:seconds |
| D-HH:MM:SS | `1-12:00:00` | Days-hours:minutes:seconds |
| Nh/Nm/Ns/Nd | `1h`, `30m`, `45s`, `2d` | Hours, minutes, seconds, days |
| infinite | `infinite`, `inf` | No expiration (if allowed) |

### Assoc Manager

Display slurmctld's internal cache for associations, users, and QOS.

**Aliases:** `assoc_mgr`, `assoc`

```bash
# Show all cached records
slurm-cli assoc_mgr

# Show only user records
slurm-cli assoc_mgr flags=users

# Show only association records
slurm-cli assoc_mgr flags=assoc

# Show only QOS records
slurm-cli assoc_mgr flags=qos

# Filter by specific users
slurm-cli assoc_mgr users=john,jane

# Filter by users in an account (user filter)
slurm-cli assoc_mgr users=account=research

# Filter by specific accounts
slurm-cli assoc_mgr accounts=physics,chemistry

# Filter by specific QOS
slurm-cli assoc_mgr qos=normal,high

# Combine filters
slurm-cli assoc_mgr accounts=physics qos=normal flags=assoc

# Dry run (show command without executing)
slurm-cli assoc_mgr flags=users --dry-run
```

**Options:**

| Option | Description |
|--------|-------------|
| `users=<list>` | Limit to specific users (supports user filters) |
| `accounts=<list>` | Limit to specific accounts |
| `qos=<list>` | Limit to specific QOS names |
| `flags=<type>` | Show only: `users`, `assoc`, or `qos` |

**User filters:**

| Filter | Example | Description |
|--------|---------|-------------|
| Direct list | `users=john,jane` | Specific user names |
| By account | `users=account=research` | Users in the specified account |

### Drain

Drain nodes (set state to drain).

**Aliases:** `drain`, `dr`

```bash
# Drain a single node
slurm-cli drain node001

# Drain multiple nodes
slurm-cli drain node001 node002 node003

# Drain with Slurm hostlist range
slurm-cli drain node[001-010]

# Multiple bracket groups expand to four hosts; quote to avoid shell globbing
slurm-cli drain 'rack[1-2]n[01-02]' reason=maintenance

# Drain with reason (three ways)
slurm-cli drain node001 --reason="Maintenance"
slurm-cli drain node001 -r "Hardware issue"
slurm-cli drain node001 reason="Scheduled maintenance"

# Drain using node filters
slurm-cli drain partition=gpu reason="GPU maintenance"
slurm-cli drain state=idle reason="Preventive maintenance"
slurm-cli drain user=john reason="User requested"
slurm-cli drain reservation=maint reason="Reserved maintenance"
slurm-cli drain drainreason="Not responding" reason="Re-draining unresponsive nodes"

# Combine filters with explicit nodes
slurm-cli drain partition=gpu node001 -r "Mixed drain"

# Exclude nodes using exclusion filters (prefix with not:)
slurm-cli drain partition=gpu not:reservation=maint reason="GPU nodes except reserved"
slurm-cli drain state=idle not:user=admin reason="Idle nodes except admin's jobs"
slurm-cli drain partition=batch not:state=drain reason="Batch nodes not already drained"
```

**Node filters:**

| Filter | Example | Description |
|--------|---------|-------------|
| `partition=` | `partition=gpu` | All nodes from partition |
| `state=` | `state=idle` | Nodes with specific state |
| `user=` | `user=john` | Nodes running user's jobs |
| `reservation=` | `reservation=maint` | Nodes in a reservation |
| `drain=` | `drain="Not responding"` | Nodes whose drain reason matches regex |
| `drainreason=` | `drainreason="Not responding"` | Alias for `drain=` |

**Exclusion filters (prefix with not:):**

| Filter | Example | Description |
|--------|---------|-------------|
| `not:partition=` | `not:partition=gpu` | Exclude nodes from partition |
| `not:state=` | `not:state=drain` | Exclude nodes with state |
| `not:user=` | `not:user=admin` | Exclude nodes running user's jobs |
| `not:reservation=` | `not:reservation=maint` | Exclude nodes in reservation |
| `not:drain=` | `not:drain="maint"` | Exclude nodes matching drain reason |
| `not:drainreason=` | `not:drainreason="maint"` | Alias for `not:drain=` |

### Undrain

Undrain/resume nodes (set state to resume).

**Aliases:** `undrain`, `undr`, `resume`

```bash
# Undrain a single node
slurm-cli undrain node001

# Undrain multiple nodes
slurm-cli undrain node001 node002 node003

# Undrain with Slurm hostlist range
slurm-cli undrain node[001-010]

# Undrain using node filters
slurm-cli undrain partition=gpu
slurm-cli undrain state=drain

# Exclude nodes using exclusion filters
slurm-cli undrain state=drain not:reservation=maint
slurm-cli undrain reservation=maint
```

### Reboot

Reboot nodes with optional flags.

**Aliases:** `reboot`, `reb`

**Options:**

| Option | Description |
|--------|-------------|
| `asap` | Reboot as soon as possible (when node becomes idle) |
| `nextstate=RESUME` | Set node to RESUME state after reboot |
| `nextstate=DOWN` | Set node to DOWN state after reboot |
| `reason=<reason>` | Reason for the reboot |

```bash
# Reboot a single node
slurm-cli reboot node001

# Reboot multiple nodes
slurm-cli reboot node001 node002 node003

# Reboot with Slurm hostlist range
slurm-cli reboot node[001-010]

# Reboot as soon as possible
slurm-cli reboot asap node001

# Reboot with nextstate
slurm-cli reboot nextstate=DOWN node001

# Reboot with reason
slurm-cli reboot reason="Kernel update" node001

# Reboot with all options
slurm-cli reboot asap nextstate=RESUME reason="Firmware update" node001

# Reboot using node filters
slurm-cli reboot partition=gpu reason="GPU firmware update"
slurm-cli reboot partition=gpu not:reservation=maint

# Reboot all nodes
slurm-cli reboot ALL
```

### Cancel Reboot

Cancel pending reboot on nodes.

**Aliases:** `cancel-reboot`, `cancel-reb`

```bash
# Cancel reboot on a single node
slurm-cli cancel-reboot node001

# Cancel reboot on multiple nodes
slurm-cli cancel-reboot node001 node002 node003

# Cancel reboot with Slurm hostlist range
slurm-cli cancel-reboot node[001-010]

# Cancel reboot using node filters
slurm-cli cancel-reboot partition=gpu
slurm-cli cancel-reboot partition=gpu not:reservation=maint
```

## Cluster Diagnostics Commands

These commands query or change internal Slurm controller settings.

### Scheduler Log Level

Set the scheduler log verbosity level.

**Aliases:** `schedloglevel`, `sll`

```bash
# Show current level
slurm-cli schedloglevel

# Set level (0 = off, 1 = backfill, etc.)
slurm-cli schedloglevel 1
slurm-cli schedloglevel yes   # enable
slurm-cli schedloglevel 0     # disable
slurm-cli schedloglevel --dry-run 1
```

### Set Debug Level

Set the debug logging level for slurmctld or individual slurmd daemons.

**Aliases:** `setdebug`, `sd`

Levels: `quiet`, `fatal`, `error`, `info`, `verbose`, `debug`, `debug2`, `debug3`, `debug4`, `debug5`

```bash
# Set global debug level
slurm-cli setdebug debug

# Set level only for specific nodes
slurm-cli setdebug verbose nodes=node001
slurm-cli setdebug debug2 nodes=partition=gpu
slurm-cli setdebug error nodes=state=drain

# Dry run
slurm-cli setdebug debug --dry-run
```

### Set Debug Flags

Enable or disable individual debug flag categories in slurmctld/slurmd.

**Aliases:** `setdebugflags`, `sdf`

Each flag is prefixed with `+` (enable) or `-` (disable). Multiple flags may be given in a single call.

```bash
# Enable a flag
slurm-cli setdebugflags +Backfill

# Disable a flag
slurm-cli setdebugflags -Gang

# Mix enable and disable
slurm-cli setdebugflags +Backfill +Agent -Gang

# Target specific nodes
slurm-cli setdebugflags +Backfill nodes=node001
slurm-cli setdebugflags +Backfill nodes=partition=gpu

# Dry run
slurm-cli setdebugflags --dry-run +Backfill
```

Available flags: `Accrue`, `Agent`, `AuditRPCs`, `Backfill`, `BackfillMap`, `BurstBuffer`,
`Cgroup`, `CPU_Bind`, `CpuFrequency`, `Data`, `DBD_Agent`, `Dependency`,
`Elasticsearch`, `Energy`, `Federation`, `FrontEnd`, `Gang`, `Gres`,
`GLOB_SILENCE`, `Hetjob`, `JobAccountGather`, `JobComp`, `JobContainer`,
`License`, `Network`, `NetworkRaw`, `NO_CONF_HASH`, `NodeFeatures`,
`Power`, `Priority`, `Profile`, `Protocol`, `Reservation`, `Route`,
`Script`, `SelectType`, `Steps`, `Switch`, `TLS`, `TraceJobs`,
`Triggers`, `WorkQueue`

### Burst Buffer Status

Show burst buffer status (short form via `scontrol show bbstat`).

**Aliases:** `bbstat`, `bbs`

```bash
slurm-cli bbstat
slurm-cli bbs
```

### Burst Buffer Information

Show full burst buffer configuration and pool information (`scontrol show burstbuffer`).

**Aliases:** `burstbuffer`

```bash
slurm-cli burstbuffer
```

### Running Daemons

Show which Slurm daemons are currently running on the controller (`scontrol show daemons`).

**Aliases:** `daemons`

```bash
slurm-cli daemons
```

### DataWarp / Burst Buffer Status

Show DataWarp burst buffer pool status (via `scontrol show dwstat`).

**Aliases:** `dwstat`

```bash
slurm-cli dwstat
```

### Network Topology

Show the cluster network topology (switches and node assignments) with `scontrol show topology`.

**Aliases:** `topology`

```bash
slurm-cli topology
```

### Local Job-Step Users and Groups

```bash
slurm-cli getent
slurm-cli getent local-slurmd-2
slurm-cli getent local-slurmd-2 --dry-run
```

`getent` prints native user/group information for steps running on the current
host. The optional node name selects a local daemon in a multiple-slurmd setup;
it does not contact a remote node. Steps launched with
`LaunchParameters=disable_send_gids` are unavailable to this command.
See the [upstream command documentation](https://slurm.schedmd.com/scontrol.html#OPT_getent).

Use `-v` to display the native command. Availability follows the saved capability
check; refresh it with `slurm-cli recheck-features` after an upgrade.
An [executable demo](../development/getent-demo.md) shows argument forwarding and
dry-run behavior with a mocked client.

### Local Jobs and Steps

```bash
slurm-cli listjobs
slurm-cli liststeps
slurm-cli listjobs local-slurmd-2
slurm-cli liststeps local-slurmd-2 --dry-run
```

These commands print native listings from job steps on the current host.
The optional node name selects a local daemon in a multiple-slurmd setup.
Use `-v` to display the native command or `--dry-run` to preview it. Each command
is enabled independently by the saved capability check; refresh the check with
`slurm-cli recheck-features` after an upgrade.
See [listjobs](https://slurm.schedmd.com/scontrol.html#OPT_listjobs),
[liststeps](https://slurm.schedmd.com/scontrol.html#OPT_liststeps), and the
[executable demo](../development/local-step-listing-demo.md).

### Task-to-Node Placement

```bash
slurm-cli tasknode                       # Use Slurm job/step environment
slurm-cli tasknode 12345                 # Local steps of this job
slurm-cli tasknode 12345.0               # One step
slurm-cli tasknode 12345.0 task=0         # One global task rank
slurm-cli tasknode task=0                # Task in the environment's step
slurm-cli tasknode 12345.0 --dry-run
```

`tasknode [JOB_STEP] [task=TASK_ID]` preserves native `StepId=` and
`TaskId=... Node=...` output. Run it on a node belonging to the step, as the
job owner, root, or SlurmUser. It queries the local `slurmstepd`, without a
controller query or remote-node selection. Batch and extern steps have no
task layout. `TASK_ID` is a nonnegative global task rank (`SLURM_PROCID`).

`JOB_STEP` accepts a job ID or SLUID, optionally followed by `.STEP_ID`;
Slurm validates the identifier. Array and heterogeneous component notation
(`123_4`, `123+1`) is not accepted upstream: use the task/component's own job ID
or SLUID. Without an explicit job, Slurm uses `SLURM_JOB_SLUID` (falling back to
`SLURM_JOB_ID`) and `SLURM_STEP_ID`. If no step is specified, it lists the job's
local steps with task layouts.

The command supports `-v` and `--dry-run`, and is enabled only when the saved
capability check supports it. Run `slurm-cli recheck-features` after upgrading
Slurm. `task` abbreviates `tasknode`; `ta` continues to mean `takeover`.
See the [upstream documentation](https://slurm.schedmd.com/scontrol.html#OPT_tasknode)
and [offline executable demo](../development/tasknode-demo.md).

### Drained TRES and Topology Configuration

```bash
slurm-cli drainedtres
slurm-cli drainedtres TresName=gres/gpu 'NodeName=n[1-2]' --exact
slurm-cli topoconf
slurm-cli topoconf --dry-run
slurm-cli show drainedtres TresName=gres/gpu --exact
slurm-cli show topoconf
```

These wrap `scontrol show drainedtres` and `scontrol show topoconf`.
Both standalone and `show` forms accept the same query options.
Use `slurm-cli show drainedtres --help` or `slurm-cli show topoconf --help`
for query-specific help. Both preserve native output and configuration
indentation, and accept `-v` and `--dry-run`.
`drainedtres` accepts optional `TresName=` and `NodeName=` selectors; `--exact`
requests separate device records when supported. `topoconf` takes no selectors.
Commands and the `--exact` flag follow the saved capability check, including
dry-run mode. Use `slurm-cli recheck-features` to refresh that check.
The existing `dr`, `dra`, and `drai` abbreviations continue to mean `drain`;
use `drained` or the full name for `drainedtres`.
See the [upstream documentation](https://slurm.schedmd.com/scontrol.html)
and [executable demo](../development/topology-queries-demo.md).

### Per-device TRES Draining

```bash
# Preview draining one GPU on a node
slurm-cli update tres gres/gpu NodeName=n1 Index=0 Action=Drain Reason=bad_gpu --dry-run

# Apply a drain, then return that device to service
slurm-cli update tres gres/gpu NodeName=n1 Index=0 Action=Drain Reason=bad_gpu
slurm-cli update tres gres/gpu NodeName=n1 Index=0 Action=Resume

# Select a stable UUID, or a typed GRES
slurm-cli update tres gres/gpu NodeName=n1 Uuid=GPU-UUID Action=Drain Reason=bad_gpu
slurm-cli update tres gres/gpu:a100 NodeName=n1 Index=0,2-3 Action=Drain Reason=maintenance

# CPU indexes and memory counts (MiB)
slurm-cli update tres cpu NodeName=n1 Index=0-3 Action=Drain Reason=maintenance
slurm-cli update tres mem NodeName=n1 Count=4096 Action=Drain Reason=bad_memory

# Set the exact drained set/count
slurm-cli update tres gres/gpu NodeName=n1 Index=1 Action=SetDrain Reason=maintenance
slurm-cli update tres mem NodeName=n1 Count=0 Action=SetDrain Reason=maintenance_complete

# Inspect the resulting drained resources
slurm-cli drainedtres NodeName=n1 --exact
```

The first positional value is the TRES name; `TresName=gres/gpu` is also accepted.
The command forwards one native `scontrol update TresName=...` call. Full selector
names are case-insensitive, and duplicate or unknown selectors are rejected.
`NodeName` is required and accepts native node names/hostlists.

| Selector | Supported use |
|---|---|
| `Index` | Nonnegative indexes/ranges, such as `0,2-3`, or `ALL`; GRES and CPUs |
| `Uuid` | Comma-separated device UUIDs or `ALL`; device-tracked GRES |
| `Count` | Nonnegative count or `ALL`; count-only GRES and memory (MiB) |

Specific `Index` and `Uuid` may be supplied together; Slurm verifies that they
identify the same device. `ALL` cannot be combined with another selector, and
`Count` cannot be mixed with `Index` or `Uuid`. Device existence, inventory bounds,
and whether a GRES is device-tracked or count-only are validated by Slurm.
Shared `mps`/`shard` GRES cannot be drained directly; select their backing GRES.
For CPUs, selecting a hardware thread drains its whole physical core.

`Drain` and `SetDrain` require a nonempty `Reason`. `Resume` rejects `Reason`.
`Drain` adds to the drained set/count, so repeating a count-based drain adds
another count. `SetDrain` makes the drained set/count exact and can resume
resources outside the selected set, within the specified TRES/type scope.

Running allocations retain their resources; drains exclude resources from future
allocations. The node can remain schedulable with the `DEGRADED` state flag;
configured `MaxDrainedTres` thresholds can cause the whole node to be drained.
This operation is distinct from the existing whole-node `drain`/`undrain` commands.

Local/global `--dry-run`, `SLURM_CLI_DRYRUN=y`, `--no-dry-run`, and `-v` follow
the usual rules. Legacy installations are blocked before execution or preview
unless the saved client check advertises both `update` and `show drainedtres`.
No write is probed during discovery. Native Slurm permissions and validation
still apply, and native failures produce a nonzero exit status. Recheck with
`slurm-cli recheck-features` and reload completion after upgrading clients.

See the [upstream TRES update specifications](https://slurm.schedmd.com/scontrol.html)
and [offline executable demo](../development/tres-draining-demo.md).

### Write Configuration

Write the current Slurm configuration to a file.

**Aliases:** `write-config`, `wconf`, `w-conf`

```bash
# Write to default location
slurm-cli write-config

# Write to specific file
slurm-cli write-config /tmp/slurm.conf

# Dry run
slurm-cli wconf --dry-run
```

### Batch Script

Retrieve and display the batch script for a submitted job.

**Aliases:** `batch-script`, `bscript`

```bash
slurm-cli batch-script 12345
slurm-cli bscript 12345
```

## Job Control Commands

Job control commands allow you to manage job execution state. All commands support job filters with optional exclusion (prefix with `not:`).

An exclusion-only selection starts with all jobs, even when the exclusion matches
no jobs. Node selections follow the same rule. Use `--dry-run` to inspect the
selection before applying changes.

`hold` (including user hold), `release`, `requeue`, `suspend` and `top`
send selected job IDs in one comma-separated native command. Only an OS argument-size
error causes splitting into smaller batches. Dry-run shows the combined command.
Other failures stop the operation; earlier batches may already have applied.
See the [executable hostlist/bulk demo](../development/hostlist-bulk-demo.md).

### Hold

Hold jobs to prevent them from starting. Custom hold reasons are unsupported by
Slurm and are rejected before selecting or modifying jobs.

**Aliases:** `hold`, `hol`

| Option | Description |
|--------|-------------|
| `--user`, `-u` | User hold (uhold) - only job owner or admin can release |

```bash
# Hold a single job
slurm-cli hold 12345

# Hold multiple jobs
slurm-cli hold 12345 12346 12347

# User hold (only owner or admin can release)
slurm-cli hold -u 12345
slurm-cli hold --user 12345

# Hold using job filters
slurm-cli hold user=john
slurm-cli hold partition=gpu
slurm-cli hold account=research
slurm-cli hold state=pending

# Hold with exclusion filter
slurm-cli hold partition=gpu not:user=admin
slurm-cli hold state=pending not:account=priority
```

### Release

Release held jobs to allow them to start.

**Aliases:** `release`, `rel`

```bash
# Release a single job
slurm-cli release 12345

# Release multiple jobs
slurm-cli release 12345 12346 12347

# Release using job filters
slurm-cli release user=john
slurm-cli release partition=gpu
slurm-cli release state=pending
```

### Top

Move jobs to the top of the queue (highest priority).

**Aliases:** `top`

```bash
# Move a single job to top
slurm-cli top 12345

# Move multiple jobs to top
slurm-cli top 12345 12346 12347

# Move jobs by filter to top
slurm-cli top user=john
slurm-cli top partition=gpu
```

### Requeue

Requeue jobs (restart from the beginning).

**Aliases:** `requeue`, `req`

```bash
# Requeue a single job
slurm-cli requeue 12345

# Requeue multiple jobs
slurm-cli requeue 12345 12346 12347

# Requeue using job filters
slurm-cli requeue user=john
slurm-cli requeue state=failed
slurm-cli requeue partition=gpu
```

### Suspend

Suspend running jobs.

**Aliases:** `suspend`, `sus`

```bash
# Suspend a single job
slurm-cli suspend 12345

# Suspend multiple jobs
slurm-cli suspend 12345 12346 12347

# Suspend using job filters
slurm-cli suspend user=john
slurm-cli suspend partition=gpu
```

### Job Filters

Job control commands support the following filters:

| Filter | Example | Description |
|--------|---------|-------------|
| `user=` | `user=john` | Jobs by specific user |
| `account=` | `account=research` | Jobs charged to account |
| `partition=` | `partition=gpu` | Jobs in partition |
| `state=` | `state=pending` | Jobs with state |
| `name=` | `name=myjob` | Jobs matching exact name |
| `jobname=` | `jobname=test.*` | Jobs matching name regex (case-insensitive) |
| `not:user=` | `not:user=admin` | Exclude jobs by user |
| `not:account=` | `not:account=system` | Exclude jobs by account |
| `not:partition=` | `not:partition=debug` | Exclude jobs in partition |
| `not:state=` | `not:state=running` | Exclude jobs with state |
| `not:jobname=` | `not:jobname=test.*` | Exclude jobs matching name regex |

## JSON Metadata

### Submission and completed-job records

```bash
# Wrapper options must precede SCRIPT; subsequent words are script arguments.
slurm-cli sbatch --dry-run --kv '{"project":"science"}' job.sh
slurm-cli submit --kv '{"project":"science"}' job.sh 'script argument'

# Edit the completed-job record directly in accounting.
slurm-cli update jobs 12345 'KV={"reviewed":true}' --accounting --dry-run
slurm-cli update jobs 12345 'KV={"reviewed":true}' --accounting --cluster example
slurm-cli update jobs 12345 'KV=' --accounting --yes
```

`sbatch` (alias `submit`) accepts a readable batch script and passes script
arguments unchanged. Put **all wrapper options before SCRIPT**, including
`--dry-run`; after SCRIPT they belong to the script. Scheduling settings use
native `#SBATCH` directives or Slurm environment variables. This is a script
submission wrapper, not a full native option passthrough or srun/salloc wrapper.
`--kv` accepts a JSON object; `--kv=` gives the job no document. Validation
reuses the metadata validator, and saved help must advertise `sbatch --kv`.
Normal submission remains available on older clients. Recheck capabilities
after upgrades. Native output, including the submitted job ID, is preserved.

`update jobs ID KV=... --accounting` explicitly uses
`sacctmgr -i modify job where JobID=ID set KV=...`; no live-job lookup is needed.
It requires a detected 26.11+ sacctmgr client and advertised modify-job support.
Only explicit numeric job IDs (optionally comma-separated) and one KV assignment
are accepted. `--cluster` scopes accounting selection; otherwise Slurm's local
cluster default applies. Confirmation is required unless local/global `--yes`
is set. Dry-runs validate and quote the command without modifying anything.

Slurm refuses records whose jobs have not ended and enforces owner/operator/
administrator permissions; an account coordinator alone cannot edit them.
Replacement and clearing are supported, not accounting JSON Patch. These edits
are stored regardless of `AccountingStoreFlags=job_kv`. Errors are reported
without retrying through another backend. See the [native accounting specification](https://slurm.schedmd.com/sacctmgr.html#SECTION_SPECIFICATIONS-FOR-JOB)
and [offline executable demo](../development/metadata-submission-demo.md).

### Current resource metadata

Jobs, nodes, partitions, and reservations support native JSON metadata:

```bash
# Replace the entire document; quote JSON as one shell argument.
slurm-cli update jobs 12345 'KV={"project":"science","attempt":2}' --dry-run
slurm-cli update nodes n01 'KV={"site":{"rack":"A B"}}'

# Apply a JSON Patch on the server, without fetching and rewriting locally.
slurm-cli update nodes n01 'KVPatch=[{"op":"add","path":"/maintenance","value":true}]'

# Clear metadata.
slurm-cli update partitions gpu 'KV='

# Attach metadata while creating a resource.
slurm-cli create reservations maintenance nodes=n01 starttime=now duration=1:00:00 'KV={"ticket":42}' --dry-run

# Inspect current metadata or retrieve a completed job's recorded document.
slurm-cli show nodes n01 --profile-str='{name} {kv}'
slurm-cli sacct --kv --jobs 12345
```

`KV` requires a JSON object (an empty assignment clears it). `KVPatch` requires
an RFC 6902 operation array; it is update-only and cannot accompany `KV`.
Validation rejects malformed JSON, non-finite numbers, invalid patch syntax,
duplicate setters, and payloads exceeding 1 MiB as compact JSON. OS argument
limits may be smaller. Slurm validates nesting, permissions, and patch results.

Writes require a saved 26.11+ `scontrol` client version and command support.
Recheck after upgrading with `slurm-cli recheck-features`. Older clients retain
ordinary operations. Patch/server failures return an error without fallback;
patch atomicity is per object, so multiple targets can partially succeed.

The optional `kv` profile field preserves JSON values, including keys named
`set` or `number`. Missing metadata on older releases is harmless; default
columns are unchanged. Native JSON output retains structured metadata.

Job output carries `kv` through normalization. Templates and tables show literal
JSON metadata, and CSV quotes embedded delimiters. User node filters also expand
complete compressed hostlists before merging jobs' nodes.
See the [review follow-up demo](../development/review-followups-demo.md).

`sacct --kv` requires explicit `--jobs` and advertised option support. Recording
controller job metadata requires `AccountingStoreFlags=job_kv`; reservation
history uses `resv_kv`. Slurm controls access. Partition runtime metadata can be
lost at restart/reconfigure unless `ReconfigFlags=KeepPartInfo` is configured.

Reservation create/update now execute native commands rather than echoing them.
Use local/global `--dry-run` to preview without changing the cluster.

See [native metadata semantics](https://slurm.schedmd.com/scontrol.html#OPT_KV),
[accounting retrieval](https://slurm.schedmd.com/sacct.html#OPT_kv), and the
[offline executable demo](../development/json-metadata-demo.md).

## Accounting Configuration Imports

```bash
# Generate a native file with Slurm, then edit and version it:
sacctmgr dump example file=accounting.cfg

# Preview, then apply declaratively:
slurm-cli load accounting.cfg --declarative --dry-run
slurm-cli load accounting.cfg --declarative
slurm-cli load accounting.cfg --declarative --yes  # Automation

# Normal native loading remains available on legacy clients:
slurm-cli load accounting.cfg --dry-run
```

`load FILE` accepts a readable native `sacctmgr` flat file. Slurm parses it;
the CLI adds no new file format. `--dry-run` prints the quoted command without
importing or confirming. It does not validate file contents or calculate a
database diff. Execution asks for confirmation; local/global `--yes` skips it.
`-v` shows the command. Native output and exit status are preserved.

`--declarative` reconciles listed entities in place, retaining their IDs/history.
It can reset omitted association/QoS limits and related settings to defaults;
some descriptive and user attributes retain their usual omission behavior.
Unlisted entities remain unchanged, and none are deleted. A failure can leave
earlier changes committed. The CLI does not expose `clean`.

Declarative mode requires a detected 26.11+ client; refresh the saved check with
`slurm-cli recheck-features`. Normal imports retain native legacy semantics.
Slurm enforces administrator permissions and server compatibility. Use
`slurm-cli --force-update show associations` to refresh cached data afterward.

See the [native dump/load specification](https://slurm.schedmd.com/sacctmgr.html#SECTION_FLAT-FILE-DUMP-AND-LOAD)
and [offline executable demo](../development/accounting-load-demo.md).

## Waiting for Steps (swait)

```bash
slurm-cli swait                         # Use the enclosing Slurm job environment
slurm-cli swait 12345                   # Wait for all running and pending steps
slurm-cli swait 12345.0                 # Wait for one regular step
slurm-cli swait 12345_3.0               # One step of one array task
slurm-cli swait --follow 12345          # Stream completions until steps drain
slurm-cli swait --follow --timeout 60 12345
slurm-cli swait 12345.0 --dry-run
```

`swait [JOB_STEP]` runs native `swait`, preserving streaming stdout/stderr and
the wait's exit status. JOB_STEP accepts a numeric job ID, a single array task,
or a SLUID, optionally with `.STEP_ID`. Without a target, Slurm uses
`SLURM_JOB_SLUID`, falling back to `SLURM_JOB_ID`. The job must already be running
and have its step manager enabled (for example, `sbatch --stepmgr`).

`--follow` reports step completions until the job's regular steps drain. It cannot
be combined with a step target. Task ranges/lists, heterogeneous offsets, and
special steps such as `batch` and `extern` are rejected. `--timeout SECONDS`
accepts a nonnegative integer; zero or omission waits indefinitely. `-Q/--quiet`
suppresses native informational/completion output, while repeated `-v/--verbose`
increases native verbosity. Quiet and verbose cannot be combined.

Client and option availability use the saved help inventory; refresh it with
`slurm-cli recheck-features`. Step selection requires advertised `--follow`
support, as both arrived in 26.11. Older clients retain whole-job waits when
their installed `swait` supports them. Step selection and following also require
a 26.11+ **running job step manager**; an upgraded client alone is insufficient.
An unsupported step manager returns its native error without a whole-job fallback.

On 26.11, exit codes are 0 for a completed wait, 1 for an error, 2 for timeout,
and 3 when a selected step's result is unavailable (already ended or absent).
A completed wait does not imply that the step succeeded: inspect its completion
record. Older clients retain their native exit codes. Following can miss
completion notifications near the final drain; use a specific step target when
its result matters. An already-ended step needs `sacct` for historical results.

Global/local dry-run settings apply without starting a wait. See the
[upstream swait documentation](https://slurm.schedmd.com/swait.html) and
[offline executable demo](../development/swait-demo.md).

## Job Accounting Reports (sacct)

```bash
# Use the native default accounting report, including on older releases
slurm-cli sacct

# List fields advertised by this client's saved capability check
slurm-cli sacct --list-fields

# Select newer fields when the installed client supports them
slurm-cli sacct --jobs 12345 --format JobID,SLUID,SlurmRC,Restarts

# Select a time window and user; emit native pipe-delimited output
slurm-cli sacct -S 2026-12-01 -E 2026-12-29 -u alice \
    -o JobID,State,ExitCode,Elapsed -P

# Native field widths, and a preview without querying accounting data
slurm-cli sacct -j 12345 -o 'JobID%20,OriginalSLUID%-30' --dry-run
```

This read-only command preserves native `sacct` output, including empty reports.
It accepts `--format/-o`, `--jobs/-j`, `--starttime/-S`, `--endtime/-E`,
`--user/-u`, `--parsable2/-P`, `--noheader/-n`, `-v`, and `--dry-run`.
`-P` emits pipes without a trailing separator; it is not CSV conversion.
Without `--format`, native defaults apply, including `SACCT_FORMAT`, the default
time window, and the invoking user's visibility. Field selection uses complete
field names, case-insensitively, with optional `%WIDTH` or `%-WIDTH` modifiers.

The newer fields with report metadata are `AvePids`, `Billing`, `BillingRaw`,
`Exclusive`, `MaxPids`, `MaxPidsNode`, `MaxPidsTask`, `OriginalSLUID`,
`OverSubscribe`, `QOSREQ`, `ReqReservation`, `Restarts`, `SLUID`, `SegmentSize`,
and `SlurmRC`. Other native fields are selectable too. Availability follows the
saved `sacct --helpformat` inventory, not a hard-coded version threshold.
Completion offers only inventoried fields and omits already selected names.

Run `slurm-cli recheck-features` after upgrading clients or changing clusters.
Regenerate/reload shell completion after rechecking to update field suggestions.
The check now includes `sacct` help, version, and output fields; older saved
checks are refreshed automatically. Unsupported options or selected fields are
rejected before execution, including in dry-run mode. Requested fields are never
silently dropped. If field discovery fails, the native default report remains
usable, but explicit field selection and `--list-fields` require a successful
recheck. Supported fields may still lack data depending on cluster configuration,
permissions, accounting history, and job/step type.

See the [upstream sacct documentation](https://slurm.schedmd.com/sacct.html)
and [offline executable demo](../development/sacct-demo.md).

## Accounting Diagnostics and Controller Licenses

| Resource | Native operation |
|---|---|
| `problems` / `prob` | `sacctmgr list problem` |
| `licenses` / `license` / `lic` | `scontrol show licenses` |
| `resources` / `reso` | `sacctmgr list resource` for software resources configured in accounting |
| `events` / `event` / `ev` | `sacctmgr list event`, with existing event formatting and caching |
| `tres` / `tr` | `sacctmgr list tres` |
| `runawayjobs` / `runaway` / `runa` | `sacctmgr show runawayjobs`, declining the repair prompt |
| `bad` / `bads` / `b` | The same runaway-job listing |
| `transactions` / `trans` / `tra` | `sacctmgr list transaction` |

Use either `slurm-cli get RESOURCE` or `slurm-cli show RESOURCE`. Reports preserve
native text, except events which retain their existing output formats. Native
permission errors return a nonzero exit status. Additional native selectors are
passed through, for example `slurm-cli get transactions Cluster=example`.

Use `slurm-cli -i --dry-run get events` to print the native event query to stderr
without reading cached events or running the listing. The preview uses `--json`
when the saved capability check supports it, and the pipe-delimited format
otherwise. If there is no saved capability report, the initial feature checks
still run. For node filters, provide explicit names such as `Nodes=n1,n2`.

`dumps` and `archive` return usage errors and are excluded from listing
completion. Export accounting configuration explicitly with
`sacctmgr dump CLUSTER file=PATH`. Find accounting archive files under the
`ArchiveDir` configured for SlurmDBD on the database host.
See the [native sacctmgr documentation](https://slurm.schedmd.com/sacctmgr.html).

See the [executable diagnostic-resource demo](../development/diagnostic-resources-demo.md).

## Accounting Database Statistics (stats)

```bash
slurm-cli get stats
slurm-cli show stats
slurm-cli --dry-run get stats
```

Runs `sacctmgr list stats` and preserves its native text output. Slurm enforces
accounting administration privileges: permission denials are printed and return
a nonzero exit status. This command reports accounting database statistics;
partition statistics are available through `pstats`.

See the [executable stats demo](../development/accounting-stats-demo.md) for
successful output and permission-error handling.

## Partition Statistics (pstats)

`pstats` is a richer `sinfo`: for every partition it combines node, job and
resource information. Data is always fetched live (the cache is bypassed).

```bash
slurm-cli pstats                  # all partitions
slurm-cli pstats gpu cpu          # selected partitions only
slurm-cli pstats -u -a            # + per-user and per-account job tables
slurm-cli pstats -s               # + raw node and job states (IDLE+DRAIN, COMPLETING, ...)
slurm-cli pstats --json           # full nested data
slurm-cli pstats --csv            # summary table as CSV
```

The summary table shows, per partition:

- **Nodes** by group: `idle`, `mixed`, `alloc`, `drain` (DRAIN/FAIL/NOT_RESPONDING),
  `down` (DOWN/FUTURE/powered down) and `other`.
- **CPU, GPU and memory (GiB)** as used/total plus free. Idle capacity of drained or
  down nodes is not counted as free.
- **Jobs** running, pending and in other states.

A node or job that belongs to several partitions is counted in each of them (as `sinfo` does).

### Per-user view

`--by-user` (`-U`) shows one row per user: running/pending/other jobs, CPUs/GPUs of
running jobs and a `running/pending/other` cell for each partition. A job submitted to
several partitions counts once in the user's totals.

If the format uses a `partition` field, rows are grouped by partition: one row for every
partition+user pair that has jobs.

```bash
slurm-cli pstats -U
slurm-cli pstats -U -o '{partition::} {name::} {jobs_running::+} {jobs::+} {nodes_running::+} {gpus_pending::+}'
```

### Choosing fields

`-o`/`--format`/`--profile-str` work as for other resources (see
[Output Profiles](profiles.md#partition-statistics-pstats)): `-o 'name,nodes_idle,cpu_free'`
selects columns (a trailing `-`/`+` sorts), `-o '{name::} {gpu}'` is a template and
`-o help` lists all fields. Options `-u`, `-a`, `-s` print their extra tables regardless of the format.

## Special Commands

### Autocomplete

Generate bash completion script:

```bash
slurm-cli autocomplete
```

### Help

Show help for any command:

```bash
slurm-cli --help
slurm-cli show --help
slurm-cli show partitions --help
slurm-cli help sbatch
slurm-cli help swait
slurm-cli help topoconf
slurm-cli help load
```

`help COMMAND` reads Click's registered commands, including aliases and unique
prefixes, and shows their actual help without contacting Slurm. Misspellings
suggest nearby registered names. See the [executable help/docs demo](../development/help-docs-demo.md).
