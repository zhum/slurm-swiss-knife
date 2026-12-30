import click

"""Partition mutations execute scontrol; previews never execute it."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.partitions import Partition


@pytest.fixture(autouse=True)
def exclusive_client(monkeypatch):
    monkeypatch.setattr(
        features,
        "get_features",
        lambda: {"tools": {"scontrol": {"version": "26.11.1"}}},
    )


@pytest.mark.parametrize("action", ["create", "update"])
def test_partition_write_executes_native_command(action):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        getattr(Partition, action)(
            "gpu",
            nodes="node[01-04]",
            state="UP",
            exclusive="user",
        )
    run.assert_called_once_with(
        [
            "scontrol",
            action,
            "partitionname=gpu",
            "nodes=node[01-04]",
            "state=UP",
            "exclusive=user",
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def test_partition_update_preserves_each_assignment():
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        Partition.update(
            "gpu",
            state="UP",
            jobdefaults="DefCpuPerGPU=2,DefMemPerGPU=4096",
            **{"nodes+": "node[05-08]", "nodes-": "node01"},
        )
    assert run.call_args.args[0] == [
        "scontrol",
        "update",
        "partitionname=gpu",
        "state=UP",
        "jobdefaults=DefCpuPerGPU=2,DefMemPerGPU=4096",
        "nodes+=node[05-08]",
        "nodes-=node01",
    ]


@pytest.mark.parametrize("action", ["create", "update"])
def test_partition_api_dry_run(action, capsys):
    with patch("subprocess.run") as run:
        getattr(Partition, action)("gpu", dry_run=True, state="UP", exclusive="node")
    assert (
        f"DRY RUN: scontrol {action} partitionname=gpu state=UP exclusive=node"
        in capsys.readouterr().out
    )
    run.assert_not_called()


@pytest.mark.parametrize("action", ["create", "update"])
@pytest.mark.parametrize("mode", ["none", "local", "global", "env", "override"])
def test_partition_cli_execution_and_dry_run(action, mode, monkeypatch):
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    args = [action, "partitions", "gpu", "state=UP", "exclusive=user"]
    if mode == "local":
        args.append("--dry-run")
    elif mode == "global":
        args.insert(0, "--dry-run")
    elif mode in {"env", "override"}:
        monkeypatch.setenv("SLURM_CLI_DRYRUN", "y")
        if mode == "override":
            args.insert(0, "--no-dry-run")
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    if mode in {"none", "override"}:
        run.assert_called_once()
        assert run.call_args.args[0] == [
            "scontrol",
            action,
            "partitionname=gpu",
            "state=UP",
            "exclusive=user",
        ]
    else:
        run.assert_not_called()
        assert "DRY RUN" in result.output


@pytest.mark.parametrize("operation", ["nodes+", "nodes-"])
def test_partition_create_rejects_partial_requests(operation, capsys):
    with patch("subprocess.run") as run:
        Partition.create("gpu", state="UP", **{operation: "node01"})
    assert "not supported" in capsys.readouterr().out
    run.assert_not_called()


@pytest.mark.parametrize("action", ["create", "update"])
def test_partition_invalid_argument_blocks_write(action):
    with patch("subprocess.run") as run, pytest.raises(click.BadParameter):
        getattr(Partition, action)("gpu", state="UP", exclusive="invalid")
    run.assert_not_called()


@pytest.mark.parametrize("action", ["create", "update"])
def test_partition_capability_guard_is_not_bypassed(action, monkeypatch):
    monkeypatch.setattr(features, "supports", lambda argv: False)
    with patch("subprocess.run") as run, pytest.raises(features.UnsupportedFeature):
        getattr(Partition, action)("gpu", state="UP")
    run.assert_not_called()


@pytest.mark.parametrize("action", ["create", "update"])
def test_partition_write_failure_is_reported(action, capsys):
    failure = subprocess.CalledProcessError(1, "scontrol", stderr="Permission denied")
    with (
        patch("subprocess.run", side_effect=failure),
        pytest.raises(click.ClickException) as error,
    ):
        getattr(Partition, action)("gpu", verbose=True, state="UP")
    output = capsys.readouterr().out
    assert "Permission denied" in str(error.value)
    assert "successfully" not in output
