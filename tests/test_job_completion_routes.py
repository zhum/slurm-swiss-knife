"""Follow a completed exclusion through job lookup and the final hold."""

import shutil
import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main


@pytest.mark.parametrize("preview", [False, True])
def test_completed_hold_exclusion_keeps_other_jobs(
    tmp_path, complete, monkeypatch, preview
):
    if not shutil.which("jq"):
        pytest.skip("jq is required for cached completions")
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    (tmp_path / "slurm_cli_users.json").write_text(
        '{"users": [{"name": "alice"}, {"name": "bob"}]}'
    )
    prefix = ["-i", *(["--dry-run"] if preview else []), "hold", "41", "42"]
    assert "not:user=" in complete(*prefix, "not:u")
    (exclusion,) = complete(*prefix, "not:user=a")
    assert exclusion == "not:user=alice"

    lookup = ["squeue", "-u", "alice", "-h", "-o", "%i"]
    hold = ["scontrol", "hold", "41"]
    with patch(
        "subprocess.run",
        side_effect=[
            subprocess.CompletedProcess(lookup, 0, "42\n", ""),
            subprocess.CompletedProcess(hold, 0, "", ""),
        ],
    ) as native:
        result = CliRunner().invoke(main, [*prefix, exclusion])

    assert result.exit_code == 0, result.output
    assert [call.args[0] for call in native.call_args_list] == (
        [lookup] if preview else [lookup, hold]
    )
    if preview:
        assert "Slurm: scontrol hold 41" in result.output
