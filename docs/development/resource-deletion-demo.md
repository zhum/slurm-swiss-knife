# Delete named reservations and accounts

*2026-12-30T01:36:59Z by Showboat 0.6.1*
<!-- showboat-id: ba094ab2-646e-4cdc-bf6a-81d1dcf0fbd3 -->

Run `slurm-cli delete reservations maint` or `slurm-cli delete accounts research`. Each command requests confirmation; `--yes` skips it and `--dry-run` previews without deleting. Account deletion now executes `sacctmgr -i delete account where name=research`; reservation deletion sends the actual name to `scontrol`. The account name must be nonempty. Capability checks still apply, and native failures return a nonzero exit status.

These examples run from the repository root with mocked clients. They do not modify a live cluster.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

runner = CliRunner()
with patch.object(features, "supports", return_value=True):
    for resource, name, expected in (
        ("reservations", "maint", ["scontrol", "delete", "reservationname=maint"]),
        ("accounts", "research", ["sacctmgr", "-i", "delete", "account", "where", "name=research"]),
    ):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess(expected, 0, "", "")) as native:
            result = runner.invoke(main, ["delete", resource, name, "--yes"])
            assert result.exit_code == 0, result.output
            native.assert_called_once_with(expected, check=True, capture_output=True, text=True)
            print("Executed:", " ".join(expected))
        with patch("subprocess.run") as native:
            preview = runner.invoke(main, ["delete", resource, name, "--dry-run"])
            declined = runner.invoke(main, ["delete", resource, name], input="n\n")
            assert preview.exit_code == 0 and "DRY RUN" in preview.output
            assert declined.exit_code != 0 and "cancelled" in declined.output
            native.assert_not_called()
            print(resource + ": preview and declined confirmation made no native calls")
        error = subprocess.CalledProcessError(1, expected, stderr="Permission denied")
        with patch("subprocess.run", side_effect=error):
            result = runner.invoke(main, ["delete", resource, name, "--yes"])
            assert result.exit_code == 1 and "successfully" not in result.output
            assert "Permission denied" in result.output
            print(resource + ": native failure returned exit 1")
PYCODE
```

```output
Executed: scontrol delete reservationname=maint
reservations: preview and declined confirmation made no native calls
reservations: native failure returned exit 1
Executed: sacctmgr -i delete account where name=research
accounts: preview and declined confirmation made no native calls
accounts: native failure returned exit 1
```
