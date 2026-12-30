"""Local task-to-node queries and capability gating."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    report = {
        "tools": {
            "scontrol": {
                "status": "ok",
                "commands": ["tasknode"],
                "options": [],
                "json": {},
                "checks": {},
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    return report


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["42"],
        ["42.0"],
        ["s1234567890.0"],
        ["42.0", "task=0"],
        ["task=3"],
    ],
)
def test_tasknode_forwards_arguments_and_native_output(arguments):
    output = "StepId=42.0\nTaskId=0 Node=n[1]\n"
    with patch("subprocess.run") as run:
        run.return_value.stdout = output
        result = CliRunner().invoke(main, ["tasknode", *arguments])
    assert result.exit_code == 0, result.output
    assert result.output == output
    run.assert_called_once_with(
        ["scontrol", "tasknode", *arguments],
        capture_output=True,
        text=True,
        check=True,
    )


def test_tasknode_leaves_environment_selection_to_slurm(monkeypatch):
    monkeypatch.setenv("SLURM_JOB_SLUID", "s1234567890")
    monkeypatch.setenv("SLURM_JOB_ID", "42")
    monkeypatch.setenv("SLURM_STEP_ID", "0")
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(main, ["tasknode"])
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == ["scontrol", "tasknode"]
    assert "env" not in run.call_args.kwargs


@pytest.mark.parametrize(
    "arguments",
    [
        ["tasknode", "42.0", "task=0", "--dry-run"],
        ["--dry-run", "tasknode", "42.0", "task=0"],
    ],
)
def test_tasknode_dry_run(arguments):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code == 0, result.output
    assert "DRY RUN: scontrol tasknode 42.0 task=0" in result.output
    run.assert_not_called()


@pytest.mark.parametrize(
    "arguments",
    [
        ["42", "43"],
        ["42", "task=-1"],
        ["42", "task=x"],
        ["task="],
        ["task=0", "task=1"],
        ["42", "task=0", "extra"],
    ],
)
def test_tasknode_rejects_invalid_selectors(arguments):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["tasknode", *arguments])
    assert result.exit_code != 0
    run.assert_not_called()


@pytest.mark.parametrize(
    "error, message",
    [
        (
            subprocess.CalledProcessError(1, "scontrol", stderr="Permission denied"),
            "Permission denied",
        ),
        (FileNotFoundError(), "scontrol not found"),
    ],
)
def test_tasknode_reports_upstream_errors(error, message):
    with patch("subprocess.run", side_effect=error):
        result = CliRunner().invoke(main, ["tasknode", "42.0"])
    assert result.exit_code != 0
    assert message in result.output


def test_tasknode_help_prefix_and_verbose():
    result = CliRunner().invoke(main, ["tasknode", "--help"])
    assert result.exit_code == 0
    assert "JOB_STEP" in result.output
    assert "local" in result.output.lower()
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(main, ["taskn", "42.0", "-v"])
    assert result.exit_code == 0, result.output
    assert "Running: scontrol tasknode 42.0" in result.output
    assert run.call_args.args[0] == ["scontrol", "tasknode", "42.0"]


def test_tasknode_unsupported_is_hidden_and_blocked(slurm_features):
    slurm_features["tools"]["scontrol"]["commands"].clear()
    with patch("subprocess.run") as run:
        help_result = CliRunner().invoke(main, ["--help"])
        completion = CliRunner().invoke(main, ["autocomplete"])
        result = CliRunner().invoke(main, ["tasknode", "--dry-run"])
    assert "tasknode" not in help_result.output
    assert '"tasknode")' not in completion.output
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    run.assert_not_called()


def test_audit_maps_tasknode():
    from utils.audit_slurm import project_coverage

    report = project_coverage(
        {"commands": {"status": "ok", "paths": ["tasknode"]}, "probes": {}}, {}
    )
    assert report["commands_without_mapped_wrapper"] == []


def test_tasknode_preserves_takeover_prefix():
    from slurm_cli.cli import resolve_command_alias

    assert resolve_command_alias("ta") == "takeover"
    assert resolve_command_alias("task") == "tasknode"


@pytest.mark.parametrize("supported", [False, True], ids=["legacy", "current"])
def test_tasknode_top_level_completion(
    slurm_features, supported, complete, monkeypatch
):
    if not supported:
        slurm_features["tools"]["scontrol"]["commands"].clear()
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    candidates = complete("-i", "taskn")
    if not supported:
        assert "tasknode" not in candidates
        with patch("subprocess.run") as native:
            result = CliRunner().invoke(main, ["-i", "tasknode", "42.0", "task=3"])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        native.assert_not_called()
        return

    (command,) = candidates
    assert command == "tasknode"
    args = ["-i", command, "42.0"]
    choices = complete(*args, "")
    assert "--dry-run" in choices
    assert "partitions" not in choices
    (selector,) = complete(*args, "tas")
    assert selector == "task="
    output = "StepId=42.0\nTaskId=3 Node=n1\n"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, "")
    ) as native:
        result = CliRunner().invoke(main, [*args, selector + "3"])
    assert result.exit_code == 0, result.output
    assert result.stdout == output
    native.assert_called_once_with(
        ["scontrol", "tasknode", "42.0", "task=3"],
        capture_output=True,
        text=True,
        check=True,
    )
