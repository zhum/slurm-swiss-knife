# Repeatable Slurm release intake

Use this workflow for each new release, comparing both the oldest supported
deployment (currently the supplied 24.05 snapshot) and the previous release.
Keep the existing snapshots immutable.

## Current live capture (26.11.1)

Captured using the existing `~/Work/slurm-docker-testing-cluster` image and
containers. Results are private and local at
`/tmp/slurm-audit-26.11.1-20261228/`: `snapshot.json`, `vs-24.05.json`, and
`raw-samples/`. These temporary files are not committed and may be cleaned by
the operating system; copy them to suitable private storage if needed.
A metadata-only copy of the snapshot is retained at
`slurm-captures/26.11.1-20261228/snapshot.json` beside this plan. Raw records are
not included in that copy.

All six client help inventories succeeded. Six representative JSON sample files
were saved. Available record counts: accounts 1, accounts-with-coordinators 1,
associations 2, QoS 1, users 1. Accounting job history was empty. Controller
queries timed out; event JSON was invalid and the coordinator-only query failed.
Do not treat this capture as complete job/node/reservation compatibility evidence.

The existing controller cannot start because its association-usage state cannot
be recovered (`No Assoc usage file ... to recover`). No state was discarded or
volumes recreated. Before collecting busy-workload records, repair/recover that
state with a backup or provision an isolated fresh test cluster; do not force an
existing database/state upgrade as part of collection. Then arrange representative
test jobs/reservations and recollect into a fresh capture directory. Containers
started for this capture are returned to their original stopped state.

## Capture on the target cluster

For controlled local workloads, [`make integration`](../development/docker-integration.md)
builds selected releases from the sibling Docker cluster repo, runs live smoke
tests, and saves snapshots and representative samples from fresh disposable
clusters. Use this runner to compare releases under the same test configuration.

Copy `utils/collect_slurm_audit.py` onto the login node. It is standalone,
requires Python 3.9+, and only executes fixed read-only probes. Do not install
the latest slurm-cli on an old cluster merely to collect compatibility evidence.

Choose a fresh directory for each release and workload condition:

```bash
mkdir -p /tmp/slurm-audit-NEWRELEASE-busy
python3 collect_slurm_audit.py --timeout 20 \
  --output /tmp/slurm-audit-NEWRELEASE-busy/snapshot.json \
  --samples-dir /tmp/slurm-audit-NEWRELEASE-busy/raw-samples \
  --sample-limit 5
```

`--output` and `--samples-dir` refuse overwrites. Snapshots/sample files are mode
0600 and the sample directory is 0700. Without the sample option no raw values
are saved. Samples can contain names, commands, configuration secrets and other
cluster data: keep them local and review/sanitize before sharing or committing.
Record field/type inventories still cover the complete responses, independently
of the sample limit. Arrays in samples are bounded and selected for field/type
diversity; this does not guarantee all semantic edge cases are represented.

Repeat capture during representative existing workloads: running and pending
jobs, job arrays and steps, populated reservations, nodes with drained resources,
and accounting history. The collector does not submit jobs or create reservations.
Use the same account, cluster configuration and comparable workload conditions
for comparisons. Inspect record counts: an empty or failed probe is incomplete
evidence, not proof that a feature was removed.

The accounts-with-coordinators query provides an alternative to the historical
coordinator probe. The latter remains in the snapshot to retain comparable
failure evidence. Events with invalid JSON likewise remain explicit failures.
Accounting JSON support is probed independently; older clients may not support it.

## Compare offline

Copy the snapshots back to a workstation; keep raw sample directories private.

```bash
python3 utils/audit_slurm.py NEWRELEASE-snapshot.json \
  --baseline slurm-24.05.5.json > /tmp/slurm-vs-legacy.json
PYTHONPATH=src python3 utils/audit_slurm.py NEWRELEASE-snapshot.json \
  --baseline PREVIOUS-snapshot.json --project-coverage > /tmp/slurm-upgrade.json
```

Review `diff.inventories`, `diff.probes`, `inventory_gaps`, `collection_gaps`,
and project coverage. Old schema-1 snapshots remain readable; missing inventories
or counts are reported as not collected. Do not interpret them as empty feature
sets. `--check` requires a baseline and fails for drift or incomplete evidence.
Help lists advertise syntax, not permissions or server support for every option.
Offline snapshots are evidence for implementation planning, not a replacement
for the runtime capability cache on the cluster where slurm-cli executes.

## Turn evidence into implementation work

For each candidate, record exact release/parser, source probe, representative
fixture, existing caller, legacy behavior, proposed newer path and acceptance test.

| Evidence | Implementation decision |
|---|---|
| Added command/path | Implement a minimal wrapper only when useful; gate it on saved capability checks; test unavailable clients. |
| Added flag with a faster query | Verify identical results, probe read-only support, select the fast path from saved results, retain the legacy query. |
| Changed field type | Fix shared display/normalization first; test both schemas and preserve native JSON. |
| New display field | Add profile discovery/completion and formatting; absence on old releases must remain harmless. |
| Writable parameter/value | Confirm exact-version help/schema/source; use mocked writes and dry-run tests before any separately authorized live write. |
| Missing field/failed or empty probe | Recollect or investigate; do not delete old handling based on this evidence. |

Next implementation order after intake:

1. Review the remaining `sinfo` consumer compatibility and capture gaps.
2. Collect populated live accounting history to validate the implemented `sacct`
   report against the captured field inventories.

Partition `Exclusive`, the local `tasknode` wrapper, and optional node display
fields, user default QoS, and association/QoS limits and decay fields are
implemented with offline/mocked/dry-run tests. Representative live workload
checks remain pending. The native `sacct` report is implemented with cached
client field discovery, legacy defaults, field selection/completion, and
mocked output/failure tests.

`TresDecayHalfLife` writes and partition `DefSegmentSize` writes are implemented
with native value preservation, validation, and a saved 26.11+ client-version
guard. Generic help omits these setter specifications; server permissions and
configuration constraints still require live interoperability validation.

Native accounting imports (`load FILE`, with optional `--declarative`) now use
saved load/version support, command-only previews, confirmation, and native
output/error semantics. Declarative mode requires a 26.11+ client; normal load
remains available on older clients. Live reconciliation/idempotence and server
interoperability still need validation on an authorized disposable database.

For each behavior use red/green tests with sanitized old/new fixtures. Verify
old snapshots load, unsupported commands are blocked before execution, old query
paths still work, and JSON output retains upstream data. Run the full suite,
verify Showboat demos, and run graph change analysis before committing. Perform
read-only smoke checks on both releases when cluster access is available.
