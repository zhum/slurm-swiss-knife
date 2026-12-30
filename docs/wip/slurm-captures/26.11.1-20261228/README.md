# Partial live capture: Slurm 26.11.1

Source: existing containers from `~/Work/slurm-docker-testing-cluster`, collected
from `c1` using the standalone collector. Snapshot contains schemas, counts,
advertised help inventories and client versions; it contains no raw records.
All six help inventories succeeded. Accounting metadata was available, but job
history was empty. Controller-dependent queries timed out because slurmctld
could not recover its association-usage state. Event JSON was invalid, and the
coordinator-only query failed; accounts-with-coordinators was available.

Treat failed and empty probes as collection gaps, not removed features. Private
raw samples and the initial comparison are in
`/tmp/slurm-audit-26.11.1-20261228/`; they are not included here. Containers were
returned to their original stopped state. No controller recovery, state reset,
configuration edit, or volume recreation was performed.

Reproduce the offline comparison from the project root:

```bash
python3 utils/audit_slurm.py \
  docs/wip/slurm-captures/26.11.1-20261228/snapshot.json \
  --baseline slurm-24.05.5.json
```

See [release intake](../../slurm-release-intake.md) for the remaining evidence
and implementation gates before claiming full compatibility.
