# Inspect local job-step users and groups

*2026-12-22T01:24:03Z by Showboat 0.6.1*
<!-- showboat-id: b65035a9-ee0c-418e-a150-2e0aba189033 -->

Use `slurm-cli getent` on the host running the job steps. `slurm-cli getent NODE_NAME` selects a local daemon in a multiple-slurmd setup, rather than contacting a remote node. Add `-v` to see the native command or `--dry-run` to preview it. The saved capability check must advertise `getent`; use `slurm-cli recheck-features` to refresh that check after an upgrade. Native text output is preserved, and execution failures return a nonzero status.

The following development-checkout demo uses a mocked capability report and client. Its sample output is synthetic; no Slurm services are contacted. `/usr/bin/python3` needs the project's development dependencies.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
from subprocess import CompletedProcess
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report = {"tools": {"scontrol": {
    "status": "ok", "commands": ["getent"], "options": [],
    "json": {}, "checks": {},
}}}
runner = CliRunner()
with patch.object(features, "get_features", return_value=report):
    with patch("subprocess.run", return_value=CompletedProcess(
        ["scontrol", "getent"], 0, "example user/group record [unmodified]\n", ""
    )) as client:
        for args in (
            ["getent"],
            ["getent", "local-slurmd-2"],
            ["getent", "local-slurmd-2", "--dry-run"],
        ):
            result = runner.invoke(main, args, prog_name="slurm-cli")
            assert result.exit_code == 0, result.output
            print("$ slurm-cli " + " ".join(args))
            print(result.output, end="")
        assert [call.args[0] for call in client.call_args_list] == [
            ["scontrol", "getent"],
            ["scontrol", "getent", "local-slurmd-2"],
        ]
        report["tools"]["scontrol"]["commands"].clear()
        result = runner.invoke(main, ["getent"], prog_name="slurm-cli")
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        assert client.call_count == 2
        print("Unsupported getent blocked: True")
PY
```

```output
$ slurm-cli getent
example user/group record [unmodified]
$ slurm-cli getent local-slurmd-2
example user/group record [unmodified]
$ slurm-cli getent local-slurmd-2 --dry-run
DRY RUN: scontrol getent local-slurmd-2
Unsupported getent blocked: True
```
