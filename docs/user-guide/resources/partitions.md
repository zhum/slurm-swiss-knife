# Partitions

Manage Slurm partitions (also known as queues).

## Show Partitions

```bash
# Show all partitions
slurm-cli show partitions

# Show specific partition
slurm-cli show partitions gpu

# JSON output
slurm-cli show partitions --json

# CSV output
slurm-cli show partitions --csv
```

## Update Partitions

```bash
# Update partition state
slurm-cli modify partitions gpu state=UP

# Update time limit
slurm-cli modify partitions batch defaulttime=4:00:00

# Set nodes for a partition
slurm-cli update partitions gpu nodes=node001,node002

# Add nodes to a partition
slurm-cli update partitions gpu nodes+=node003,node004

# Remove nodes from a partition
slurm-cli update partitions gpu nodes-=node001

# Add nodes using filter
slurm-cli update partitions gpu nodes+=state=idle
```

## Available Fields

`defsegmentsize=0..65534` (also accepted as `DefSegmentSize`) is available on
partition create/update:

```bash
slurm-cli update partitions gpu defsegmentsize=8 --dry-run
slurm-cli create partitions segmented 'nodes=n[1-8]' state=UP defsegmentsize=8 --dry-run
slurm-cli update partitions gpu defsegmentsize=0 --dry-run
```

Zero opts the partition out of the cluster-wide segment default. The setting
applies to jobs without their own segment request and can affect pending jobs;
running jobs are unchanged. A pending job can opt out with `SegmentSize=0`.
Only segment-capable topology plugins honor the setting. Native Slurm checks
node-count divisibility and other scheduling constraints.

