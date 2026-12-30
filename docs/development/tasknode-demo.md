# Local task-to-node placement

*2026-12-29T02:04:38Z by Showboat 0.6.1*
<!-- showboat-id: 714a73dc-8d45-4c85-98cc-1148e1ef2050 -->

Use `slurm-cli tasknode [JOB_STEP] [task=TASK_ID]` on a node belonging to the step. Omit JOB_STEP to let Slurm use its job/step environment. Task IDs are global ranks; batch/extern steps have no task layout. The command preserves native output, supports -v and --dry-run, and requires saved capability support (refresh with slurm-cli recheck-features). This portable demo mocks the saved check and native query; it does not contact a cluster or validate live Slurm interoperability.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main

runner = CliRunner()
with patch("slurm_cli.utils.features.supports", return_value=True):
    with patch("subprocess.run") as client:
        client.return_value.stdout = "StepId=12345.0\nTaskId=0 Node=c1\n"
        result = runner.invoke(main, ["tasknode", "12345.0", "task=0"])
        assert result.exit_code == 0, result.output
        assert client.call_args.args[0] == [
            "scontrol", "tasknode", "12345.0", "task=0"]
        print(result.output, end="")
        client.reset_mock()
        result = runner.invoke(main, [
            "tasknode", "12345.0", "task=0", "--dry-run"])
        assert result.exit_code == 0, result.output
        client.assert_not_called()
        print(result.output, end="")
        result = runner.invoke(main, ["tasknode"])
        assert result.exit_code == 0, result.output
        assert client.call_args.args[0] == ["scontrol", "tasknode"]
        print("No job argument: native Slurm selects the environment's job/step.")
        client.side_effect = subprocess.CalledProcessError(
            1, "scontrol", stderr="Permission denied")
        result = runner.invoke(main, ["tasknode", "12345.0"])
        assert result.exit_code != 0
        print(result.output, end="")
with patch("slurm_cli.utils.features.supports", return_value=False):
    result = runner.invoke(main, ["tasknode", "--dry-run"])
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    print("Unsupported tasknode: blocked; refresh with slurm-cli recheck-features.")
PY
```

```output
StepId=12345.0
TaskId=0 Node=c1
DRY RUN: scontrol tasknode 12345.0 task=0
No job argument: native Slurm selects the environment's job/step.
Error: Permission denied
Unsupported tasknode: blocked; refresh with slurm-cli recheck-features.
```
