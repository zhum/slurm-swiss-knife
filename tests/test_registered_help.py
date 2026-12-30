"""Command help must follow Click registrations and work without Slurm."""

from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features


@pytest.mark.parametrize(
    "command,option",
    [
        ("sbatch", "--kv"),
        ("swait", "--follow"),
        ("topoconf", "--dry-run"),
        ("load", "--declarative"),
    ],
)
def test_registered_command_displays_actual_help_without_probes(command, option):
    with (
        patch.object(
            features, "get_features", side_effect=AssertionError("help must stay local")
        ),
        patch("subprocess.run") as native,
    ):
        result = CliRunner().invoke(main, ["help", command])
    assert result.exit_code == 0, result.output
    assert f"Usage: main {command}" in result.output
    assert option in result.output
    native.assert_not_called()


@pytest.mark.parametrize("alias", ["submit", "swa"])
def test_alias_help_uses_registered_command(alias):
    result = CliRunner().invoke(main, ["help", alias])
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output
    assert "--kv" in result.output if alias == "submit" else "--follow" in result.output


def test_newly_registered_command_needs_no_second_registry(monkeypatch):
    @click.command(name="audit-example", help="Help from the registered command")
    def example():
        raise AssertionError("help must not execute the command")

    monkeypatch.setitem(main.commands, "audit-example", example)
    result = CliRunner().invoke(main, ["help", "audit-example"])
    assert result.exit_code == 0, result.output
    assert "Help from the registered command" in result.output
    typo = CliRunner().invoke(main, ["help", "audit-exampl"])
    assert "audit-example" in typo.output


def test_typo_suggests_real_commands():
    result = CliRunner().invoke(main, ["help", "topocnf"])
    assert result.exit_code == 0, result.output
    assert "topoconf" in result.output


def test_hidden_commands_are_not_suggested():
    result = CliRunner().invoke(main, ["help", "_cache-di"])
    assert "_cache-dir" not in result.output
