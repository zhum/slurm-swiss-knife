# Guarded read commands and explicit configuration-edit errors

*2026-12-30T01:43:13Z by Showboat 0.6.1*
<!-- showboat-id: b8fbdada-3b44-4962-96a3-fff084442419 -->

`slurm-cli topology`, `burstbuffer`, `daemons`, and `dwstat` execute their corresponding `scontrol show ...` queries. Their previews use the same command paths and saved capability checks. Native query output keeps its indentation and literal brackets; command failures produce nonzero exits.

`slurm-cli update config ...` cannot apply configuration settings and now fails explicitly, including with `--dry-run`. Edit the configuration through your site's configuration management, then run `slurm-cli reconfigure` to reload it.

The example runs from the repository root. It parses synthetic help with the real capability parser and mocks all native execution; no cluster is contacted.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

help_text = """scontrol [<OPTION>] [<COMMAND>]
    Valid <OPTION> values are:
     -h, --help  Show help
    Valid <COMMAND> values are:
     show <ENTITY>  Display state
     reconfigure    Reload configuration

  <ENTITY> may be "topology", "burstbuffer", "daemons", "dwstat", "config"
"""
commands, options = features._parse_help("scontrol", help_text)
report = {"tools": {"scontrol": {"status": "ok", "commands": commands,
    "options": options, "checks": {}, "json": {}}}}
runner = CliRunner()
with patch.object(features, "get_features", return_value=report):
    for command in ("topology", "burstbuffer", "daemons", "dwstat"):
        argv = ["scontrol", "show", command]
        output = "  Name=[literal]\n    indentation preserved\n"
        with patch("subprocess.run", return_value=subprocess.CompletedProcess(argv, 0, output, "")) as native:
            result = runner.invoke(main, [command])
            assert result.exit_code == 0 and result.output == output, result.output
            native.assert_called_once_with(argv, capture_output=True, text=True, check=True)
        with patch("subprocess.run") as native:
            preview = runner.invoke(main, [command, "--dry-run"])
            assert preview.exit_code == 0 and " ".join(argv) in preview.output
            native.assert_not_called()
        print("Query and preview:", " ".join(argv))

    with patch("subprocess.run") as native:
        for options in ([], ["--dry-run"]):
            result = runner.invoke(main, ["update", "config", "SchedulerType", "sched/backfill", *options])
            assert result.exit_code == 1 and "not supported" in result.output
            assert "slurm-cli reconfigure" in result.output
        native.assert_not_called()
        print("Configuration edits and previews: rejected without native execution")

    argv = ["scontrol", "reconfigure"]
    with patch("subprocess.run", return_value=subprocess.CompletedProcess(argv, 0, "", "")) as native:
        result = runner.invoke(main, ["reconfigure"])
        assert result.exit_code == 0, result.output
        assert native.call_args.args[0] == argv
        print("Explicit reload:", " ".join(argv))
PYCODE
```

```output
Query and preview: scontrol show topology
Query and preview: scontrol show burstbuffer
Query and preview: scontrol show daemons
Query and preview: scontrol show dwstat
Configuration edits and previews: rejected without native execution
Explicit reload: scontrol reconfigure
```
