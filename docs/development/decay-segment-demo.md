# Native TRES decay and partition segment defaults

*2026-12-29T18:38:36Z by Showboat 0.6.1*
<!-- showboat-id: 3bae8aab-242f-426a-87ca-51174e5c893c -->

TresDecayHalfLife is writable on account/user associations and QoS. Bare values are seconds; native time strings are preserved. Zero stops decay, and TRES=-1 removes an override. INFINITE, UNLIMITED, and relative arithmetic are rejected. Partitions accept defsegmentsize=0..65534; zero opts out of the cluster default. New writes/completion require a saved client version of 26.11 or newer; generic help does not enumerate these setters. This example mocks saved versions and native execution. It does not change a cluster or prove live server/topology compatibility.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import json
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main

report = {"tools": {tool: {"version": "26.11.1"}
                    for tool in ("sacctmgr", "scontrol")}}
runner = CliRunner()
examples = [
    ["update", "accounts", "science", "TresDecayHalfLife=cpu=0,gres/gpu=1:30"],
    ["update", "associations", "name=alice", "account=science", "set",
     "TresDecayHalfLife=cpu=-1,gres/gpu=30-0"],
    ["update", "qos", "normal", "TresDecayHalfLife=cpu=90"],
    ["update", "partitions", "gpu", "DefSegmentSize=0"],
]
with patch("slurm_cli.utils.features.get_features", return_value=report):
    with patch("slurm_cli.utils.features.supports", return_value=True):
        with patch("subprocess.run") as native:
            native.return_value.stdout = ""
            for args in examples:
                native.reset_mock()
                result = runner.invoke(main, args)
                assert result.exit_code == 0, result.output
                native.assert_called_once()
                print("Native argv:", json.dumps(native.call_args.args[0]))

            native.reset_mock()
            result = runner.invoke(main, [
                "update", "qos", "normal", "TresDecayHalfLife=cpu=0", "--dry-run"])
            assert result.exit_code == 0, result.output
            native.assert_not_called()
            print(result.output.strip())

            for args in [
                ["update", "qos", "normal", "TresDecayHalfLife=cpu=INFINITE"],
                ["update", "partitions", "gpu", "defsegmentsize=65535"],
            ]:
                result = runner.invoke(main, args)
                assert result.exit_code != 0
                native.assert_not_called()
            print("Invalid decay/segment values blocked before writing: True")

            report["tools"]["sacctmgr"]["version"] = "24.05.5"
            result = runner.invoke(main, [
                "update", "qos", "normal", "TresDecayHalfLife=cpu=90", "--dry-run"])
            assert result.exit_code != 0 and "recheck-features" in result.output
            native.assert_not_called()
            result = runner.invoke(main, ["update", "qos", "normal", "priority=42"])
            assert result.exit_code == 0, result.output
            native.assert_called_once()
            print("Legacy client blocks new setters while ordinary updates remain usable: True")
PY
```

```output
Native argv: ["sacctmgr", "-i", "modify", "account", "where", "name=science", "set", "TresDecayHalfLife=cpu=0,gres/gpu=1:30"]
Native argv: ["sacctmgr", "-i", "modify", "user", "where", "name=alice", "account=science", "set", "TresDecayHalfLife=cpu=-1,gres/gpu=30-0"]
Native argv: ["sacctmgr", "-i", "modify", "qos", "where", "name=normal", "set", "tresdecayhalflife=cpu=90"]
Native argv: ["scontrol", "update", "partitionname=gpu", "defsegmentsize=0"]
DRY RUN: sacctmgr -i modify qos where name=normal set tresdecayhalflife=cpu=0
Invalid decay/segment values blocked before writing: True
Legacy client blocks new setters while ordinary updates remain usable: True
```
