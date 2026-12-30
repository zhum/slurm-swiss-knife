"""Exercise shipped mock clients through real capability collection."""

import os
import subprocess
import sys
from pathlib import Path


def test_mock_clients_work_with_saved_capability_checks(tmp_path):
    root = Path(__file__).resolve().parents[1]
    code = """
import json
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report = features.get_features(refresh=True)
for tool in ("scontrol", "sacctmgr", "squeue", "sinfo", "scancel"):
    info = report["tools"][tool]
    assert info["status"] == "ok", (tool, info)
    assert info["version"] == "23.11.4", (tool, info)
assert features.supports(["scontrol", "show", "nodes", "--json"])
assert features.supports(["sacctmgr", "show", "users", "--json"])
assert not features.supports(["squeue", "--only-job-state"])
runner = CliRunner()
for args in (["show", "nodes", "--json"], ["show", "users", "--json"]):
    result = runner.invoke(main, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)
result = runner.invoke(main, ["hold", "1", "--dry-run"])
assert result.exit_code == 0 and "scontrol hold 1" in result.output, result.output
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": f"{root / 'mocks'}:{os.environ['PATH']}",
            "PYTHONPATH": str(root / "src"),
            "XDG_CACHE_HOME": str(tmp_path),
            "SLURM_CLI_DRYRUN": "n",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
