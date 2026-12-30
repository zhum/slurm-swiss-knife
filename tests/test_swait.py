"""Native swait selection, streaming, exit status, and legacy guards."""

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
            "swait": {
                "status": "ok",
                "commands": [],
                "options": ["--follow", "--timeout", "--quiet", "--verbose"],
                "checks": {},
                "json": {},
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    monkeypatch.setattr(
        features, "supports", lambda argv: features._supports(report, argv)
    )
    return report


@pytest.mark.parametrize(
    "target",
    [None, "42", "42_3", "s4SNKN57XZTE00", "42.0", "42_3.1", "s4SNKN57XZTE00.2"],
)
def test_native_targets_and_environment_are_preserved(target, monkeypatch):
    monkeypatch.setenv("SLURM_JOB_ID", "42")
    monkeypatch.setenv("SLURM_JOB_SLUID", "s4SNKN57XZTE00")
    arguments = [target] if target else []
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(main, ["swait", *arguments])
    assert result.exit_code == 0, result.output
    # Inherited stdout/stderr stream completions immediately; native env selection.
    run.assert_called_once_with(["swait", *arguments], check=False)


def test_follow_and_native_options():
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(
            main, ["swait", "42", "--follow", "--timeout", "5", "-vv"]
        )
    assert result.exit_code == 0, result.output
    run.assert_called_once_with(
        ["swait", "--follow", "--timeout=5", "--verbose", "--verbose", "42"],
        check=False,
    )


@pytest.mark.parametrize("code", [0, 1, 2, 3, -15])
def test_native_exit_status(code):
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], code)):
        result = CliRunner().invoke(main, ["swait", "42.0"])
    assert result.exit_code == (code if code >= 0 else 128 - code)


@pytest.mark.parametrize(
    "arguments",
    [
        ["swait", "42", "--follow", "--quiet", "--dry-run"],
        ["--dry-run", "swait", "42", "--follow", "--quiet"],
    ],
)
def test_dry_run(arguments):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code == 0, result.output
    assert "DRY RUN: swait --follow --quiet 42" in result.output
    run.assert_not_called()


@pytest.mark.parametrize(
    "arguments",
    [
        ["42.0", "--follow"],
        ["42", "43"],
        ["42", "--timeout=-1"],
        ["42", "--timeout=1.5"],
        ["42", "--quiet", "-v"],
        ["42.batch"],
        ["42.extern"],
        ["42.interactive"],
        ["42+1"],
        ["42_[1-3]"],
        ["42_1,2"],
        ["42.1+2"],
        ["42;touch /tmp/no"],
    ],
)
def test_invalid_selectors_and_conflicts_do_not_launch(arguments):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["swait", *arguments])
    assert result.exit_code != 0
    run.assert_not_called()


def test_old_client_retains_whole_job_wait(slurm_features):
    slurm_features["tools"]["swait"]["options"].remove("--follow")
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(main, ["swait", "42"])
    assert result.exit_code == 0, result.output
    run.assert_called_once_with(["swait", "42"], check=False)
    with patch("subprocess.run") as run:
        for arguments in (["42.0"], ["42", "--follow"], ["42.0", "--dry-run"]):
            result = CliRunner().invoke(main, ["swait", *arguments])
            assert result.exit_code != 0
            assert "recheck-features" in result.output
        with pytest.raises(features.UnsupportedFeature):
            features.run_slurm(["swait", "42.0"])
    run.assert_not_called()


def test_missing_swait_is_hidden_and_blocked(slurm_features):
    slurm_features["tools"]["swait"]["status"] = "not_installed"
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["--help"])
        assert "swait" not in result.output
        result = CliRunner().invoke(main, ["swait", "42", "--dry-run"])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
    run.assert_not_called()


def test_missing_executable_is_reported():
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        result = CliRunner().invoke(main, ["swait", "42"])
    assert result.exit_code != 0
    assert "swait not found" in result.output


@pytest.mark.parametrize("legacy", [False, True], ids=["current", "legacy"])
def test_completion_filters_unsupported_options(
    legacy, slurm_features, complete, monkeypatch
):
    if legacy:
        slurm_features["tools"]["swait"]["options"].remove("--follow")
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    args = ["-i", "swa", "42"]
    (timeout,) = complete(*args, "--time")
    assert timeout == "--timeout"
    candidates = complete(*args, "--fol")
    assert candidates == (set() if legacy else {"--follow"})
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as native:
        result = CliRunner().invoke(main, [*args, timeout, "5", *sorted(candidates)])
    assert result.exit_code == 0, result.output
    native.assert_called_once_with(
        ["swait", *([] if legacy else ["--follow"]), "--timeout=5", "42"],
        check=False,
    )
    if legacy:
        with patch("subprocess.run") as native:
            result = CliRunner().invoke(main, [*args, "--follow"])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        native.assert_not_called()


def test_help_and_prefix():
    result = CliRunner().invoke(main, ["swait", "--help"])
    assert result.exit_code == 0, result.output
    assert "JOB_STEP" in result.output
    assert "--follow" in result.output
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(main, ["swa", "42.0"])
    assert result.exit_code == 0, result.output
    run.assert_called_once_with(["swait", "42.0"], check=False)
