"""Bulk controls should launch once unless the OS rejects the argument size."""

import errno
import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main

CONTROLS = (
    ["hold"],
    ["hold", "--user"],
    ["release"],
    ["requeue"],
    ["suspend"],
    ["top"],
)


@pytest.mark.parametrize("command", CONTROLS)
def test_thousand_jobs_use_one_native_call(command):
    jobs = {str(job) for job in range(1, 1001)}
    with (
        patch("slurm_cli.cli.resolve_job_filters", return_value=(jobs, [])),
        patch("subprocess.run") as native,
    ):
        native.return_value.stdout = ""
        result = CliRunner().invoke(main, [*command, "partition=gpu"])
    assert result.exit_code == 0, result.output
    native.assert_called_once()
    argv = native.call_args.args[0]
    assert argv[:2] == ["scontrol", "uhold" if "--user" in command else command[0]]
    assert set(argv[-1].split(",")) == jobs


@pytest.mark.parametrize("command", CONTROLS)
def test_batched_control_keeps_exclusions(command):
    def native(argv, **kwargs):
        stdout = "2\n" if argv[0] == "squeue" else ""
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    with patch("subprocess.run", side_effect=native) as run:
        result = CliRunner().invoke(main, [*command, "1", "2", "3", "not:user=admin"])
    assert result.exit_code == 0, result.output
    writes = [c.args[0] for c in run.call_args_list if c.args[0][0] == "scontrol"]
    assert len(writes) == 1
    assert set(writes[0][-1].split(",")) == {"1", "3"}


@pytest.mark.parametrize("command", CONTROLS)
def test_dry_run_previews_one_batch_without_writing(command):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, [*command, "1", "2", "3", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert result.output.count("DRY RUN") == 1
    assert "1,2,3" in result.output
    native.assert_not_called()


@pytest.mark.parametrize("command", CONTROLS)
def test_oversized_list_splits_without_losing_targets(command):
    executed = []

    def native(argv, **kwargs):
        if len(argv[-1]) > 5:
            raise OSError(errno.E2BIG, "Argument list too long")
        executed.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    with patch("subprocess.run", side_effect=native):
        result = CliRunner().invoke(main, [*command, "1", "2", "3", "4", "5", "6"])
    assert result.exit_code == 0, result.output
    assert [argv[-1] for argv in executed] == ["1,2,3", "4,5,6"]


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(1, "scontrol", stderr="Permission denied"),
        OSError(errno.EACCES, "Permission denied"),
    ],
)
def test_failures_do_not_retry_individual_jobs_or_report_success(error):
    with patch("subprocess.run", side_effect=error) as native:
        result = CliRunner().invoke(main, ["hold", "1", "2"])
    assert result.exit_code != 0
    assert "Permission denied" in result.output
    assert "Held job(s)" not in result.output
    native.assert_called_once()


def test_size_failure_for_single_job_stops_without_recursion():
    with patch(
        "subprocess.run", side_effect=OSError(errno.E2BIG, "Argument list too long")
    ) as native:
        result = CliRunner().invoke(main, ["hold", "1"])
    assert result.exit_code != 0
    native.assert_called_once()


def test_failed_later_batch_stops_remaining_work_and_success_message():
    executed = []

    def native(argv, **kwargs):
        if len(argv[-1]) > 3:
            raise OSError(errno.E2BIG, "Argument list too long")
        executed.append(argv[-1])
        if argv[-1] == "3,4":
            raise subprocess.CalledProcessError(
                1, argv, stderr="controller unavailable"
            )
        return subprocess.CompletedProcess(argv, 0, "", "")

    with patch("subprocess.run", side_effect=native):
        result = CliRunner().invoke(
            main, ["hold", "1", "2", "3", "4", "5", "6", "7", "8"]
        )
    assert result.exit_code != 0
    assert executed == ["1,2", "3,4"]
    assert "Held job(s)" not in result.output
