# Temporary plan: Slurm 24.05 → 26.11.1 coverage

Status: in progress; `getent`, `listjobs`, and `liststeps` are implemented.
The `drainedtres`, `topoconf`, and `tasknode` query wrappers are also implemented,
along with association shares compatibility and partition `Exclusive` support.
Unchecked items below remain pending.
The [release intake workflow](slurm-release-intake.md) now covers offline
inventories, private representative samples, and per-release implementation
gates. A partial live 26.11.1 capture is retained under `slurm-captures/`;
controller recovery is needed before collecting representative workload records.
Repository: `/home/szhumatiy/Work/slurm-swiss-knife`.
Evidence: `slurm-24.05.5.json`, `slurm-26.11.1.json`, and
`changes-24.05.json`. The saved diff matches a recomputed comparison.

## Scope and implementation rules

- Fill newly observed command and field gaps; preserve 24.05 behavior.
- Distinguish missing wrappers, missing metadata, and data already accessible
  through generic JSON output. Do not count each nested schema member as a feature.
- Before editing each existing symbol, run upstream GitNexus impact analysis,
  report callers/processes/risk, and confirm UNKNOWN results with text search.
  Refresh or resolve stale/degraded graph results before relying on them.
- For each behavior: write a failing test, run it to confirm the cause, implement
  the smallest change, then rerun the test. Use mocked subprocesses and sanitized
  fixtures for routine checks.
- Reuse existing command wrappers, prefix resolution, profiles, and completion
  patterns. Add no dependencies or general-purpose dispatch framework.
- Keep current uncommitted work intact, including CLI, completion, tests, docs,
  and audit utilities.

## 1. Establish the missing evidence

- [ ] Inspect help or release-tag source from the exact two collected versions.
  Verify syntax, arguments, scope, permissions, and output for `exact`, `getent`,
  `listjobs`, `liststeps`, `tasknode`, `show drainedtres`, and `show topoconf`.
  In particular, determine whether `exact` is a command modifier rather than an
  independent operation; choose its CLI placement from that evidence.
- [x] Extend the collector with explicit read-only help probes for relevant
  client options and subcommand forms. Preserve probe status and snapshot schema
  compatibility; existing snapshots without option inventories must report
  unknown coverage rather than an empty inventory.
- [ ] Recollect comparable nonempty jobs, reservations, and representative
  accounting records on both versions. Diagnose the event `invalid_json` and
  coordinator `command_failed` probes without running repair/mutating commands.
- [ ] Produce a verified option delta. Confirm writable names and accepted values
  separately from observed JSON keys, including partition `Exclusive`.

Touches: `utils/collect_slurm_audit.py`, `utils/audit_slurm.py`,
`tests/test_slurm_audit.py`, sanitized fixtures, audit usage documentation.
Done when: command forms and option deltas have evidence, and failed/empty probes
remain visibly incomplete rather than proving absence or removal.

## 2. Fix compatibility and partition metadata first

- [x] Normalize association `shares_raw` display for both the 24.05 integer and 26.11
  object forms. Cover numeric zero, unset, infinite, and parent forms according
  to verified semantics. Keep raw JSON intact.
- [x] Add partition `Exclusive` display metadata, profile discovery, and completion.
  Verified upstream create/update syntax: `no|none|node|user|topo`; validation and
  dry-run tests cover all modes. Partition create/update now execute `scontrol`
  with separate option arguments, capability guards, and non-executing previews.
- [x] Preserve old partition fields for 24.05; do not delete `ExclusiveUser`,
  `ExclusiveTopo`, `NodeSets`, or `TRESBillingWeights` solely because they were
  absent from the newer observed output.

Touches: `utils/associations.py`, `utils/partitions.py`, `utils/profiles.py`,
`utils/prefix_utils.py`, `utils/autocomplete_script.py` under `src/slurm_cli/`,
and their existing tests/fixtures. Update bundled profiles only where necessary.
Done when: old/new fixtures render correctly, new partition syntax is discoverable,
and dry-run tests confirm the intended upstream arguments without changing a cluster.

