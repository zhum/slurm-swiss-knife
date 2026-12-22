# Temporary plan: Slurm 24.05 → 26.11.1 coverage

Status: planning only; implementation has not started.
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
- [ ] Extend the collector with explicit read-only help probes for relevant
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

- [ ] Normalize association `shares_raw` for both the 24.05 integer and 26.11
  object forms. Cover numeric zero, unset, infinite, and parent forms according
  to verified semantics. Keep raw JSON intact.
- [ ] Add partition `Exclusive` display metadata, profile discovery, and completion.
  After step 1 verifies writable syntax, add create/update validation and values.
- [ ] Preserve old partition fields for 24.05; do not delete `ExclusiveUser`,
  `ExclusiveTopo`, `NodeSets`, or `TRESBillingWeights` solely because they were
  absent from the newer observed output.

Touches: `utils/associations.py`, `utils/partitions.py`, `utils/profiles.py`,
`utils/prefix_utils.py`, `utils/autocomplete_script.py` under `src/slurm_cli/`,
and their existing tests/fixtures. Update bundled profiles only where necessary.
Done when: old/new fixtures render correctly, new partition syntax is discoverable,
and dry-run tests confirm the intended upstream arguments without changing a cluster.

## 3. Add the verified new command coverage

- [ ] Implement `show drainedtres` and `show topoconf` using the existing show
  wrapper/resource pattern; expose verified arguments and output behavior.
- [ ] Implement `getent`, `listjobs`, `liststeps`, and `tasknode` with the smallest
  wrappers that support their documented required arguments and relevant options.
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

- [ ] Nodes: register `cert_flags`, `drained_tres`, `gres_chunks`, `hres`, `kv`,
  `max_drained_tres`, `parameters`, `suspend_time`, `tls_cert_last_renewal`,
  and `topology` in profile discovery/completion. Reuse generic rendering;
  format structured timestamps/containers where existing rendering is insufficient.
- [ ] Associations: expose `tres.decay.half_life` through a documented profile field.
- [ ] QoS: expose `limits.max.jobs.count`, `limits.max.tres.minutes.total`,
  and `limits.tres.decay.half_life` through consistent profile fields.
- [ ] Users: expose `default.qos` through a named profile field. Add write-option
  completion only if exact-version help confirms the corresponding writable option.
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

- [ ] Verify how to expose a minimal read-only `sacct` report within existing CLI
  conventions. Use one report command/resource and forward its selected format
  fields; do not create individual options for every output field.
- [ ] Include the 15 added fields in report metadata/completion:
  `AvePids`, `Billing`, `BillingRaw`, `Exclusive`, `MaxPids`, `MaxPidsNode`,
  `MaxPidsTask`, `OriginalSLUID`, `OverSubscribe`, `QOSREQ`, `ReqReservation`,
  `Restarts`, `SLUID`, `SegmentSize`, `SlurmRC`.
- [ ] Reuse existing report/output handling where applicable. Test field selection,
  empty results, upstream failures, and representative 24.05/26.11 output.

This is a new reporting surface, so implement it after compatibility fixes and
direct wrapper gaps. Exact command naming and output handling depend on step 1.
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
