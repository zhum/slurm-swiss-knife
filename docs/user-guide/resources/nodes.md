# Nodes

Manage Slurm compute nodes.

## Show Nodes

```bash
# Show all nodes
slurm-cli show nodes

# Show specific node
slurm-cli show nodes node001

# JSON output
slurm-cli show nodes --json

# CSV output
slurm-cli show nodes --csv
```

## Update Nodes

```bash
# Set node state
slurm-cli modify nodes node001 set state=DRAIN reason="Maintenance"

# Resume node
slurm-cli modify nodes node001 set state=RESUME
```

## Available Fields

| Field | Description |
|-------|-------------|
| `name` | Node hostname |
| `state` | Node state |
| `cpus` | Number of CPUs |
| `sockets` | Number of sockets |
| `cores` | Cores per socket |
| `threads` | Threads per core |
| `memory` | Real memory (MB) |
| `tmp_disk` | Temporary disk space |
| `weight` | Scheduling weight |
| `features` | Node features |
| `gres` | Generic resources (GPUs, etc.) |
| `partitions` | Assigned partitions |
| `reason` | State reason (if not idle) |
| `boot_time` | Last boot time |
| `cert_flags` | Certificate manager status flags |
| `drained_tres` | Drained trackable resources |
| `gres_chunks` | Generic resource chunks |
| `hres` | Hierarchical resources |
| `kv` | Node key/value metadata |
| `max_drained_tres` | Maximum drained trackable resources |
| `parameters` | Node parameters |
| `suspend_time` | Idle time before power save, in seconds |
| `tls_cert_last_renewal` | TLS certificate creation time, in Unix seconds |
| `topology` | Node topology |

The optional fields above are discoverable with `slurm-cli --list-fields nodes`
and available in profile field completion, templates, tables, and CSV:

```bash
slurm-cli show nodes --profile-str='nodes.columns=name,topology,suspend_time,drained_tres'
slurm-cli show nodes --profile-str='nodes.template={name} topology={topology} idle_seconds={suspend_time}'
slurm-cli show nodes --csv --profile-str='nodes.columns=name,cert_flags,tls_cert_last_renewal,kv'
```

String lists use commas; structured resources and key/value data use compact
JSON. Numeric flag objects render their number (including zero), `INFINITE`, or
an empty value when unset. TLS times remain Unix seconds. Empty or absent fields
render as `-` in templates and empty cells in tables/CSV, so profiles also work
with older Slurm records. Node CSV quotes cells containing quotes, delimiters,
or line breaks; consume it with a CSV reader rather than splitting lines.

These are display fields, not newly enabled node write options. Native JSON
retains the original structures, and display does not modify cached records.
See the [upstream node schema](https://slurm.schedmd.com/rest_api.html#v0.0.46_node)
and the [offline executable demo](../../development/node-fields-demo.md).

## Node States

| State | Description |
|-------|-------------|
| `IDLE` | Available for jobs |
| `ALLOCATED` | Running jobs |
| `MIXED` | Partially allocated |
| `DRAIN` | Not accepting new jobs |
| `DOWN` | Not available |
| `RESERVED` | Reserved |

## Examples

### Show Node Resources

```bash
slurm-cli show nodes --profile-str='nodes.columns=name,state,cpus,memory,gres'
```

### Filter by State

```bash
slurm-cli show nodes state=IDLE
```

### Show Nodes with GPUs

```bash
slurm-cli show nodes --json | jq '.nodes[] | select(.gres != "")'
```

### Drain a Node

```bash
slurm-cli modify nodes node001 set state=DRAIN reason="Hardware issue"
```

## Related Commands

- [Per-device TRES draining](../commands.md#per-device-tres-draining) — drain/resume
  selected resources while allowing the rest of the node to remain schedulable.
  `DEGRADED` is a display/filter state, not a state to set with `update nodes`.

- [Partitions](partitions.md) - View partitions containing nodes
- [Reservations](reservations.md) - Reserve specific nodes