## 3. Add the verified new command coverage

- [x] Add `update tres TRES NodeName=... Action=Drain|Resume|SetDrain ...` for
  per-device GRES/CPU and count-based resource/memory draining. Validate required
  reasons, duplicate/unknown selectors, ranges, UUID/count combinations, and
  unsupported clients before execution. Saved support uses advertised update
  and show drainedtres commands without a write probe. Add help/completion and
  offline mutation/dry-run/failure tests. Live hardware validation remains pending.

- [x] Wrap `show drainedtres` and `show topoconf` as the standalone `drainedtres`
  and `topoconf` commands, with verified selectors and native output preservation.
- [x] Implement `getent [NODE_NAME]` with capability gating, completion, tests,
  and usage documentation.
- [x] Implement `listjobs [NODE_NAME]` and `liststeps [NODE_NAME]` with capability
  gating, completion, tests, and usage documentation.
- [x] Implement `tasknode [JOB_STEP] [task=TASK_ID]` with local step-daemon
  semantics, environment defaults, saved capability gating, completion, error
  reporting, and dry-run tests. Live workload validation remains pending.
- [x] Add `swait [JOB_STEP]` step selection and `--follow` with streaming native
  output/exit status, timeout, quiet/verbose, dry-run, saved-help compatibility
  guards, completion, and offline help/version collection. Older clients retain
  whole-job waits; step/follow require a 26.11+ running job stepmgr. Mocked tests
  and an executable offline demo cover behavior; live stepmgr validation is pending.
- [x] Add `load FILE --declarative` using native sacctmgr flat files, saved
  load/version checks, confirmation/--yes, command-only previews, completion,
  and preserved native output/exit codes. Normal `load FILE` retains legacy
  behavior; `clean` is not exposed. Tests and an executable offline demo cover
  forwarding, guards, and failure handling; live reconciliation remains pending.
- [x] Add KV/KVPatch updates for jobs/nodes/partitions/reservations, KV creation
  on native create paths, shared JSON/patch validation and saved-version guards,
  optional kv display fields, and sacct --kv with explicit job selection.
  Job writes use separate arguments; reservation create/update now execute rather
  than echo. Metadata errors propagate without fallback. Offline tests/demo
  cover forwarding, guards, profiles, and failures; live metadata/plugin and
  accounting-persistence validation remains pending.
- [x] Add batch submission metadata through `sbatch --kv` (alias submit) and
  completed-job replacement/clearing through `update jobs ID KV=... --accounting`.
  Scope historical edits by explicit IDs/optional cluster, preserve live updates,
  validate before previews, and gate native capabilities. Reuse shared JSON
  validation; discovery/collection never submits jobs. Native failure, legacy,
  cache, script-argument, confirmation, and preview tests plus an offline demo
  are included. Live submission/accounting-permission validation remains pending.
- [ ] Expose `exact` in the appropriate place after its semantics are verified.
- [ ] Wire every addition through registration, prefix matching, resource/help
  metadata, shell completion, and the audit wrapper mapping as applicable.
  Mark a path mapped only after its implementation exists.
- [ ] Preserve subprocess failure reporting and existing dry-run behavior.
  Older installations should receive a clear upstream unsupported-command error;
  add version gating only if actual behavior requires it.

Touches: `src/slurm_cli/cli.py`, `utils/prefix_utils.py`,
`utils/autocomplete_script.py`, resource helpers if needed, `utils/audit_slurm.py`,
existing CLI/completion tests, help/usage documentation.
Done when: each path has argument-forwarding and error tests, CLI help/completion
coverage, and no command-prefix or alias regressions.

## 4. Expose new fields consistently

- [x] Add native `TresDecayHalfLife` create/update support for account/user
  associations and QoS, and partition `DefSegmentSize` (0–65534). Preserve native
  seconds/time syntax, zero and -1 semantics, and inner assignment delimiters.
  Validate before execution/CLI previews and API update previews. Completion and
  writes require saved client version 26.11+ because generic help omits these
  setter specifications. Live interoperability remains pending.

