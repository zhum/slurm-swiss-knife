# List local jobs and job steps

*2026-12-22T01:30:27Z by Showboat 0.6.1*
<!-- showboat-id: 3618be4a-2f82-485a-89bf-17f48f91d7da -->

Use `slurm-cli listjobs [NODE_NAME]` or `slurm-cli liststeps [NODE_NAME]` on the host running the job steps. NODE_NAME selects a local daemon in a multiple-slurmd setup. Both commands preserve native output and support `--dry-run` and `-v`. Native failures return a nonzero status. Each command is gated independently by the saved feature check; `slurm-cli recheck-features` refreshes it.

The following demo runs from a development checkout using /usr/bin/python3 with the project dependencies installed. It mocks the capability report and Slurm client, and its output is synthetic. No Slurm services are contacted.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
from subprocess import CompletedProcess
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

commands = ["listjobs", "liststeps"]
report = {"tools": {"scontrol": {
    "status": "ok", "commands": list(commands), "options": [],
    "json": {}, "checks": {},
}}}

def client_result(argv, **kwargs):
    kind = "job" if argv[1] == "listjobs" else "step"
    return CompletedProcess(argv, 0, "synthetic " + kind + " [123]\n", "")

runner = CliRunner()
with patch.object(features, "get_features", return_value=report):
    with patch("subprocess.run", side_effect=client_result) as client:
        for command in commands:
            for tail in ([], ["local-slurmd-2"], ["--dry-run"]):
                args = [command, *tail]
                result = runner.invoke(main, args, prog_name="slurm-cli")
                assert result.exit_code == 0, result.output
                print("$ slurm-cli " + " ".join(args))
                print(result.output, end="")
        assert [call.args[0] for call in client.call_args_list] == [
            ["scontrol", command, *tail]
            for command in commands for tail in ([], ["local-slurmd-2"])
        ]
        report["tools"]["scontrol"]["commands"].remove("listjobs")
        count = client.call_count
        blocked = runner.invoke(main, ["listjobs"], prog_name="slurm-cli")
        assert blocked.exit_code != 0 and "recheck-features" in blocked.output
        assert client.call_count == count
        allowed = runner.invoke(main, ["liststeps"], prog_name="slurm-cli")
        assert allowed.exit_code == 0 and client.call_count == count + 1
        print("Disabled listjobs blocked; supported liststeps still available: True")
PY
```

```output
$ slurm-cli listjobs
synthetic job [123]
$ slurm-cli listjobs local-slurmd-2
synthetic job [123]
$ slurm-cli listjobs --dry-run
DRY RUN: scontrol listjobs
$ slurm-cli liststeps
synthetic step [123]
$ slurm-cli liststeps local-slurmd-2
synthetic step [123]
$ slurm-cli liststeps --dry-run
DRY RUN: scontrol liststeps
Disabled listjobs blocked; supported liststeps still available: True
```
