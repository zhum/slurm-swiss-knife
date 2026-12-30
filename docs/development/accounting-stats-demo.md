# Accounting statistics dispatch and permission errors

*2026-12-30T21:18:46Z by Showboat 0.6.1*
<!-- showboat-id: 777d60a6-b564-4495-98c1-d566126b5d14 -->

Run from the repository root. The examples mock native execution, so they need no cluster privileges. `slurm-cli get stats` and `slurm-cli show stats` use `sacctmgr list stats`. Successful text is preserved; a permission denial is an error with a nonzero exit code. Slurm still enforces the caller's privileges.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

runner = CliRunner()
with patch.object(features, "supports", return_value=True):
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "DBD statistics\n", "")) as native:
        result = runner.invoke(main, ["get", "stats"])
        assert result.exit_code == 0 and result.output == "DBD statistics\n"
        assert native.call_args.args[0] == ["sacctmgr", "--", "list", "stats"]
        print("Native query:", " ".join(native.call_args.args[0]))
        print(result.output.strip())
    message = "RC:2002 Your user doesn't have privilege to perform this action"
    with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "sacctmgr", stderr=message)):
        result = runner.invoke(main, ["show", "stats"])
        assert result.exit_code == 1 and message in result.output
        print("Permission failure: exit", result.exit_code)
        print(result.output.strip())
    with patch("subprocess.run") as native:
        result = runner.invoke(main, ["--dry-run", "get", "stats"])
        assert result.exit_code == 0
        native.assert_not_called()
        print(result.output.strip())
PYCODE
```

```output
Native query: sacctmgr -- list stats
DBD statistics
Permission failure: exit 1
Error: RC:2002 Your user doesn't have privilege to perform this action
DRY RUN: sacctmgr -- list stats
```
