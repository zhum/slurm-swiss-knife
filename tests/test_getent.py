"""Local getent/listjobs/liststeps wrappers and saved-capability integration."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features


@pytest.fixture(params=["getent", "listjobs", "liststeps"])
def command(request):
    return request.param


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch, command):
    report = {
        "tools": {
            "scontrol": {
                "status": "ok",
                "commands": [command],
                "options": [],
                "json": {},
                "checks": {},
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    return report


@pytest.mark.parametrize("node", [None, "local-slurmd-2"])
def test_getent_forwards_optional_node_and_preserves_output(node, command):
    args = [command] + ([node] if node else [])
    output = "User: alice [literal]\nGroup: research\n"
    with patch("subprocess.run") as run:
        run.return_value.stdout = output
        result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert result.output == output
    run.assert_called_once_with(
        ["scontrol", *args], capture_output=True, text=True, check=True
    )


@pytest.mark.parametrize(
    "args",
    [
        ["getent", "local-slurmd-2", "--dry-run"],
        ["--dry-run", "getent", "local-slurmd-2"],
    ],
)
def test_getent_dry_run_does_not_execute(args, command):
    args = [command if arg == "getent" else arg for arg in args]
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert f"DRY RUN: scontrol {command} local-slurmd-2" in result.output
    run.assert_not_called()


def test_getent_verbose(command):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(main, [command, "-v"])
    assert result.exit_code == 0
    assert f"Running: scontrol {command}" in result.output


@pytest.mark.parametrize(
    "error, message",
    [
        (
            subprocess.CalledProcessError(1, "scontrol", stderr="No local job steps"),
            "No local job steps",
        ),
        (FileNotFoundError(), "scontrol not found"),
    ],
)
def test_getent_reports_execution_failure(error, message, command):
    with patch("subprocess.run", side_effect=error):
        result = CliRunner().invoke(main, [command])
    assert result.exit_code != 0
    assert message in result.output


def test_getent_is_hidden_and_blocked_when_unsupported(slurm_features, command):
    slurm_features["tools"]["scontrol"]["commands"].clear()
    with patch("subprocess.run") as run:
        help_result = CliRunner().invoke(main, ["--help"])
        result = CliRunner().invoke(main, [command, "--dry-run"])
    assert command not in help_result.output
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    run.assert_not_called()


def test_getent_help_and_prefix(command):
    result = CliRunner().invoke(main, [command, "--help"])
    assert result.exit_code == 0
    assert "NODE_NAME" in result.output
    assert "local" in result.output.lower()
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        prefix = {"getent": "gete", "listjobs": "listj", "liststeps": "lists"}[command]
        result = CliRunner().invoke(main, [prefix])
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == ["scontrol", command]


def test_getent_rejects_extra_nodes(command):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, [command, "node1", "node2"])
    assert result.exit_code != 0
    run.assert_not_called()


def test_getent_completion(capsys, tmp_path, command):
    from slurm_cli.utils.autocomplete_script import print_autocomplete_script

    print_autocomplete_script(main)
    script = capsys.readouterr().out
    script += """
_slurm_cache_nodes() { printf 'local1 local2'; }
COMP_WORDS=(slurm-cli COMMAND "")
COMP_CWORD=2
_slurm_cli_initialize_autocomplete
printf '%s\\n' "${COMPREPLY[@]}"
""".replace(
        "COMMAND", command
    )
    path = tmp_path / "completion.sh"
    path.write_text(script)
    result = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    words = result.stdout.split()
    assert "local1" in words
    assert "--dry-run" in words
    assert "partitions" not in words


def test_audit_knows_getent_is_wrapped(command):
    from utils.audit_slurm import project_coverage

    report = project_coverage(
        {"commands": {"status": "ok", "paths": [command]}, "probes": {}}, {}
    )
    assert report["commands_without_mapped_wrapper"] == []