- [x] Nodes: register `cert_flags`, `drained_tres`, `gres_chunks`, `hres`, `kv`,
  `max_drained_tres`, `parameters`, `suspend_time`, `tls_cert_last_renewal`,
  and `topology` in profile discovery/completion. Reuse generic rendering;
  format structured timestamps/containers where existing rendering is insufficient.
  Numeric flags preserve zero/infinite/unset values; TLS time remains Unix seconds.
  Tests cover old/new records, non-mutating display, native JSON, and CSV quoting.
- [x] Associations: expose `tres.decay.half_life` as `tres_decay_half_life`.
- [x] QoS: expose `limits.max.jobs.count`, `limits.max.tres.minutes.total`,
  and `limits.tres.decay.half_life` through consistent profile fields.
  Profile names: `max_jobs_count`, `max_tres_minutes_total`, `tres_decay_half_life`.
- [x] Users: expose numeric `default.qos` as `default_qos` without lookup queries.
  Discovery, completion, tables, CSV, and templates cover all five fields with
  zero/infinite/empty/legacy tests. Raw JSON remains unchanged. No write options
  are inferred from JSON paths.
- [ ] Cross-check the new `sinfo` partition/resource/reason paths against actual
  project consumers. Update consumers if affected; avoid adding a separate `sinfo`
  wrapper just to mirror its schema.
- [ ] Verify generic JSON still preserves the new raw fields. Keep optional fields
  absent on 24.05 harmless, and avoid duplicating metadata where it is derived.

Touches: node, association, QoS, and user helpers; profile metadata/formatting;
completion; existing rendering tests with sanitized old/new fixtures.
Done when: fields are discoverable and render meaningful values without changing
default output unnecessarily or losing raw JSON data.

## 5. Close the accounting-report gap

- [x] Verify how to expose a minimal read-only `sacct` report within existing CLI
  conventions. Use one report command/resource and forward its selected format
  fields; do not create individual options for every output field.
- [x] Include the 15 added fields in report metadata/completion:
  `AvePids`, `Billing`, `BillingRaw`, `Exclusive`, `MaxPids`, `MaxPidsNode`,
  `MaxPidsTask`, `OriginalSLUID`, `OverSubscribe`, `QOSREQ`, `ReqReservation`,
  `Restarts`, `SLUID`, `SegmentSize`, `SlurmRC`.
- [x] Reuse existing report/output handling where applicable. Test field selection,
  empty results, upstream failures, and representative 24.05/26.11 output.
  Implemented `slurm-cli sacct` using the native-output helper, saved help-format
  inventories, per-option guards, field widths, and native default fallback.
  Mocked legacy/new-client tests cover all 15 added fields and cache persistence;
  live populated accounting-history validation remains pending.

This report follows compatibility fixes and direct wrapper additions. It exposes
one native report command; it does not create a separate option per output field.
Done when: one documented report exposes the new fields and retains a usable
field selection for 24.05.

## 6. Verify and document

- [ ] Run focused tests after each behavior, then the full suite and repository
  checks required by the touched files.
- [ ] Recompute the audit diff and coverage report. Review unmapped candidates
  against actual registrations; retain explicit limitations for partial wrappers,
  aliases, renamed fields, missing probes, and uncollected options.
- [ ] After implementation works, use `uvx showboat` to create executable usage
  demos and run `uvx showboat verify`. Use deterministic mocked Slurm clients for
  portable demos; label those separately from live interoperability validation.
- [ ] If representative clusters are available, perform read-only smoke checks
  on both versions. Keep writes covered by mocked subprocess/dry-run tests unless
  cluster changes have separate authorization.
- [ ] Before any commit, run GitNexus `detect-changes --scope all --repo .` and
  resolve partial/truncated results; report affected flows and remaining risks.

## Deliberately outside this plan

- No changes for the 26 new config keys: `show config` already forwards them.
- No deletion based solely on missing observed fields or empty record arrays.
- No blanket implementation of commands already missing in 24.05, interactive
  scontrol shell features, new dependencies, or broad CLI refactoring.
- No claim of complete Slurm option coverage until help inventories are collected.
