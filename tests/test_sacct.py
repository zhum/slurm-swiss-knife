"""Accounting field selection from saved client capabilities."""

import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features

NEW_FIELDS = (
    "AvePids",
    "Billing",
    "BillingRaw",
    "Exclusive",
    "MaxPids",
    "MaxPidsNode",
    "MaxPidsTask",
    "OriginalSLUID",
    "OverSubscribe",
    "QOSREQ",
    "ReqReservation",
    "Restarts",
    "SLUID",
    "SegmentSize",
    "SlurmRC",
)
OLD_FIELDS = ["JobID", "JobName", "State", "ExitCode", "Elapsed"]


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    report = {
        "tools": {
            "sacct": {
                "status": "ok",
                "commands": [],
                "json": {},
                "checks": {},
                "options": [
                    "--format",
                    "--jobs",
                    "--starttime",
                    "--endtime",
                    "--user",
                    "--parsable2",
                    "--noheader",
                    "--helpformat",
                ],
                "fields": [*OLD_FIELDS, *NEW_FIELDS],
                "fields_status": "ok",
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    return report


@pytest.mark.parametrize("field", NEW_FIELDS)
def test_sacct_new_field_forwarding(field):
    output = f"JobID|{field}\n42|0\n"
    with patch("subprocess.run") as run:
        run.return_value.stdout = output
        result = CliRunner().invoke(main, ["sacct", "--format", f"JobID,{field}"])
    assert result.exit_code == 0, result.output
    assert result.output == output
    run.assert_called_once_with(
        ["sacct", f"--format=JobID,{field}"],
        capture_output=True,
        text=True,
        check=True,
    )


def test_sacct_default_uses_native_legacy_report(slurm_features):
    slurm_features["tools"]["sacct"]["fields"] = OLD_FIELDS
    with patch("subprocess.run") as run:
        run.return_value.stdout = "JobID State\n42 COMPLETED\n"
        result = CliRunner().invoke(main, ["sacct"])
    assert result.exit_code == 0, result.output
    assert result.output == run.return_value.stdout
    assert run.call_args.args[0] == ["sacct"]


def test_sacct_filters_and_widths():
    arguments = [
        "sacct",
        "-j",
        "42,43.0",
        "-S",
        "2026-12-01",
        "-E",
        "2026-12-29",
        "-u",
        "alice",
        "-o",
        "jobid%20,SlurmRC%-10",
        "-P",
        "-n",
    ]
    with patch("subprocess.run") as run:
        run.return_value.stdout = "42|0\n"
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == [
        "sacct",
        "--format=JobID%20,SlurmRC%-10",
        "--jobs=42,43.0",
        "--starttime=2026-12-01",
        "--endtime=2026-12-29",
        "--user=alice",
        "--parsable2",
        "--noheader",
    ]


@pytest.mark.parametrize(
    "arguments",
    [
        ["sacct", "-o", "JobID,SLUID", "--dry-run"],
        ["--dry-run", "sacct", "-o", "JobID,SLUID"],
    ],
)
def test_sacct_dry_run(arguments):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code == 0, result.output
    assert "DRY RUN: sacct --format=JobID,SLUID" in result.output
    run.assert_not_called()


@pytest.mark.parametrize("field", NEW_FIELDS)
def test_sacct_legacy_rejects_new_fields_before_execution(field, slurm_features):
    slurm_features["tools"]["sacct"]["fields"] = OLD_FIELDS
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["sacct", "-o", f"JobID,{field}", "--dry-run"]
        )
    assert result.exit_code != 0
    assert field in result.output
    assert "recheck-features" in result.output
    run.assert_not_called()


@pytest.mark.parametrize("value", ["", "JobID,", "JobID,Unknown", "JobID%bad"])
def test_sacct_invalid_fields(value):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["sacct", "--format", value])
    assert result.exit_code != 0
    run.assert_not_called()


def test_sacct_failed_field_probe_blocks_selection_only(slurm_features):
    slurm_features["tools"]["sacct"]["fields_status"] = "timeout"
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["sacct", "--format", "JobID"])
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    run.assert_not_called()
    with patch("subprocess.run") as run:
        run.return_value.stdout = "JobID State\n42 COMPLETED\n"
        result = CliRunner().invoke(main, ["sacct"])
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == ["sacct"]


def test_sacct_unsupported_flag(slurm_features):
    slurm_features["tools"]["sacct"]["options"].remove("--parsable2")
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["sacct", "-P", "--dry-run"])
    assert result.exit_code != 0
    assert "recheck-features" in result.output
    run.assert_not_called()


def test_sacct_unsupported_client_hidden_and_blocked(slurm_features):
    slurm_features["tools"]["sacct"]["status"] = "not_found"
    with patch("subprocess.run") as run:
        help_result = CliRunner().invoke(main, ["--help"])
        result = CliRunner().invoke(main, ["sacct", "--dry-run"])
    assert "sacct" not in help_result.output
    assert result.exit_code != 0
    run.assert_not_called()


def test_sacct_list_fields_uses_saved_inventory():
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["sacct", "--list-fields"])
    assert result.exit_code == 0, result.output
    for field in (*OLD_FIELDS, *NEW_FIELDS):
        assert field in result.output
    run.assert_not_called()


@pytest.mark.parametrize("output", ["", "JobID State\n"])
def test_sacct_empty_results_preserved(output):
    with patch("subprocess.run") as run:
        run.return_value.stdout = output
        result = CliRunner().invoke(main, ["sacct"])
    assert result.exit_code == 0, result.output
    assert result.output == output


@pytest.mark.parametrize(
    "error,message",
    [
        (FileNotFoundError(), "sacct not found"),
        (
            subprocess.CalledProcessError(
                1, "sacct", stderr="Accounting storage unavailable"
            ),
            "Accounting storage unavailable",
        ),
    ],
)
def test_sacct_upstream_errors(error, message):
    with patch("subprocess.run", side_effect=error):
        result = CliRunner().invoke(main, ["sacct"])
    assert result.exit_code != 0
    assert message in result.output


@pytest.mark.parametrize("legacy", [False, True])
def test_sacct_field_completion(legacy, slurm_features, tmp_path):
    if legacy:
        slurm_features["tools"]["sacct"]["fields"] = OLD_FIELDS
    result = CliRunner().invoke(main, ["autocomplete"])
    assert result.exit_code == 0, result.output
    path = tmp_path / "completion.sh"
    path.write_text(
        result.output
        + """
COMP_WORDS=(slurm-cli sacct --format JobID,)
COMP_CWORD=3
_slurm_cli_initialize_autocomplete
printf '%s\\n' "${COMPREPLY[@]}"
"""
    )
    completed = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    words = completed.stdout.split()
    assert "JobID,State" in words
    assert ("JobID,SlurmRC" in words) != legacy
    assert "JobID,JobID" not in words
