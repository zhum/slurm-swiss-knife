"""Accounting stats must reach sacctmgr and preserve native failures."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features


@pytest.mark.parametrize("command", ["get", "show"])
@pytest.mark.parametrize("resource", ["stats", "stat"])
def test_stats_dispatches_to_native_accounting_query(command, resource):
    output = "  DBD statistics\nRPCs processed: 42\n"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, "")
    ) as native:
        result = CliRunner().invoke(main, [command, resource])
    assert result.exit_code == 0, result.output
    assert result.output == output
    native.assert_called_once_with(
        ["sacctmgr", "--", "list", "stats"], capture_output=True, text=True, check=True
    )


def test_stats_preserves_permission_error_and_exits_nonzero():
    diagnostic = (
        "sacctmgr: RC:2002 Your user doesn't have privilege to perform this action"
    )
    error = subprocess.CalledProcessError(1, "sacctmgr", stderr=diagnostic)
    with patch("subprocess.run", side_effect=error):
        result = CliRunner().invoke(main, ["get", "stats"])
    assert result.exit_code == 1
    assert diagnostic in result.output
    assert "Resource 'stats' not found" not in result.output


def test_stats_reports_missing_native_client():
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        result = CliRunner().invoke(main, ["get", "stats"])
    assert result.exit_code == 1
    assert "sacctmgr not found" in result.output


def test_stats_can_be_previewed_without_running_native_query():
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["--dry-run", "get", "stats"])
    assert result.exit_code == 0, result.output
    assert "DRY RUN: sacctmgr -- list stats" in result.output
    native.assert_not_called()


def test_unsupported_stats_stops_before_native_query():
    with patch.object(features, "supports", return_value=False), patch(
        "subprocess.run"
    ) as native:
        result = CliRunner().invoke(main, ["get", "stats"])
    assert result.exit_code != 0
    assert "unsupported" in result.output
    native.assert_not_called()


def test_stats_help_describes_accounting_statistics():
    result = CliRunner().invoke(main, ["help", "show", "stats"])
    assert result.exit_code == 0
    assert "accounting" in result.output.lower()
    assert "slurm-cli show stats" in result.output
