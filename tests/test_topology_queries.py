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


@pytest.mark.parametrize(
    "resource,capability",
    [
        ("topoconf", "available"),
        ("topoconf", "unavailable"),
        ("drainedtres", "available"),
        ("drainedtres", "no-exact"),
        ("drainedtres", "unavailable"),
    ],
)
def test_show_query_completion(
    resource, capability, complete, slurm_features, monkeypatch
):
    info = slurm_features["tools"]["scontrol"]
    if capability == "unavailable":
        info["commands"].remove(f"show {resource}")
    if capability == "no-exact":
        info["options"].remove("--exact")
    monkeypatch.setattr(
        features, "supports", lambda argv: features._supports(slurm_features, argv)
    )
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    prefix = ["-i", "get"]
    candidates = complete(*prefix, resource[:4])
    if capability == "unavailable":
        assert resource not in candidates
        with patch("subprocess.run") as native:
            result = CliRunner().invoke(main, [*prefix, resource])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        native.assert_not_called()
        return

    (selected,) = candidates
    assert selected == resource
    args = [*prefix, selected]
    native_flags = []
    selectors = []
    assert "--dry-run" in complete(*args, "--dry")
    if resource == "drainedtres":
        (selector,) = complete(*args, "TresN")
        assert selector == "TresName="
        selectors.append(selector + "gres/gpu")
        options = complete(*args, *selectors, "--ex")
        assert options == ({"--exact"} if capability == "available" else set())
        native_flags.extend(sorted(options))

    output = "  native configuration\n"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, "")
    ) as native:
        result = CliRunner().invoke(main, [*args, *selectors, *native_flags])
    assert result.exit_code == 0, result.output
    assert result.stdout == output
    native.assert_called_once_with(
        ["scontrol", *native_flags, "show", resource, *selectors],
        capture_output=True,
        text=True,
        check=True,
    )
