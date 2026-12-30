---
name: slurm-cli
description: Construct correct slurm-cli invocations to query and manage a Slurm cluster (jobs, nodes, partitions, users, qos, accounts, reservations, etc). Use when asked to run slurm-cli, query/filter jobs or nodes, drain/hold/requeue, or format output as json/csv/profile.
---

# slurm-cli usage

`slurm-cli` wraps `scontrol`/`sacctmgr`/`squeue`/`sinfo` behind one CLI:

```
slurm-cli [global opts] <verb> <resource> [filters/args] [subcommand opts]
```

## Verbs (with aliases)

- `show` (ls, list, get) — read
- `update` (set, modify, edit) — modify
- `create` (add, new) — create
- `delete` (remove, rm) — delete
- `write_config` (wconf)

Plus direct action commands (no resource arg needed): `drain`/`undrain`, `reboot`/`cancel-reboot`, `hold`/`release`, `requeue`, `suspend`, `top`, `reconfigure`, `ping`, `takeover`, `daemons`, `pstats` (partition stats: node/job state counts, users, CPU/GPU usage; `-U` per-user, `-o help` for fields), `token`, `batch-script`, `resources`, `autocomplete`, `help`, `version`.

Prefix-matching works: `sho par` → `show partitions`. When unsure of exact syntax for a resource, run `slurm-cli <verb> <resource> --help` rather than guessing.

`getent [NODE_NAME]` prints local job-step users and groups. The optional name
selects a local daemon in a multiple-slurmd setup; it does not query a remote host.
Supports `--dry-run` and `-v`; requires `getent` in the saved Slurm capabilities.

`listjobs [NODE_NAME]` and `liststeps [NODE_NAME]` print local job and step listings.
The optional name selects a local daemon. Both support `--dry-run` and `-v`, and
each requires its own entry in the saved Slurm capabilities.

`tasknode [JOB_STEP] [task=TASK_ID]` prints native task-to-node placement from
the local step daemon. JOB_STEP is a job ID or SLUID, optionally with .STEP_ID;
without it Slurm uses the job/step environment. Run on a node of the step as
its owner, root, or SlurmUser. Supports `-v`/`--dry-run` and saved capability
gating. `task` abbreviates tasknode; `ta` remains takeover.

`sbatch --kv JSON SCRIPT [ARGS...]` (alias `submit`) attaches metadata when
submitting a batch script. Put wrapper options, including --dry-run, before
SCRIPT; later words are script arguments. Scheduling uses #SBATCH directives
or native Slurm environment variables. No full option passthrough or srun/salloc
wrapper is provided. --kv= gives no document; saved sbatch help gates --kv.
Plain submission remains available on older clients; native job-ID output is
preserved. Recheck-features refreshes sbatch support; discovery never submits.

`update jobs ID 'KV={"reviewed":true}' --accounting [--cluster NAME]` edits the
completed job record via sacctmgr modify job without querying scontrol. Requires
explicit numeric IDs (comma-separated allowed), one KV assignment, saved 26.11+
sacctmgr version and modify-job support. KV= clears; KVPatch is unsupported.
Confirmation or local/global --yes applies; --dry-run is non-executing. Slurm
enforces ended-job status and owner/operator/admin permissions; coordinator
status alone is insufficient. AccountingStoreFlags=job_kv is not required for
these historical edits. No automatic fallback to or from live job updates.

JSON metadata: `update jobs|nodes|partitions|reservations NAME 'KV={"key":"value"}'`
replaces the document; `KV=` clears it. `KVPatch=[...]` applies native RFC 6902
operations and is update-only, mutually exclusive with KV. Native create paths
for nodes/partitions/reservations accept KV. Quote JSON as one shell argument.
The shared guard validates syntax/compact size and requires a detected 26.11+
scontrol client. Slurm enforces nesting, permissions, result size, and plugin
support. Patches are atomic per object, not across multiple targets; failures
propagate without client read/modify/write fallback. Optional `{kv}` profiles
and native JSON output retain metadata. `sacct --kv --jobs ID` retrieves recorded
metadata when advertised; job recording requires AccountingStoreFlags=job_kv.
Partition runtime metadata may be lost on restart/reconfigure without KeepPartInfo.
Reservation create/update now apply changes; use --dry-run for previews.

