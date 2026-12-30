"""Per-device TRES mutations, selector validation, and legacy capability gating."""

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
                "commands": ["update", "show drainedtres"],
                "options": [],
                "checks": {},
                "json": {},
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    return report


@pytest.mark.parametrize("action", ["Drain", "Resume", "SetDrain"])
@pytest.mark.parametrize(
    "target,selector",
    [
        ("gres/gpu", ["Index=0,2-3"]),
        ("TresName=gres/gpu:a100", ["Uuid=GPU-a,GPU-b"]),
        ("gres/gpu", ["Index=0", "Uuid=GPU-a"]),
        ("cpu", ["Index=1-2"]),
        ("mem", ["Count=4096"]),
        ("gres/example", ["Count=2"]),
    ],
)
def test_tres_native_write(action, target, selector):
    arguments = [
        "update",
        "tres",
        target,
        "NodeName=n[1-2]",
        f"Action={action}",
        *selector,
    ]
    reason = ["Reason=hardware failure"] if action != "Resume" else []
    with patch("subprocess.run") as run:
        run.return_value.stdout = "native [literal]\n"
        result = CliRunner().invoke(main, [*arguments, *reason])
    assert result.exit_code == 0, result.output
    assert result.output == "native [literal]\n"
    name = target.split("=", 1)[-1]
    run.assert_called_once_with(
        [
            "scontrol",
            "update",
            f"TresName={name}",
            "NodeName=n[1-2]",
            f"Action={action}",
            *selector,
            *reason,
        ],
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.mark.parametrize("mode", ["local", "global", "env", "override"])
def test_tres_dry_run(mode, monkeypatch):
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    args = ["update", "tres", "gres/gpu", "NodeName=n1", "Index=0", "Action=Resume"]
    if mode == "local":
        args.append("--dry-run")
    elif mode == "global":
        args.insert(0, "--dry-run")
    else:
        monkeypatch.setenv("SLURM_CLI_DRYRUN", "y")
        if mode == "override":
            args.insert(0, "--no-dry-run")
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    if mode == "override":
        run.assert_called_once()
    else:
        run.assert_not_called()
        assert "DRY RUN: scontrol update TresName=gres/gpu" in result.output


@pytest.mark.parametrize(
    "options",
    [
        ["NodeName=n1", "Index=0", "Action=Drain"],
        ["NodeName=n1", "Index=0", "Action=SetDrain", "Reason= "],
        ["NodeName=n1", "Index=0", "Action=Resume", "Reason=bad"],
        ["NodeName=n1", "Action=Resume"],
        ["Index=0", "Action=Resume"],
        ["NodeName=", "Index=0", "Action=Resume"],
        ["NodeName=n1", "Index=0"],
        ["NodeName=n1", "Index=0", "Action=Delete"],
        ["NodeName=n1", "Index=0", "Action=Resume", "Unknown=1"],
        ["NodeName=n1", "Index=0", "Action=Resume", "NodeName=n2"],
        ["NodeName=n1", "Index=0", "Action=Resume", "action=Drain"],
        ["NodeName=n1", "Index=-1", "Action=Resume"],
        ["NodeName=n1", "Index=3-1", "Action=Resume"],
        ["NodeName=n1", "Index=0,", "Action=Resume"],
        ["NodeName=n1", "Index=ALL,0", "Action=Resume"],
        ["NodeName=n1", "Index=ALL", "Uuid=GPU-a", "Action=Resume"],
        ["NodeName=n1", "Index=0", "Uuid=ALL", "Action=Resume"],
        ["NodeName=n1", "Index=0", "Count=1", "Action=Resume"],
        ["NodeName=n1", "Uuid=GPU-a", "Count=1", "Action=Resume"],
        ["NodeName=n1", "Uuid=GPU-a,", "Action=Resume"],
        ["NodeName=n1", "Uuid=ALL,GPU-a", "Action=Resume"],
        ["NodeName=n1", "Count=-1", "Action=Resume"],
        ["NodeName=n1", "Count=1G", "Action=Resume"],
        ["NodeName=n1", "Index=0", "Action=Resume", "bare-argument"],
    ],
)
def test_invalid_tres_request_does_not_write(options):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["update", "tres", "gres/gpu", *options])
    assert result.exit_code != 0, result.output
    run.assert_not_called()


@pytest.mark.parametrize(
    "target,selector",
    [
        ("gres/mps", "Index=0"),
        ("gres/shard", "Count=1"),
        ("cpu", "Uuid=GPU-a"),
        ("cpu", "Count=1"),
        ("mem", "Index=0"),
        ("mem", "Uuid=GPU-a"),
        ("gres/", "Index=0"),
        ("cpu,mem", "Index=0"),
    ],
)
def test_tres_resource_and_selector_compatibility(target, selector):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main,
            [
                "update",
                "tres",
                target,
                "NodeName=n1",
                selector,
                "Action=Resume",
            ],
        )
    assert result.exit_code != 0, result.output
    run.assert_not_called()


@pytest.mark.parametrize(
    "target,selector",
    [
        ("gres/gpu", "Index=ALL"),
        ("gres/gpu", "Uuid=ALL"),
        ("memory", "Count=0"),
        ("mem", "Count=ALL"),
    ],
)
def test_tres_all_and_zero_selectors(target, selector):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main,
            [
                "update",
                "tres",
                target,
                "NodeName=n1",
                selector,
                "Action=SetDrain",
                "Reason=maintenance",
            ],
        )
    assert result.exit_code == 0, result.output
    run.assert_called_once()
    assert selector in run.call_args.args[0]


