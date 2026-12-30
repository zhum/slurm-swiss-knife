# Audit Slurm commands and output fields

**

The collector also captures optional schema-1 `inventories` (advertised flags
and command forms), UTC collection time, and JSON record counts. Use
`--output FILE` for a private, non-overwriting snapshot and optionally
`--samples-dir DIRECTORY --sample-limit 5` for private **raw** representative
records. Raw samples are never embedded in the normal snapshot/report.
See [release intake](../wip/slurm-release-intake.md) for repeatable per-release
capture commands, sampling limitations, legacy compatibility and implementation
planning. Reports expose `inventory_gaps` and `collection_gaps`; uncollected
legacy inventories and empty records remain unknown evidence.

*2026-12-17T19:15:25Z by Showboat 0.6.1*
<!-- showboat-id: d5d3082a-aeac-412e-b2a0-33e7e5e75b6c -->

## Collect on the target cluster

Copy `utils/collect_slurm_audit.py` to a login node, or run it from the checkout. It needs Python 3.9 or newer and Slurm client binaries on PATH. Use the same account and comparable cluster settings before and after an upgrade.

    python3 collect_slurm_audit.py --timeout 20 > slurm-before.json
    python3 collect_slurm_audit.py --timeout 20 > slurm-after.json

The collector runs a fixed set of read-only probes once each. It saves client versions, command paths advertised by `scontrol --help`, field paths and observed types, JSON parser versions when reported, and probe status. It omits record values and raw diagnostics. Review snapshots before sharing because a site-defined JSON key can still contain site-specific information.

## Compare on a workstation

Run this from the repository root after copying back both snapshots. The baseline is optional if you only want a summary of one snapshot.

    python3 utils/audit_slurm.py slurm-after.json --baseline slurm-before.json > slurm-diff.json

With `--check`, the script exits 1 when the comparison has drift or an incomplete probe. Run without that flag for an informational report. If the project's dependencies are installed, add `--project-coverage` and set `PYTHONPATH=src` to see unmapped scontrol commands and observed fields without a same-name profile entry. Those are review candidates because profiles can rename or compute fields. A mapped wrapper can cover a subset of the upstream command's options.

## Interpret the report

An empty array or null container can leave child fields unobserved, and a failed probe has its own status. A missing path means the field disappeared from comparable observed output. Use representative jobs, nodes, reservations, and accounting records to confirm suspected changes. The help inventory covers the advertised commands and select nested forms. For undocumented commands or unobserved fields, review the dispatcher and schema from the exact release tag.

The example below uses a temporary fake Slurm client. It changes a field type and adds an advertised command between captures.

```bash
set -eu
audit_demo_dir=$(mktemp -d)
trap 'rm -r "$audit_demo_dir"' EXIT
audit_python=$(command -v python3)
cat > "$audit_demo_dir/scontrol" <<'SH'
#!/bin/sh
case "$*" in
    --version) printf 'slurm %s\n' "$AUDIT_DEMO_VERSION" ;;
    --help)
        printf '    Valid <COMMAND> values are:\n     show <ENTITY>\n'
        if [ "$AUDIT_DEMO_VERSION" = 26.05.1 ]; then
            printf '     write config <filename>\n'
        fi
        printf '\n  <ENTITY> may be "job"\n'
        ;;
    "show job --json") printf '{"jobs":[{"job_id":%s}]}\n' "$AUDIT_DEMO_JOB_ID" ;;
    *) exit 1 ;;
esac
SH
chmod +x "$audit_demo_dir/scontrol"
AUDIT_DEMO_VERSION=25.11.1 AUDIT_DEMO_JOB_ID=12 PATH="$audit_demo_dir" \
    "$audit_python" utils/collect_slurm_audit.py > "$audit_demo_dir/before.json"
AUDIT_DEMO_VERSION=26.05.1 AUDIT_DEMO_JOB_ID='"12"' PATH="$audit_demo_dir" \
    "$audit_python" utils/collect_slurm_audit.py > "$audit_demo_dir/after.json"
"$audit_python" utils/audit_slurm.py "$audit_demo_dir/after.json" \
    --baseline "$audit_demo_dir/before.json" | "$audit_python" -c '
import json, sys
diff = json.load(sys.stdin)["diff"]
print("New commands:", ", ".join(diff["commands"]["added"]))
change = diff["probes"]["scontrol show job --json"]["changed_types"]["$/jobs/[]/job_id"]
print("Job ID changed:", change["before"][0], "->", change["after"][0])
'
```

```output
New commands: write config
Job ID changed: integer -> string
```

The extended example below demonstrates optional inventories, private bounded samples chosen for structural diversity, and legacy inventory comparisons. It uses synthetic records and a mocked read-only probe; the production collector does not execute commands discovered from help.

```bash
PYTHONPATH=.:src /usr/bin/python3 - <<'PY'
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from utils import collect_slurm_audit as collector
from utils.audit_slurm import compare

help_text = """ --json[=parser]  JSON
 -h, --help  Help
    Valid <COMMAND> values are:
     show <ENTITY>  show records

  <ENTITY> may be "job"
"""
def probe(argv, timeout):
    if argv[-1] == "--version":
        return {"status": "ok"}, "slurm 26.11.1"
    if argv[-1] == "--help":
        return {"status": "ok"}, help_text
    if tuple(argv) == ("scontrol", "show", "job", "--json"):
        return {"status": "ok"}, json.dumps({"jobs": [
            {"name": "example", "job_id": 1},
            {"name": "example", "job_id": 2},
            {"name": "example", "job_id": 3, "extra": {"set": False}},
        ]})
    return {"status": "command_failed"}, ""

with tempfile.TemporaryDirectory() as directory:
    samples = Path(directory) / "samples"
    with patch.object(collector, "probe", side_effect=probe):
        snapshot = collector.collect(1, samples_dir=samples, sample_limit=2)
    sample = json.loads((samples / "scontrol-show-job.json").read_text())
    assert len(sample["jobs"]) == 2 and any("extra" in row for row in sample["jobs"])
    assert samples.stat().st_mode & 0o777 == 0o700
    assert (samples / "scontrol-show-job.json").stat().st_mode & 0o777 == 0o600
    assert "example" not in json.dumps(snapshot)
    legacy = dict(snapshot)
    legacy.pop("inventories")
    delta = compare(legacy, snapshot)
    assert delta["inventories"]["scontrol"]["before"] == "not_collected"
    print("Advertised flags captured:", "--json" in snapshot["inventories"]["scontrol"]["options"])
    print("Observed jobs:", snapshot["probes"]["scontrol show job --json"]["record_counts"]["jobs"])
    print("Bounded samples with additional field shapes:", len(sample["jobs"]))
    print("Raw values excluded from snapshot: True")
    print("Legacy option inventory remains unknown: True")
PY
```

```output
Advertised flags captured: True
Observed jobs: 3
Bounded samples with additional field shapes: 2
Raw values excluded from snapshot: True
Legacy option inventory remains unknown: True
```