Writes and write-option completion require a saved Slurm 26.11+ client version;
old/unknown clients and out-of-range values are rejected before writing or a CLI
preview. Use `slurm-cli recheck-features` after upgrading. See the
[native definition](https://slurm.schedmd.com/slurm.conf.html#OPT_DefSegmentSize)
and [executable setter demo](../../development/decay-segment-demo.md).

| Field | Description |
|-------|-------------|
| `partitionname` | Partition name |
| `state` | Partition state (UP, DOWN, DRAIN, INACTIVE) |
| `nodes` | Node list |
| `totalnodes` | Total nodes in partition |
| `totalcpus` | Total CPUs in partition |
| `maxtime` | Maximum time limit |
| `defaulttime` | Default time limit |
| `DefSegmentSize` | Default segment size when present in native partition data |
| `default` | Is default partition |
| `Exclusive` | Exclusivity mode: NO, NODE, USER, or TOPO (newer Slurm) |
| `allowgroups` | Allowed groups |
| `allowaccounts` | Allowed accounts |
| `allowqos` | Allowed QoS |
| `denyaccounts` | Denied accounts |
| `denyqos` | Denied QoS |
| `maxnodes` | Max nodes per job |
| `minnodes` | Min nodes per job |
| `prioritytier` | Priority tier |

## Update Options

All options are lowercase and support autocompletion.

`exclusive=no|none|node|user|topo` selects partition exclusivity on Slurm
versions that support it. `no` and `none` disable partition exclusivity;
`node` allocates whole nodes, `user` restricts sharing to one user's jobs,
and `topo` restricts a topology segment to one job. Slurm also implies
`OverSubscribe=NO` for `node` and `topo`. See the
[upstream partition specifications](https://slurm.schedmd.com/scontrol.html#SECTION_PARTITIONS---SPECIFICATIONS-FOR-CREATE,-UPDATE,-AND-DELETE-COMMANDS).

```bash
slurm-cli update partitions gpu exclusive=user --dry-run
slurm-cli show partitions --profile-str='partitions.columns=PartitionName,Exclusive'
```

Default output hides `Exclusive=NO`; CSV and templates can select the field
explicitly. On older Slurm versions an absent field renders as `-` in templates
and empty in CSV. Existing `ExclusiveUser` and `ExclusiveTopo` display handling
and the `exclusiveuser=yes|no` option remain available. Use the legacy option on
older clusters; no automatic conversion between the settings is performed.

Partition create/update execute `scontrol` with each option passed separately.
Use command-level or global `--dry-run` to preview without applying changes;
`SLURM_CLI_DRYRUN=y` also enables previews, and `--no-dry-run` overrides it.
Creation accepts initial `nodes=...`; `nodes+=...` and `nodes-=...` are update
operations, so creation requests containing them are rejected without writing.
Native execution follows the saved capability check and Slurm permissions.
See the [executable write-path demo](../../development/partition-writes-demo.md),
which uses mocked Slurm commands.

An [executable example](../../development/partition-exclusive-demo.md) demonstrates
the modes and legacy output without a cluster.

### Basic Options

| Option | Type | Description |
|--------|------|-------------|
| `state` | up/down/drain/inactive | Partition state |
| `default` | yes/no | Is default partition |
| `defaulttime` | time | Default time limit for jobs |
| `maxtime` | time | Maximum time limit |
| `nodes` | nodelist | Nodes in partition |
| `allocnodes` | nodelist | Nodes that can allocate |
| `alternate` | partition | Alternate partition when drained |

### Resource Limits

| Option | Type | Description |
|--------|------|-------------|
| `maxnodes` | count | Max nodes per job |
| `minnodes` | count | Min nodes per job |
| `maxcpuspernode` | count | Max CPUs per node |
| `maxcpuspersocket` | count | Max CPUs per socket |
| `defmempercpu` | MB | Default memory per CPU |
| `defmempernode` | MB | Default memory per node |
| `maxmempercpu` | MB | Max memory per CPU |
| `maxmempernode` | MB | Max memory per node |
| `overtimelimit` | count | Minutes over time limit allowed |

### Access Control

| Option | Type | Description |
|--------|------|-------------|
| `allowaccounts` | account list | Allowed accounts |
| `denyaccounts` | account list | Denied accounts |
| `allowgroups` | group list | Allowed groups |
| `allowqos` | QoS list | Allowed QoS |
| `denyqos` | QoS list | Denied QoS |
| `qos` | QoS name | Partition QoS |

### Priority and Preemption

| Option | Type | Description |
|--------|------|-------------|
| `prioritytier` | count | Priority tier |
| `priorityjobfactor` | count | Job priority factor |
| `preemptmode` | off/cancel/requeue/suspend | Preemption mode |
| `gracetime` | time | Preemption grace time |

### Flags

| Option | Type | Description |
|--------|------|-------------|
| `disablerootjobs` | yes/no | Disable root jobs |
| `exclusiveuser` | yes/no | Exclusive user allocation |
| `hidden` | yes/no | Hide partition from view |
| `lln` | yes/no | Least loaded node scheduling |
| `oversubscribe` | yes/no | Allow CPU sharing |
| `powerdownonidle` | yes/no | Power down idle nodes |
| `reqresv` | yes/no | Require reservation |
| `rootonly` | yes/no | Root only access |
| `shared` | yes/no | Allow sharing (deprecated) |

### Other Options

| Option | Type | Description |
|--------|------|-------------|
| `cpubind` | none/socket/ldom/core/thread/off | Default task binding |
| `jobdefaults` | specs | Job default values |
| `tresbillingweights` | TRES weights | Billing weights |

## Examples

### Show Partition Statistics

```bash
slurm-cli show partitions --profile-str='partitions.columns=name,state,nodes,cpus,memory'
```

### Filter by State

```bash
slurm-cli show partitions state=UP
```

### Detailed View

```bash
slurm-cli show partitions --profile-str='*'
```

## Node Filter Syntax

When specifying nodes for partitions, you can use filter syntax:

```bash
# Update partition to include nodes from another partition
slurm-cli update partitions backup nodes=partition=gpu

# Set partition nodes to currently idle nodes
slurm-cli update partitions test nodes=state=idle
```

Available filters:

| Filter | Example | Description |
|--------|---------|-------------|
| `partition=` | `nodes=partition=gpu` | All nodes from partition |
| `state=` | `nodes=state=idle` | Nodes with specific state |
| `user=` | `nodes=user=john` | Nodes running user's jobs |
| `reservation=` | `nodes=reservation=maint` | Nodes in a reservation |

## Related Commands

- [Nodes](nodes.md) - View nodes in partitions
- [Partition statistics](../commands.md#partition-statistics-pstats) - Node/job/user counts and resource usage per partition
- [Reservations](reservations.md) - Create reservations on partitions

