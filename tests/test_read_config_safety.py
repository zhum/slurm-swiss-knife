"""Audit regressions: native read paths and unsupported configuration editing."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features

REAL_SUPPORTS = features.supports
READS = ("topology", "burstbuffer", "daemons", "dwstat")
HELP = """scontrol [<OPTION>] [<COMMAND>]
    Valid <OPTION> values are:
     -h, --help  Show help
    Valid <COMMAND> values are:
     show <ENTITY>  Display state
     reconfigure    Reload configuration

  <ENTITY> may be "topology", "burstbuffer", "daemons", "dwstat", "config"
"""


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    commands, options = features._parse_help("scontrol", HELP)
    report = {
        "tools": {
            "scontrol": {
                "status": "ok",
                "commands": commands,
                "options": options,
                "checks": {},
                "json": {},
            }
        }
    }
    monkeypatch.setattr(features, "supports", REAL_SUPPORTS)
    monkeypatch.setattr(features, "get_features", lambda: report)
    return report


@pytest.mark.parametrize("command", READS)
def test_read_uses_advertised_show_path_and_preserves_output(command):
    argv = ["scontrol", "show", command]
    output = "  Name=[literal]\n    indentation preserved\n"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess(argv, 0, output, "")
    ) as native:
        result = CliRunner().invoke(main, [command])
    assert result.exit_code == 0, result.output
    assert result.output == output
    native.assert_called_once_with(argv, capture_output=True, text=True, check=True)


@pytest.mark.parametrize("command", READS)
def test_read_preview_uses_guarded_show_path(command):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, [command, "--dry-run"])
    assert result.exit_code == 0, result.output
    assert f"scontrol show {command}" in result.output
    native.assert_not_called()


@pytest.mark.parametrize("command", READS)
def test_unavailable_read_is_blocked_before_execution(command, slurm_features):
    slurm_features["tools"]["scontrol"]["commands"].remove(f"show {command}")
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, [command])
    assert result.exit_code != 0
    native.assert_not_called()


@pytest.mark.parametrize(
    "settings",
    [
        ["SchedulerType", "sched/backfill"],
        ["main", "SchedulerType=sched/backfill", "SchedulerParameters=bf_continue"],
    ],
)
@pytest.mark.parametrize("options", [[], ["--dry-run"]])
def test_config_edit_is_rejected_without_native_calls(settings, options):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["update", "config", *settings, *options])
    assert result.exit_code != 0, result.output
    assert "not supported" in result.output
    assert "slurm-cli reconfigure" in result.output
    assert "successfully" not in result.output
    native.assert_not_called()
