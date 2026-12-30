"""Regression coverage for audit findings 1–4 and 6; native writes are mocked."""

import io
import json
import subprocess
from contextlib import redirect_stdout
from copy import deepcopy
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils.jobs import Job
from slurm_cli.utils.nodes import Node
from slurm_cli.utils.partitions import Partition
from slurm_cli.utils.reservations import Reservation


@pytest.mark.parametrize(
    "args",
    [
        ["hold", "1", "not:usr=admin"],
        ["hold", "1", "not:user="],
        ["drain", "n1", "not:partition=", "reason=maintenance"],
        ["release", "1", "not:"],
        ["delete", "jobs", "1", "not:usr=admin", "--yes"],
        ["hold", "1", "not:not:user=admin"],
        ["drain", "n1", "not:reservaton=maint", "reason=maintenance"],
        ["reboot", "n1", "not:"],
        ["undrain", "n1", "not:not:user=admin"],
    ],
)
def test_invalid_exclusion_rejected_before_native_calls(args):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, args)
    assert result.exit_code != 0, result.output
    assert "exclusion" in result.output.lower()
    native.assert_not_called()


@pytest.mark.parametrize(
    "reason",
    [
        ["--reason", "maintenance"],
        ["-r", "maintenance"],
        ["reason=maintenance"],
        ["reason="],
    ],
)
@pytest.mark.parametrize("options", [[], ["--user"], ["--dry-run"]])
def test_hold_custom_reasons_are_rejected_without_selecting_or_writing(reason, options):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["hold", "1", *reason, *options])
    assert result.exit_code != 0, result.output
    message = result.output.lower()
    assert "reason" in message or ("no such option" in message and "-r" in message)
    native.assert_not_called()


@pytest.mark.parametrize(
    "setting", ["state=INVALID", "maxnodes=bad", "bogus=1", "maxmempercpu=oops"]
)
def test_rejected_partition_update_is_nonzero(setting):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["update", "partitions", "gpu", setting])
    assert result.exit_code != 0, result.output
    assert "Invalid" in result.output
    native.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [["write-config", "/tmp/unused-export.conf"], ["batch-script", "42"], ["token"]],
)
@pytest.mark.parametrize(
    "failure",
    [
        subprocess.CalledProcessError(1, "scontrol", stderr="Permission denied"),
        FileNotFoundError(),
    ],
)
def test_exports_and_token_native_failures_are_nonzero(args, failure):
    with patch("subprocess.run", side_effect=failure) as native:
        result = CliRunner().invoke(main, args)
    assert result.exit_code != 0, result.output
    assert "Permission denied" in result.output or "not found" in result.output
    assert "successfully" not in result.output
    native.assert_called_once()


@pytest.mark.parametrize(
    "cls,resource",
    [
        (Job, "jobs"),
        (Node, "nodes"),
        (Partition, "partitions"),
        (Reservation, "reservations"),
    ],
)
def test_metadata_templates_preserve_literals_and_template_colors(cls, resource):
    metadata = {
        "label": "[red]",
        "nested": [False, None],
        "end": "[/green]",
        "path": r"\[x]",
    }
    record = {"job_id": 42, "kv": metadata}
    original = deepcopy(record)
    output = io.StringIO()
    with (
        patch.object(Job, "_fetch_jobs", return_value=[record]),
        patch("slurm_cli.utils.utils.console._width", 200),
        redirect_stdout(output),
    ):
        kwargs = {} if cls is Job else {"data": {"record": record}}
        cls.show(**kwargs, profile_str=f"{resource}.template=[green]{{kv}}[/green]")
    assert json.loads(output.getvalue().strip()) == metadata
    assert record == original
