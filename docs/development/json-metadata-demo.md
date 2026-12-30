# Slurm JSON metadata

*2026-12-29T19:50:07Z by Showboat 0.6.1*
<!-- showboat-id: 1c3b1043-548e-48ea-9696-d5e1a86a8e11 -->

Offline demonstration using synthetic saved capabilities and mocked native execution. No cluster is changed. KV replaces an object; KV= clears it; KVPatch applies server-side JSON Patch operations. The CLI validates syntax and forwards one argument per setting. Native Slurm owns patch application, per-object atomicity, permissions, nesting, and persistence. Live cluster/plugin compatibility is not demonstrated here.

```bash
PYTHONPATH=src PYTHONWARNINGS=ignore /usr/bin/python3 - <<'PY'
import json
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.profiles import format_with_template

report = {"tools": {
    "scontrol": {"status":"ok", "version":"26.11.1",
                 "commands":["update","create"], "options":[], "checks":{}, "json":{}},
    "sacct": {"status":"ok", "commands":[], "options":["--jobs","--kv"],
              "checks":{}, "json":{}}
}}
runner = CliRunner()
def native(argv, **kwargs):
    if argv[0] == "sacct":
        return subprocess.CompletedProcess(argv, 0, '{"project":"science"}\n', "")
    print("Native argv:", json.dumps(argv))
    return subprocess.CompletedProcess(argv, 0, "", "")

with patch.object(features, "get_features", return_value=report):
    with patch("subprocess.run", side_effect=native) as run:
        examples = [
            ["update","jobs","42",'KV={"project":"science","note":"A B=x"}'],
            ["update","nodes","n1",'KVPatch=[{"op":"add","path":"/maintenance","value":true}]'],
            ["update","partitions","gpu","KV="],
            ["create","reservations","maint","nodes=n1",'KV={"ticket":42}'],
            ["sacct","--kv","--jobs","42"],
        ]
        for args in examples:
            print("CLI arguments:", json.dumps(args))
            result = runner.invoke(main, args)
            assert result.exit_code == 0, result.output
            print(result.output, end="")
        run.reset_mock()
        result = runner.invoke(main, ["update","nodes","n1","KV={}","--dry-run"])
        assert result.exit_code == 0, result.output
        print(result.output, end="")
        result = runner.invoke(main, ["update","nodes","n1","KV=[]","--dry-run"])
        assert result.exit_code != 0
        run.assert_not_called()
        print("Invalid object blocked before execution")
    metadata = {"set":False,"number":3,"tags":[True,None]}
    rendered = format_with_template("{kv}", {"kv":metadata})
    assert json.loads(rendered) == metadata
    print("Profile JSON:", rendered)
    error = subprocess.CalledProcessError(1, "scontrol", stderr="JSON patch test failed")
    with patch("subprocess.run", side_effect=error) as run:
        result = runner.invoke(main, ["update","nodes","n1","KVPatch=[]"])
        assert result.exit_code != 0 and "JSON patch test failed" in result.output
        run.assert_called_once()
        print("Native patch failure returns nonzero without fallback")
    report["tools"]["scontrol"]["version"] = "24.05.5"
    with patch("subprocess.run") as run:
        result = runner.invoke(main, ["update","nodes","n1","KV={}","--dry-run"])
        assert result.exit_code != 0 and "recheck-features" in result.output
        run.assert_not_called()
        print("Legacy client blocks metadata writes before execution")
PY
```

```output
CLI arguments: ["update", "jobs", "42", "KV={\"project\":\"science\",\"note\":\"A B=x\"}"]
Native argv: ["scontrol", "update", "jobid=42", "KV={\"project\":\"science\",\"note\":\"A B=x\"}"]
CLI arguments: ["update", "nodes", "n1", "KVPatch=[{\"op\":\"add\",\"path\":\"/maintenance\",\"value\":true}]"]
Native argv: ["scontrol", "update", "NodeName=n1", "KVPatch=[{\"op\":\"add\",\"path\":\"/maintenance\",\"value\":true}]"]
Node 'n1' updated successfully.
CLI arguments: ["update", "partitions", "gpu", "KV="]
Native argv: ["scontrol", "update", "partitionname=gpu", "kv="]
CLI arguments: ["create", "reservations", "maint", "nodes=n1", "KV={\"ticket\":42}"]
Native argv: ["scontrol", "create", "reservation", "name=maint", "nodes=n1", "kv={\"ticket\":42}"]
CLI arguments: ["sacct", "--kv", "--jobs", "42"]
{"project":"science"}
DRY RUN: scontrol update NodeName=n1 KV={}
Invalid object blocked before execution
Profile JSON: {"set":false,"number":3,"tags":[true,null]}
Native patch failure returns nonzero without fallback
Legacy client blocks metadata writes before execution
```
