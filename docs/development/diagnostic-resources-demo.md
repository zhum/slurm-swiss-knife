# Diagnostic resource routing and native errors

*2026-12-30T21:33:37Z by Showboat 0.6.1*
<!-- showboat-id: 8f45493b-bd5b-4d0f-b4ec-efeb8fc87d88 -->

Run from the repository root. Native calls are mocked here; live tests run separately through `make integration`. Problems, licenses, TRES and transactions use their native listing commands. Events keep their structured handler and propagate failures. Runaway jobs and bad aliases list records while declining repairs. Dumps is not a native listing: configuration export uses `sacctmgr dump CLUSTER file=PATH` explicitly.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import events, features

runner = CliRunner()
queries = {
    "problems": ["sacctmgr", "--", "list", "problem"],
    "licenses": ["scontrol", "--", "show", "licenses"],
    "tres": ["sacctmgr", "--", "list", "tres"],
    "transactions": ["sacctmgr", "--", "list", "transaction"],
}
with patch.object(features, "supports", return_value=True):
    for resource, argv in queries.items():
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "native report\n", "")) as native:
            result = runner.invoke(main, ["get", resource])
            assert result.exit_code == 0 and result.output == "native report\n"
            assert native.call_args.args[0] == argv
            print(resource + ": " + " ".join(argv))
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "No runaway jobs\n", "")) as native:
        result = runner.invoke(main, ["get", "bad"])
        assert result.exit_code == 0
        assert native.call_args.kwargs["input"] == "n\n"
        print("bad: runaway-job listing, repair declined")
    with patch("subprocess.run") as native:
        result = runner.invoke(main, ["--dry-run", "get", "runawayjobs"])
        assert result.exit_code == 0
        native.assert_not_called()
        print(result.output.strip())
        result = runner.invoke(main, ["get", "dumps"])
        assert result.exit_code == 2 and "sacctmgr dump CLUSTER file=PATH" in result.output
        native.assert_not_called()
        print("dumps: explicit export required; no native call")
    with tempfile.TemporaryDirectory() as directory:
        error = subprocess.CalledProcessError(1, "sacctmgr", stderr="RC:2002 Permission denied")
        with patch.object(events, "EVENTS_JSON_CACHE_FILE", str(Path(directory) / "events.json")), patch.object(events.Event, "_fetch_events", side_effect=error):
            result = runner.invoke(main, ["get", "events"])
            assert result.exit_code == 1 and "RC:2002 Permission denied" in result.output
            print("events: exit 1, native permission diagnostic preserved")
PYCODE
```

```output
problems: sacctmgr -- list problem
licenses: scontrol -- show licenses
tres: sacctmgr -- list tres
transactions: sacctmgr -- list transaction
bad: runaway-job listing, repair declined
DRY RUN: sacctmgr -- show runawayjobs
dumps: explicit export required; no native call
events: exit 1, native permission diagnostic preserved
```
