"""Regression coverage for audit findings 6 and 7; no live Slurm writes."""

import subprocess
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils.accounts import Account


@pytest.mark.parametrize(
    "resource,name,argv",
    [
        ("reservations", "maint", ["scontrol", "delete", "reservationname=maint"]),
        (
            "accounts",
            "research",
            ["sacctmgr", "-i", "delete", "account", "where", "name=research"],
        ),
    ],
)
def test_delete_uses_requested_name(resource, name, argv):
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess(
            argv, 0, "Native deletion confirmed", ""
        ),
    ) as native:
        result = CliRunner().invoke(main, ["delete", resource, name, "--yes"])
    assert result.exit_code == 0, result.output
    native.assert_called_once_with(argv, check=True, capture_output=True, text=True)
    assert "Native deletion confirmed" in result.output


@pytest.mark.parametrize("resource", ["accounts", "reservations"])
@pytest.mark.parametrize("options", [["--dry-run"], []])
def test_delete_preview_and_declined_confirmation_never_write(resource, options):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(
            main, ["delete", resource, "research", *options], input="n\n"
        )
    native.assert_not_called()
    assert "DRY RUN" in result.output if options else "cancelled" in result.output


@pytest.mark.parametrize("resource", ["accounts", "reservations"])
def test_native_delete_failure_is_nonzero(resource):
    failure = subprocess.CalledProcessError(1, "delete", stderr="Permission denied")
    with patch("subprocess.run", side_effect=failure) as native:
        result = CliRunner().invoke(main, ["delete", resource, "research", "--yes"])
    assert result.exit_code == 1, result.output
    assert "Permission denied" in result.output
    assert "successfully" not in result.output
    native.assert_called_once()


@pytest.mark.parametrize("name", [None, "", "  "])
def test_account_delete_rejects_missing_name(name):
    with (
        patch("subprocess.run") as native,
        pytest.raises(click.BadParameter, match="account name"),
    ):
        Account.delete(name)
    native.assert_not_called()
