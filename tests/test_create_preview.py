"""Create previews use the same arguments as the native write."""

import shlex
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main


@pytest.mark.parametrize(
    "args",
    [
        ["qos", "testonly", "grpwall=1000"],
        ["accounts", "research", "description=Cluster research"],
        ["associations", "user=alice", "account=research"],
        ["coordinators", "name=alice", "account=research"],
        ["nodes", "n1", "state=future", "cpus=4"],
        ["partitions", "debug", "nodes=n1"],
        ["reservations", "maint", "starttime=now", "duration=60", "nodes=n1"],
        ["users", "name=alice", "account=research"],
    ],
)
def test_create_preview_matches_native_write(args):
    runner = CliRunner()
    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        live = runner.invoke(main, ["-i", "create", *args])
        assert live.exit_code == 0, live.output or live.exception
        native.assert_called_once()
        expected = f"Slurm: {shlex.join(native.call_args.args[0])}\n"
        native.reset_mock()
        preview = runner.invoke(main, ["-i", "--dry-run", "create", *args])
    native.assert_not_called()
    assert preview.exit_code == 0, preview.output or preview.exception
    assert preview.output == expected
    if args[0] == "qos":
        assert expected == "Slurm: sacctmgr create qos testonly grpwall=1000\n"


def test_create_user_preview_skips_confirmation():
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["-i", "add", "--dry-run", "user", "alice"])
    native.assert_not_called()
    assert result.exit_code == 0, result.output
    assert result.output == "Slurm: sacctmgr create user alice\n"


def test_create_preview_uses_native_validation():
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(
            main, ["-i", "--dry-run", "create", "nodes", "n1", "state=down"]
        )
    native.assert_not_called()
    assert "Invalid state" in result.output
    assert "Slurm: " not in result.output