`load FILE [--declarative]` imports a native sacctmgr accounting file.
Preview with `--dry-run` (command only, no content validation/database diff),
then apply with confirmation or local/global `--yes`. `-v` shows the command.
Normal loading works on legacy clients; declarative mode requires a saved
26.11+ sacctmgr client version and advertised load support. Recheck after upgrades.
The declarative importer updates listed entities in place and can reset omitted
limits/settings; unlisted entities stay unchanged, nothing is deleted, and
failures can leave earlier changes committed. Native Slurm owns parsing,
reconciliation, permissions, and error reporting. No clean option is exposed.
Use --force-update for fresh accounting displays after loading.

`swait [JOB_STEP]` waits for steps through the running job's step manager.
Accepts job IDs, single array tasks, and SLUIDs, optionally with `.STEP_ID`;
omission uses the native Slurm job environment. `--follow` streams completions
until steps drain and cannot be combined with a step target. Supports
`--timeout SECONDS` (0 means unlimited), `-Q/--quiet`, repeated native `-v`, and
global/local `--dry-run`. Output and exit codes are native: in 26.11, 2 means
timeout and 3 means a selected step result is unavailable; 0 means wait complete,
not step success. Saved help gates client options and step selection; the latter
requires --follow support (both arrived in 26.11). Older clients retain whole-job
waits. Step/follow also require a running 26.11+ job stepmgr; no fallback masks
server errors. Follow can miss completions near drain; select a specific step
for its result and use sacct if that step already ended.

`drainedtres [TresName=VALUE] [NodeName=VALUE] [--exact]` queries drained TRES.
`topoconf` prints running topology configuration. Both support `-v` and
`--dry-run`, preserve native output, and require saved capability support.
They are also available as `show drainedtres` and `show topoconf`, with identical options.
`dr`, `dra`, and `drai` still resolve to `drain`; use `drained` for `drainedtres`.

## Resources (with aliases)

`sacct` is a standalone read-only accounting report. Use `sacct --list-fields`
for the saved native field inventory, and `sacct -j JOB_IDS -o JobID,SLUID,SlurmRC`
to select fields. Filters: `-S/--starttime`, `-E/--endtime`, `-u/--user`.
`-P/--parsable2` emits native pipes, `-n/--noheader` omits headers, and `-v` and
`--dry-run` work as usual. Native output is preserved. No --format means native
defaults (including SACCT_FORMAT); explicit fields/options require saved support.
Full field names are case-insensitive and accept %WIDTH. Completion only offers
saved supported fields. Run recheck-features after upgrades or cluster changes.
New metadata: AvePids, Billing, BillingRaw, Exclusive, MaxPids, MaxPidsNode,
MaxPidsTask, OriginalSLUID, OverSubscribe, QOSREQ, ReqReservation, Restarts, SLUID,
SegmentSize, SlurmRC. Field discovery failure leaves the default report usable.

`partitions`(part), `nodes`(node), `jobs`(job/j), `users`(user), `qos`(q), `accounts`(acc), `associations`(assoc), `reservations`(reservation), `coordinators`(coord), `events`(ev). Info-only: `problems`, `stats`, `config`, `license`, `dump`, `topology`.

## Per-device TRES updates

Per-device resources: `update tres gres/gpu NodeName=n1 Index=0 Action=Drain
Reason=bad_gpu` executes one native TRES update. Actions are Drain, Resume, and
SetDrain. Drain/SetDrain need Reason; Resume rejects it. GRES accepts Index or
Uuid; CPU requires Index; memory (mem/memory) requires Count in MiB. Count-only
GRES also accepts Count. Specific Index+Uuid can be combined; ALL and Count
cannot be combined with another selector. SetDrain replaces the drained set and
may resume resources outside it; count-based Drain accumulates. Nodes may remain
DEGRADED and schedulable, subject to MaxDrainedTres. Shared mps/shard requires the
backing GRES. Use --dry-run to preview and drainedtres --exact to inspect. Saved
support requires update plus show drainedtres; native permissions still apply.

## Partition writes

New native setters require a saved Slurm 26.11+ client version. Accounts/users/
associations/QoS accept `TresDecayHalfLife=cpu=90,gres/gpu=0` on create/update and
WHERE/SET updates. Bare numbers are seconds; time strings are forwarded unchanged.
Zero means no decay; TRES=-1 removes an override. Arithmetic, INFINITE and
UNLIMITED are rejected. Applies only to GrpTRESMins decay, not fairshare or GrpWall.
Partitions accept `defsegmentsize=0..65534` (or DefSegmentSize); zero disables the
cluster-wide segment default for that partition. Segment-capable topology is
required; pending jobs may inherit the new default. Dry runs validate values
without writing. Run recheck-features and reload completion after upgrading.

