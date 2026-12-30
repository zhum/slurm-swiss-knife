# Native declarative accounting imports

*2026-12-29T19:25:55Z by Showboat 0.6.1*
<!-- showboat-id: 083d067a-7227-481e-8663-8fa96b313956 -->

Offline demo with a native-format sample file and mocked Slurm capabilities/execution. No database is contacted. Declarative imports can reset omitted limits for listed entities and leave partial changes committed after failure; Slurm performs reconciliation and validates the file. The preview prints the command only, not a database diff. Normal imports remain available on legacy clients.

```bash
PYTHONPATH=src PYTHONWARNINGS=ignore /usr/bin/python3 - <<'PY'
import json
import subprocess
from pathlib import Path
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report = {"tools": {"sacctmgr": {
    "status": "ok", "commands": ["load"], "options": ["-i"],
    "checks": {}, "json": {}, "version": "26.11.1"
}}}
runner = CliRunner()

def native(argv, **kwargs):
    assert kwargs == {"check": False}
    print("Native argv:", json.dumps(argv))
    return subprocess.CompletedProcess(argv, 0)

with runner.isolated_filesystem():
    filename = "accounting layout.cfg"
    Path(filename).write_text(
        "Cluster - example\nParent - root\nAccount - science:FairShare=10\n"
    )
    with patch.object(features, "get_features", return_value=report):
        print("$ slurm-cli load 'accounting layout.cfg' --declarative --dry-run")
        with patch("subprocess.run") as run:
            result = runner.invoke(main, ["load", filename, "--declarative", "--dry-run"])
            assert result.exit_code == 0, result.output
            print(result.output, end="")
            run.assert_not_called()

        print("$ slurm-cli load 'accounting layout.cfg' --declarative")
        with patch("subprocess.run", side_effect=native):
            result = runner.invoke(main, ["load", filename, "--declarative"], input="y\n")
            assert result.exit_code == 0, result.output
            print(result.output, end="")

        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1)):
            result = runner.invoke(main, ["load", filename, "--declarative", "--yes"])
            assert result.exit_code == 1
            print("Native import failure status preserved:", result.exit_code)

        report["tools"]["sacctmgr"]["version"] = "24.05.5"
        with patch("subprocess.run") as run:
            result = runner.invoke(main, ["load", filename, "--declarative", "--dry-run"])
            assert result.exit_code != 0 and "recheck-features" in result.output
            print("Legacy client blocks declarative mode before execution")
            result = runner.invoke(main, ["load", filename, "--dry-run"])
            assert result.exit_code == 0, result.output
            print(result.output, end="")
            run.assert_not_called()
PY
```

```output
$ slurm-cli load 'accounting layout.cfg' --declarative --dry-run
DRY RUN: sacctmgr -i load 'file=accounting layout.cfg' declarative
$ slurm-cli load 'accounting layout.cfg' --declarative
Declarative import resets omitted limits for listed entities; failures can leave partial changes committed. Apply this file? [y/N]: y
Native argv: ["sacctmgr", "-i", "load", "file=accounting layout.cfg", "declarative"]
Native import failure status preserved: 1
Legacy client blocks declarative mode before execution
DRY RUN: sacctmgr -i load 'file=accounting layout.cfg'
```
