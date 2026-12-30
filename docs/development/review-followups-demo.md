# Job metadata output, user hostlists and legacy Exclusive guards

*2026-12-30T17:45:12Z by Showboat 0.6.1*
<!-- showboat-id: 5f094a42-87d2-4ea9-8617-7c4b073ae729 -->

Job metadata remains structured in JSON output. Templates and tables show compact JSON with literal bracket text, and CSV quotes delimiters inside metadata. Older records without `kv` retain their existing shape.

User node filters expand each complete Slurm hostlist before deduplication, including lists such as `n[01,03]` and multiple bracket groups. The partition `Exclusive` setter and its option completion require a saved Slurm 26.11+ client check. Legacy `ExclusiveUser` remains available.

This repository-root demo uses synthetic records and saved capabilities. All native Slurm calls are mocked; no cluster is modified.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import csv
import io
import json
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.jobs import Job
from slurm_cli.utils.partitions import Partition

report = {"tools": {
    "scontrol": {"status": "ok", "version": "26.11.1", "commands": ["update", "create", "show job"], "options": ["--json"], "checks": {}, "json": {}},
    "squeue": {"status": "ok", "options": ["--json", "-u"], "checks": {}, "json": {}},
}}
runner = CliRunner()
metadata = {"ticket": 7, "set": True, "number": 4, "label": "a;b [red]", "nested": [False, None]}
record = {"job_id": 42, "kv": metadata}
with patch.object(features, "get_features", return_value=report):
    with patch.object(Job, "_fetch_jobs", return_value=[record]):
        result = runner.invoke(main, ["show", "jobs", "--json"])
        assert result.exit_code == 0 and json.loads(result.output)[0]["kv"] == metadata
        result = runner.invoke(main, ["show", "jobs", "-o", "{kv}"])
        assert result.exit_code == 0 and json.loads(result.output) == metadata
        result = runner.invoke(main, ["show", "jobs", "--csv", "-o", "kv"])
        rows = list(csv.reader(io.StringIO(result.output), delimiter=";"))
        assert result.exit_code == 0 and len(rows[1]) == 1
        assert json.loads(rows[1][0]) == metadata
        assert record["kv"] == metadata
        print("JSON, template and CSV retain the original metadata")
    assert "kv" not in Job._normalize_job({"job_id": 42})
    print("Legacy job record: no extra kv key")

    def native(argv, **kwargs):
        assert argv[0] == "squeue", "dry-run must not write"
        return subprocess.CompletedProcess(argv, 0, json.dumps({"jobs": [{"nodes": "n[01,03]"}]}), "")
    with patch("subprocess.run", side_effect=native):
        result = runner.invoke(main, ["drain", "user=alice", "reason=maintenance", "--dry-run"])
        assert result.exit_code == 0, result.output
        assert "n01,n03" in result.output
        print(result.output.strip())

    report["tools"]["scontrol"]["version"] = "24.05.5"
    with patch("subprocess.run") as native:
        for action in ("create", "update"):
            result = runner.invoke(main, [action, "partitions", "gpu", "Exclusive=user", "--dry-run"])
            assert result.exit_code != 0 and "requires a detected Slurm" in result.output
        native.assert_not_called()
    script = Partition.generate_autocomplete_options()
    options = next(line for line in script.splitlines() if 'local options="' in line)
    assert " exclusive=" not in options and " exclusiveuser=" in options
    print("24.05: Exclusive blocked in writes/previews and hidden from completion")

    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        result = runner.invoke(main, ["update", "partitions", "gpu", "exclusiveuser=yes"])
        assert result.exit_code == 0, result.output
        native.assert_called_once()
    print("24.05: legacy ExclusiveUser remains usable")

    report["tools"]["scontrol"]["version"] = "26.11.1"
    result = runner.invoke(main, ["update", "partitions", "gpu", "Exclusive=user", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "scontrol update partitionname=gpu exclusive=user" in result.output
    print(result.output.strip())
PYCODE
```

```output
JSON, template and CSV retain the original metadata
Legacy job record: no extra kv key
DRY RUN: scontrol update nodename=n01,n03 state=drain reason=maintenance
24.05: Exclusive blocked in writes/previews and hidden from completion
24.05: legacy ExclusiveUser remains usable
DRY RUN: scontrol update partitionname=gpu exclusive=user
```
