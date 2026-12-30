"""Inspect previews mirror the commands passed to the Slurm subprocess."""

import inspect
import shlex
import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main


@pytest.mark.parametrize(
    "args",
    [
        ["delete", "accounts", "research"],
        ["delete", "associations", "user=alice", "account=research"],
        ["delete", "coordinators", "user=alice", "account=research"],
        ["delete", "jobs", "41", "42", "user=alice"],
        ["delete", "nodes", "n1"],
        ["delete", "partitions", "debug", "batch"],
        ["delete", "qos", "testonly"],
        ["delete", "reservations", "maint"],
        ["delete", "users", "alice"],
        ["update", "accounts", "research", "description=Cluster research"],
        ["update", "associations", "user=alice", "set", "shares=2"],
        ["update", "jobs", "41", "priority=5"],
        ["update", "nodes", "n1", "state=DRAIN", "reason=planned outage"],
        ["update", "partitions", "debug", "state=UP"],
        ["update", "qos", "normal", "priority=5"],
        ["update", "reservations", "maint", "duration=60"],
        ["update", "users", "alice", "defaultaccount=research"],
        ["assoc_mgr", "users=alice"],
        ["batch-script", "41"],
        ["bbstat"],
        ["burstbuffer"],
        ["cancel-reboot", "n1"],
        ["daemons"],
        ["drain", "n1", "reason=planned outage"],
        ["drainedtres"],
        ["dwstat"],
        ["getent"],
        ["hold", "41"],
        ["listjobs"],
        ["liststeps"],
        ["load", "{file}"],
        ["ping"],
        ["reboot", "n1"],
        ["reconfigure"],
        ["release", "41"],
        ["requeue", "41"],
        ["sacct"],
        ["sbatch", "{file}"],
        ["schedloglevel", "1"],
        ["sdf", "+Backfill"],
        ["setdebug", "info"],
        ["setdebugflags", "+Backfill"],
        ["suspend", "41"],
        ["swait", "41"],
        ["takeover"],
        ["tasknode", "41.0", "task=0"],
        ["token"],
        ["top", "41"],
        ["topoconf"],
        ["topology"],
        ["undrain", "n1"],
        ["version"],
        ["write-config"],
    ],
)
def test_inspect_dry_run_matches_native_calls(args, tmp_path):
    path = tmp_path / "slurm settings.conf"
    path.write_text("")
    args = [arg.format(file=path) for arg in args]
    runner = CliRunner()
    with patch(
        "subprocess.run",
        side_effect=lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, "", ""),
    ) as native:
        live = runner.invoke(main, ["--yes", *args])
        assert live.exit_code == 0, live.output or live.exception
        expected = [
            f"Slurm: {shlex.join(call.args[0])}" for call in native.call_args_list
        ]
        assert expected, live.output
        native.reset_mock()
        preview = runner.invoke(main, ["-i", "--dry-run", *args])
    native.assert_not_called()
    assert preview.exit_code == 0, preview.output or preview.exception
    assert [
        line for line in preview.output.splitlines() if line.startswith("Slurm: ")
    ] == expected


@pytest.mark.parametrize(
    "args",
    [["autocomplete"], ["help", "show"], ["resources"], ["skill"], ["_cache-dir"]],
)
@pytest.mark.parametrize("flags", [["-i"], ["-i", "--dry-run"]])
def test_local_inspect_keeps_normal_stdout_and_reports_no_native_command(args, flags):
    parameters = inspect.signature(CliRunner).parameters
    runner = CliRunner(**({"mix_stderr": False} if "mix_stderr" in parameters else {}))
    with patch("subprocess.run") as native:
        normal = runner.invoke(main, args)
        preview = runner.invoke(main, [*flags, *args])
    native.assert_not_called()
    assert normal.exit_code == preview.exit_code == 0
    assert preview.stdout == normal.stdout
    assert preview.stderr == "Slurm: no native command to run\n"


def test_delete_without_a_target_does_not_preview_a_delete():
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["-i", "--dry-run", "delete", "partitions"])
    native.assert_not_called()
    assert result.exit_code == 2
    assert "Specify at least one name" in result.output
    assert "Slurm:" not in result.output


def test_filtered_job_delete_previews_cancellation_after_read_only_lookup():
    lookup = ["squeue", "-u", "alice", "-h", "-o", "%i"]
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess(lookup, 0, "42\n", ""),
    ) as native:
        result = CliRunner().invoke(
            main, ["-i", "--dry-run", "delete", "jobs", "41", "42", "not:user=alice"]
        )
    assert [call.args[0] for call in native.call_args_list] == [lookup]
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "Slurm: squeue -u alice -h -o %i",
        "Slurm: scancel 41",
    ]