Partition create/update execute native scontrol commands. Use --dry-run to preview;
global --dry-run and SLURM_CLI_DRYRUN=y apply, with --no-dry-run as an override.
Create partitions with nodes=; nodes+=/nodes-= are update operations and are
rejected on create without writing. The Python Partition.create/update API also
accepts dry_run=True.

## Node profile fields

Node profile fields also include `cert_flags`, `drained_tres`, `gres_chunks`,
`hres`, `kv`, `max_drained_tres`, `parameters`, `suspend_time`,
`tls_cert_last_renewal`, and `topology`. Use `--list-fields nodes` for discovery.
Numeric flag objects display numbers (zero included), INFINITE, or an empty value;
suspend_time is idle seconds, and TLS time is Unix seconds. Structured resources
and KV use compact JSON. Absent fields on old releases remain harmless; raw JSON
is unchanged. These names are informational fields, not added write options.

## Accounting profile fields

Optional accounting profile fields: associations `tres_decay_half_life`
(`tres.decay.half_life`); QoS `max_jobs_count` (`limits.max.jobs.count`),
`max_tres_minutes_total` (`limits.max.tres.minutes.total`), and
`tres_decay_half_life` (`limits.tres.decay.half_life`); users `default_qos`
(numeric `default.qos` ID). Use the flat names in columns/templates. TRES lists
display `type/name=count`, retain zero and native units, and fall back to numeric
TRES IDs. Job counts show numbers, INFINITE, or - when unset. Missing fields are
harmless on older releases; raw JSON is unchanged. These are display fields.

## Filter syntax

`field=value` filters — **no native `!=`**, exclusion is `not:field=value`.

**Job filters** (show/update/delete jobs, hold/release/requeue/suspend/top): `user=`, `account=`, `partition=`, `state=`, `name=` (exact), `jobname=` (regex), `nodes=`, `reservation=`. A bare number is treated as a job ID. Multiple positive filters union; `not:` exclusions apply after.

**Node filters** (update nodes, drain/undrain, reboot, reservation node lists): `partition=`, `state=`, `user=`, `reservation=`, `drain=`/`drainreason=` (regex), keyword `all`/`ALL`. Multiple positive node filters **AND together** (intersection) — different from job filters. Hostlist ranges (`node[01-10]`, `gpu[01,03-04]`) expand automatically.

Examples:
```
slurm-cli show jobs state=running
slurm-cli delete jobs user=john
slurm-cli hold partition=gpu not:user=admin
slurm-cli hold jobname=test.*
slurm-cli drain drainreason="Not responding"
slurm-cli update nodes state=drain partition=gpu
slurm-cli update reservations test nodes=partition=cpu
```

## Output formats

Global flags precede the verb:

- `--style {pretty,json,csv}` (default `pretty`), or shorthands `-p`/`-j`/`--csv`
- `-d/--delimiter` — CSV delimiter (default `;`)
- `-z/--zebra` — striped rows (pretty)
- `-P/--profile NAME` — named profile from `~/.config/slurm-cli.profiles` (see the bundled `slurm_cli/slurm-cli.profiles` example)
- `-o/--profile-str STR` — inline profile override: `resource.columns=col1,col2;resource.styles.field=style`. Column suffix `+`/`-` = asc/desc sort.
- `--list-fields[=RESOURCE]` — discover available columns for a resource

Examples:
```
slurm-cli --json show jobs state=running
slurm-cli --profile compact show accounts
slurm-cli --profile-str "priority-,name" show qos
```

## Caching

Results are cached per-resource in `/tmp/slurm_cli_<resource>.json`, default timeout **600s**.

- `-f/--force-update` — bypass cache, force fresh query
- `-t/--cache-timeout SECONDS` — override timeout

**Important:** after `create`/`update`/`delete`, a following `show` may return stale cached data. Use `--force-update` to confirm the change actually took effect.

## Other flags

- `-y/--yes` — skip confirmation prompts on mutating ops
- `--dry-run` — preview without executing (also via `SLURM_CLI_DRYRUN=y` env var; `--no-dry-run` overrides)
- `-v/--verbose` — debug filter resolution
- `slurm-cli resources` — list all resource types
- `slurm-cli <verb> <resource> --help` — canonical per-resource examples
