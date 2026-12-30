"""Write completions only advertise resources with a write route."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main


@pytest.mark.parametrize(
    "alias,verb",
    [("add", "create"), ("modify", "update"), ("del", "delete")],
)
def test_write_resource_completion(alias, verb, complete, monkeypatch):
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    prefix = ["--yes", "-i", alias]
    expected = {
        "accounts",
        "associations",
        "coordinators",
        "nodes",
        "partitions",
        "qos",
        "reservations",
        "users",
    }
    if verb != "create":
        expected.add("jobs")
    if verb == "update":
        expected.remove("coordinators")
        expected.add("tres")
    assert complete(*prefix, "") == expected
    assert not complete(*prefix, "event")
    assert not complete(*prefix, "events", "")
    assert not complete(*prefix, "lic")

    (resource,) = complete(*prefix, "part")
    assert resource == "partitions"
    assignments = ["state=UP"] if verb != "delete" else []
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as native:
        result = CliRunner().invoke(main, [*prefix, resource, "gpu", *assignments])
    assert result.exit_code == 0, result.output
    native.assert_called_once_with(
        ["scontrol", verb, "partitionname=gpu", *assignments],
        capture_output=True,
        text=True,
        check=True,
    )
