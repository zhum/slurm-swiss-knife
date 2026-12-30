"""Read-only drained-resource and topology-configuration commands."""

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
            "scontrol": {
                "status": "ok",
                "commands": ["show drainedtres", "show topoconf"],
                "options": ["--exact"],
                "checks": {},
                "json": {},
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    return report


@pytest.mark.parametrize("command", ["drainedtres", "topoconf"])
def test_native_output_and_arguments(command):
    output = "  configuration: [literal]\n    indentation: preserved\n"
    with patch("subprocess.run") as run:
        run.return_value.stdout = output
        result = CliRunner().invoke(main, [command])
    assert result.exit_code == 0, result.output
    assert result.output == output
    assert run.call_args.args[0] == ["scontrol", "show", command]


def test_drained_selectors_and_exact():
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main, ["drainedtres", "TresName=gres/gpu", "NodeName=n[1-2]", "--exact"]
        )
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == [
        "scontrol",
        "--exact",
        "show",
        "drainedtres",
        "TresName=gres/gpu",
        "NodeName=n[1-2]",
    ]


@pytest.mark.parametrize("command", ["drainedtres", "topoconf"])
def test_dry_run_and_unavailable(command, slurm_features):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, [command, "--dry-run"])
        assert result.exit_code == 0, result.output
        assert f"scontrol show {command}" in result.output
        slurm_features["tools"]["scontrol"]["commands"].remove("show " + command)
        result = CliRunner().invoke(main, [command])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        assert command not in CliRunner().invoke(main, ["--help"]).output
    run.assert_not_called()


@pytest.mark.parametrize("selector", ["bad", "Action=Resume", "NodeName="])
def test_reject_invalid_selectors(selector):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["drainedtres", selector])
    assert result.exit_code != 0
    run.assert_not_called()


def test_exact_is_checked_even_for_dry_run(slurm_features):
    slurm_features["tools"]["scontrol"]["options"].clear()
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["drainedtres", "--exact", "--dry-run"])
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    run.assert_not_called()


@pytest.mark.parametrize("command", ["drainedtres", "topoconf"])
def test_help_prefix_and_completion(command, capsys, tmp_path):
    from slurm_cli.utils.autocomplete_script import print_autocomplete_script

    assert CliRunner().invoke(main, [command, "--help"]).exit_code == 0
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        prefix = "drained" if command == "drainedtres" else "topoc"
        result = CliRunner().invoke(main, [prefix, "-v"])
        assert result.exit_code == 0, result.output
        assert f"Running: scontrol show {command}" in result.output
    print_autocomplete_script(main)
    script = capsys.readouterr().out
    script += """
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
    assert "--dry-run" in result.stdout.split()
    if command == "drainedtres":
        assert "TresName=" in result.stdout.split()


@pytest.mark.parametrize("command", ["drainedtres", "topoconf"])
def test_failure_and_audit(command):
    from utils.audit_slurm import WRAPPED_SCONTROL

    with patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(1, "scontrol", stderr="Query failed"),
    ):
        result = CliRunner().invoke(main, [command])
    assert result.exit_code != 0
    assert "Query failed" in result.output
    assert "show " + command in WRAPPED_SCONTROL


@pytest.mark.parametrize(
    "args",
    [
        ["show", "topoconf"],
        ["show", "drainedtres", "TresName=gres/gpu", "--exact"],
        ["get", "topoconf"],
        ["show", "--verbose", "topoconf"],
    ],
)
def test_show_forms_reuse_native_queries(args):
    with patch("subprocess.run") as run:
        run.return_value.stdout = "  preserved: [literal]\n"
        result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert "  preserved: [literal]\n" in result.output
    expected = (
        ["scontrol", "--exact", "show", "drainedtres", "TresName=gres/gpu"]
        if "drainedtres" in args
        else ["scontrol", "show", "topoconf"]
    )
    assert run.call_args.args[0] == expected


@pytest.mark.parametrize("command", ["drainedtres", "topoconf"])
def test_show_help_dry_run_and_capability_gate(command, slurm_features):
    runner = CliRunner()
    assert runner.invoke(main, ["show", command, "--help"]).exit_code == 0
    with patch("subprocess.run") as run:
        result = runner.invoke(main, ["show", command, "--dry-run"])
        assert result.exit_code == 0, result.output
        assert f"scontrol show {command}" in result.output
        slurm_features["tools"]["scontrol"]["commands"].remove("show " + command)
        result = runner.invoke(main, ["show", command])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
    run.assert_not_called()


@pytest.mark.parametrize("resource", ["", "drainedtres", "topoconf"])
def test_show_query_completion(resource, capsys, tmp_path):
    from slurm_cli.utils.autocomplete_script import print_autocomplete_script

    print_autocomplete_script(main)
    script = capsys.readouterr().out
    words = 'show ""' if not resource else f'show {resource} ""'
    script += "\nCOMP_WORDS=(slurm-cli " + words + ")\n"
    script += f"COMP_CWORD={2 if not resource else 3}\n"
    script += '_slurm_cli_initialize_autocomplete\nprintf "%s\\n" "${COMPREPLY[@]}"\n'
    path = tmp_path / "show-completion.sh"
    path.write_text(script)
    result = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    candidates = result.stdout.split()
    if not resource:
        assert "drainedtres" in candidates and "topoconf" in candidates
    else:
        assert "--dry-run" in candidates
        if resource == "drainedtres":
            assert "--exact" in candidates
