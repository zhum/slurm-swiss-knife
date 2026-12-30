# Waiting for Slurm steps

*2026-12-29T18:57:26Z by Showboat 0.6.1*
<!-- showboat-id: e685d69a-ef50-4f1c-aaf1-fc6ea7b30911 -->

Offline examples with synthetic client capabilities and mocked waits; no Slurm job is contacted. Native stdout/stderr are inherited so real completion records stream immediately. Both step selection and --follow require the saved client help to advertise --follow and a Slurm 26.11+ running job step manager. Older clients keep whole-job waits. A completed wait is not proof that a step succeeded.

```bash
PYTHONPATH=src PYTHONWARNINGS=ignore /usr/bin/python3 - <<'PY'
import json
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report = {"tools": {"swait": {
    "status": "ok", "commands": [], "options": [
        "--follow", "--timeout", "--quiet", "--verbose"
    ], "checks": {}, "json": {}
}}}
runner = CliRunner()

def native(argv, **kwargs):
    assert kwargs == {"check": False}
    print("Native argv:", json.dumps(argv))
    return subprocess.CompletedProcess(argv, 0)

with patch.object(features, "get_features", return_value=report):
    with patch("subprocess.run", side_effect=native) as run:
        for args in (["swait", "12345.0"], ["swait", "12345_3.0"],
                     ["swait", "--follow", "--timeout", "60", "12345"]):
            print("$ slurm-cli", " ".join(args))
            result = runner.invoke(main, args)
            assert result.exit_code == 0, result.output
            print(result.output, end="")
        run.reset_mock()
        result = runner.invoke(main, ["swait", "--follow", "12345", "--dry-run"])
        assert result.exit_code == 0, result.output
        print(result.output, end="")
        result = runner.invoke(main, ["swait", "--follow", "12345.0"])
        assert result.exit_code != 0
        run.assert_not_called()
        print("Conflicting step/follow rejected before execution")
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 2)):
        result = runner.invoke(main, ["swait", "--timeout", "1", "12345"])
        assert result.exit_code == 2
        print("Native timeout exit status preserved:", result.exit_code)
    report["tools"]["swait"]["options"].remove("--follow")
    with patch("subprocess.run") as run:
        result = runner.invoke(main, ["swait", "12345.0", "--dry-run"])
        assert result.exit_code != 0 and "recheck-features" in result.output
        run.assert_not_called()
        print("Legacy client blocks step selection before execution")
        result = runner.invoke(main, ["swait", "12345", "--dry-run"])
        assert result.exit_code == 0, result.output
        print(result.output, end="")
PY
```

```output
$ slurm-cli swait 12345.0
Native argv: ["swait", "12345.0"]
$ slurm-cli swait 12345_3.0
Native argv: ["swait", "12345_3.0"]
$ slurm-cli swait --follow --timeout 60 12345
Native argv: ["swait", "--follow", "--timeout=60", "12345"]
DRY RUN: swait --follow 12345
Conflicting step/follow rejected before execution
Native timeout exit status preserved: 2
Legacy client blocks step selection before execution
DRY RUN: swait 12345
```