@pytest.mark.parametrize("missing", ["update", "show drainedtres"])
def test_tres_unsupported_client_blocks_even_preview(missing, slurm_features):
    slurm_features["tools"]["scontrol"]["commands"].remove(missing)
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main,
            [
                "update",
                "tres",
                "gres/gpu",
                "NodeName=n1",
                "Index=0",
                "Action=Resume",
                "--dry-run",
            ],
        )
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    run.assert_not_called()


def test_tres_failure_is_not_reported_as_success():
    with patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(
            1, "scontrol", stderr="Permission denied"
        ),
    ):
        result = CliRunner().invoke(
            main,
            [
                "update",
                "tres",
                "gres/gpu",
                "NodeName=n1",
                "Index=0",
                "Action=Resume",
            ],
        )
    assert result.exit_code != 0
    assert "Permission denied" in result.output


@pytest.mark.parametrize("supported", [False, True])
def test_tres_completion_and_legacy_hiding(supported, slurm_features, tmp_path):
    if not supported:
        slurm_features["tools"]["scontrol"]["commands"].remove("show drainedtres")
    result = CliRunner().invoke(main, ["autocomplete"])
    assert result.exit_code == 0, result.output
    path = tmp_path / "complete.sh"
    path.write_text(
        result.output
        + """
COMP_WORDS=(slurm-cli update tres gres/gpu "")
COMP_CWORD=4
_slurm_cli_initialize_autocomplete
printf '%s\\n' "${COMPREPLY[@]}"
"""
    )
    completed = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    assert ("Action=" in completed.stdout.split()) == supported
    if supported:
        for word in ("NodeName=", "Index=", "Uuid=", "Count=", "Reason="):
            assert word in completed.stdout.split()


def test_tres_help_and_existing_resource_alias(monkeypatch):
    monkeypatch.setattr("sys.argv", ["slurm-cli", "update", "tres", "--help"])
    result = CliRunner().invoke(main, ["update", "tres", "--help"])
    assert result.exit_code == 0, result.output
    assert "Action" in result.output
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main,
            [
                "mod",
                "tr",
                "gres/gpu",
                "NodeName=n1",
                "Index=0",
                "Action=Resume",
            ],
        )
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0][0:2] == ["scontrol", "update"]


@pytest.mark.parametrize("supported", [False, True])
def test_tres_resource_completion(supported, slurm_features, tmp_path):
    if not supported:
        slurm_features["tools"]["scontrol"]["commands"].remove("show drainedtres")
    script = CliRunner().invoke(main, ["autocomplete"]).output
    path = tmp_path / "resource.sh"
    path.write_text(
        script
        + """
COMP_WORDS=(slurm-cli update tr)
COMP_CWORD=2
_slurm_cli_initialize_autocomplete
printf '%s\\n' "${COMPREPLY[@]}"
"""
    )
    output = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    assert ("tres" in output.stdout.split()) == supported


def test_tres_show_stays_on_accounting_path():
    with patch.object(features, "supports", return_value=True) as supports:
        features.require_resource("show", "tres")
    supports.assert_called_once_with(["sacctmgr", "show", "tres"])


def test_tres_case_insensitive_selectors():
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main,
            [
                "update",
                "tres",
                "tresname=gres/gpu",
                "nodename=n1",
                "index=all",
                "action=resume",
            ],
        )
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == [
        "scontrol",
        "update",
        "TresName=gres/gpu",
        "NodeName=n1",
        "Action=Resume",
        "Index=ALL",
    ]


def test_degraded_is_a_display_state_only():
    from slurm_cli.utils.nodes import Node

    assert "degraded" in Node.NODE_STATES
    assert "degraded" not in Node.NODE_UPDATE_STATES


@pytest.mark.parametrize("supported", [False, True])
def test_tres_resource_listing_advertises_supported_update(supported, slurm_features):
    if not supported:
        slurm_features["tools"]["scontrol"]["commands"].remove("show drainedtres")
    with patch("slurm_cli.cli.console.print") as output:
        result = CliRunner().invoke(main, ["resources"])
    assert result.exit_code == 0, result.output
    table = output.call_args.args[0]
    names = table.columns[0]._cells
    assert ("tres" in names) == supported
    if supported:
        assert table.columns[-1]._cells[names.index("tres")] == "update"


@pytest.mark.parametrize(
    "supported,action",
    [(False, "Resume"), (True, "Resume"), (True, "Drain"), (True, "SetDrain")],
    ids=["legacy", "resume", "drain", "set-drain"],
)
def test_completed_tres_action_matches_native_route(
    supported, action, slurm_features, monkeypatch, complete
):
    if not supported:
        slurm_features["tools"]["scontrol"]["commands"].remove("show drainedtres")
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    prefix = ["-i", "update"]
    args = [*prefix, "tres", "gres/gpu", "NodeName=n1", "Index=0"]
    assert ("tres" in complete(*prefix, "tr")) == supported
    assert ("Action=" in complete(*args, "Act")) == supported
    actions = {value.lower(): value for value in complete(*args, "Action=")}
    selector = f"action={action.lower()}"
    if supported:
        assert set(actions) == {"action=drain", "action=resume", "action=setdrain"}
        selected = actions[selector]
    else:
        assert not actions
        selected = f"Action={action}"
    reason = [] if action == "Resume" else ["Reason=hardware check"]

    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        result = CliRunner().invoke(main, [*args, selected, *reason])

    if supported:
        assert result.exit_code == 0, result.output
        assert native.call_args.args[0] == [
            "scontrol",
            "update",
            "TresName=gres/gpu",
            "NodeName=n1",
            f"Action={action}",
            "Index=0",
            *reason,
        ]
        native.assert_called_once()
    else:
        assert result.exit_code != 0
        assert "unsupported" in result.output
        native.assert_not_called()
