"""Regression cases for audit findings 1–3 and 5; all native calls are mocked."""

import subprocess
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features, job_filter, node_filter


@pytest.mark.parametrize("empty", ["", None])
@pytest.mark.parametrize("reverse", [False, True])
def test_empty_node_filter_is_an_empty_intersection(empty, reverse):
    filters = ["partition=gpu", "state=idle"]
    if reverse:
        filters.reverse()
    with patch.object(
        node_filter,
        "resolve_node_filter",
        side_effect=lambda value, verbose=False: (
            "n1,n2" if value == "partition=gpu" else empty
        ),
    ):
        assert node_filter.resolve_node_filters(filters)[0] == set()


def test_empty_node_intersection_never_drains():
    with (
        patch.object(node_filter, "resolve_node_filter", side_effect=["n1,n2", ""]),
        patch("subprocess.run") as native,
    ):
        result = CliRunner().invoke(
            main, ["drain", "partition=gpu", "state=idle", "reason=maintenance"]
        )
    assert "Drained node" not in result.output
    native.assert_not_called()


@pytest.mark.parametrize("prefix", [["partition=gpu"], ["user=alice"], ["1", "2"]])
def test_cancellation_exclusions_disable_unrestricted_user_cancellation(prefix):
    def native(argv, **kwargs):
        if argv[0] == "squeue":
            output = "2\n" if "admin" in argv else "1\n2\n"
        else:
            output = ""
        return subprocess.CompletedProcess(argv, 0, output, "")

    with patch("subprocess.run", side_effect=native) as run:
        result = CliRunner().invoke(
            main, ["delete", "jobs", *prefix, "not:user=admin", "--yes"]
        )
    assert result.exit_code == 0, result.output
    assert [
        call.args[0] for call in run.call_args_list if call.args[0][0] == "scancel"
    ] == [["scancel", "1"]]


def test_empty_successful_job_exclusion_keeps_explicit_targets():
    with patch.object(job_filter, "resolve_job_filter", return_value=[]):
        assert job_filter.resolve_job_ids(["1", "not:user=admin"]) == (["1"], [])


@pytest.mark.parametrize(
    "arguments",
    [
        ["hold", "1", "2", "not:user=admin"],
        ["delete", "jobs", "1", "2", "not:user=admin", "--yes"],
        ["drain", "n1", "not:user=admin", "reason=maintenance"],
        ["reboot", "n1", "not:reservation=maint"],
    ],
)
def test_failed_exclusion_query_aborts_before_any_write(arguments):
    with patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(
            1, "query", stderr="controller unavailable"
        ),
    ) as native:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code != 0
    assert "controller unavailable" in result.output
    native.assert_called_once()
    assert native.call_args.args[0][0] != "scancel"


@pytest.mark.parametrize(
    "arguments",
    [
        ["hold", "1", "not:jobname=["],
        ["drain", "n1", "not:drainreason=[", "reason=maintenance"],
    ],
)
def test_invalid_exclusion_regex_never_mutates(arguments):
    def native(argv, **kwargs):
        return subprocess.CompletedProcess(
            argv, 0, '{"nodes":[]}' if "--json" in argv else "", ""
        )

    with patch("subprocess.run", side_effect=native) as run:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code != 0
    assert all(call.args[0][1] not in {"hold", "update"} for call in run.call_args_list)


@pytest.mark.parametrize(
    "arguments",
    [
        ["update", "nodes", "n1", "state=drain"],
        ["update", "partitions", "gpu", "state=down"],
        ["update", "users", "alice", "defaultaccount=science"],
        ["update", "accounts", "science", "description=test"],
        ["update", "qos", "normal", "priority=2"],
        ["update", "reservations", "maint", "duration=1:00:00"],
        ["delete", "jobs", "42", "--yes"],
        ["hold", "42"],
        ["release", "42"],
        ["requeue", "42"],
        ["suspend", "42"],
        ["reconfigure"],
        ["drain", "n1", "reason=maintenance"],
    ],
)
def test_native_write_failure_is_nonzero(arguments):
    with patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(
            1, "slurm", stderr="Permission denied"
        ),
    ) as native:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code != 0
    assert "Permission denied" in result.output
    native.assert_called_once()


@pytest.mark.parametrize(
    "argv",
    [
        ["scontrol", "update", "NodeName=n1", "state=drain"],
        [
            "sacctmgr",
            "-i",
            "modify",
            "user",
            "where",
            "name=alice",
            "set",
            "defaultaccount=science",
        ],
        ["scancel", "42"],
    ],
)
def test_native_write_execution_error_is_readable(argv):
    with (
        patch("subprocess.run", side_effect=FileNotFoundError()),
        pytest.raises(click.ClickException, match="not found"),
    ):
        features.run_slurm(argv, check=True)


def test_read_failure_still_allows_existing_fallback_handlers():
    with (
        patch(
            "subprocess.run", side_effect=subprocess.CalledProcessError(1, "sacctmgr")
        ),
        pytest.raises(subprocess.CalledProcessError),
    ):
        features.run_slurm(["sacctmgr", "show", "accounts", "--json"], check=True)
