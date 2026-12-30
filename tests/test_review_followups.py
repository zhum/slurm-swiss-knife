"""End-to-end regressions for metadata, user hostlists and legacy setters."""

import csv
import io
import json
import subprocess
from copy import deepcopy
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.jobs import Job
from slurm_cli.utils.partitions import Partition


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    report = {
        "tools": {
            "scontrol": {
                "status": "ok",
                "version": "26.11.1",
                "commands": ["update", "create", "show job"],
                "options": ["--json"],
                "json": {},
                "checks": {},
            },
            "squeue": {
                "status": "ok",
                "options": ["--json", "-u", "-h", "-o"],
                "checks": {},
                "json": {},
            },
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    monkeypatch.setattr(
        features, "supports", lambda argv: features._supports(report, argv)
    )
    return report


@pytest.mark.parametrize("style", ["json", "csv", "template", "table"])
@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {
            "ticket": 7,
            "set": True,
            "number": 4,
            "label": "a;b [red]",
            "nested": [False, None],
        },
    ],
)
def test_job_display_preserves_metadata(style, metadata):
    record = {"job_id": 42, "name": "demo", "kv": metadata}
    original = deepcopy(record)
    options = {
        "json": ["--style", "json"],
        "csv": ["--csv", "-o", "kv"],
        "template": ["-o", "{kv}"],
        "table": ["-o", "kv"],
    }[style]
    with patch.object(Job, "_fetch_jobs", return_value=[record]):
        result = CliRunner().invoke(
            main, ["show", "jobs", *options], terminal_width=200
        )
    assert result.exit_code == 0, result.output
    if style == "json":
        assert json.loads(result.output)[0]["kv"] == metadata
    elif style == "csv":
        rows = list(csv.reader(io.StringIO(result.output), delimiter=";"))
        assert rows[0] == ["kv"] and len(rows[1]) == 1
        assert json.loads(rows[1][0]) == metadata
    elif style == "template":
        assert json.loads(result.output.strip()) == metadata
    else:
        assert (
            json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))
            in result.output
        )
    assert record == original


def test_legacy_job_shape_stays_unchanged():
    assert "kv" not in Job._normalize_job({"job_id": 42})


@pytest.mark.parametrize("preview", [False, True])
def test_user_filter_expands_compressed_hostlists_before_merging(preview):
    expected = {"n01", "n03", "rack1n01", "rack1n02", "rack2n01", "rack2n02"}

    def native(argv, **kwargs):
        payload = {
            "jobs": [
                {"nodes": "n[01,03]"},
                {"nodes": "rack[1-2]n[01-02]"},
                {"nodes": "n03"},
            ]
        }
        return subprocess.CompletedProcess(
            argv, 0, json.dumps(payload) if argv[0] == "squeue" else "", ""
        )

    options = ["--dry-run"] if preview else []
    with patch("subprocess.run", side_effect=native) as run:
        result = CliRunner().invoke(
            main, ["drain", "user=alice", "reason=maintenance", *options]
        )
    assert result.exit_code == 0, result.output
    writes = [
        c.args[0] for c in run.call_args_list if c.args[0][:2] == ["scontrol", "update"]
    ]
    if preview:
        assert not writes
        assert all(name in result.output for name in expected)
    else:
        assert len(writes) == 1
        selected = next(
            arg.split("=", 1)[1]
            for arg in writes[0]
            if arg.lower().startswith("nodename=")
        )
        assert set(selected.split(",")) == expected


@pytest.mark.parametrize("setter", ["exclusive", "Exclusive"])
@pytest.mark.parametrize("action", ["create", "update"])
@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize("version", ["24.05.5", "26.11.0"])
def test_exclusive_follows_saved_client_version(
    action, preview, version, slurm_features, setter
):
    slurm_features["tools"]["scontrol"]["version"] = version
    options = ["--dry-run"] if preview else []
    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        result = CliRunner().invoke(
            main, [action, "partitions", "gpu", f"{setter}=user", *options]
        )
    if version == "24.05.5":
        assert result.exit_code != 0, result.output
        assert "requires a detected Slurm" in result.output
        native.assert_not_called()
    else:
        assert result.exit_code == 0, result.output
        assert native.call_count == (0 if preview else 1)
        if preview:
            assert "exclusive=user" in result.output.lower()


@pytest.mark.parametrize("version", ["24.05.5", "26.11.0"])
def test_exclusive_completion_tracks_version_without_hiding_legacy(
    version, slurm_features
):
    slurm_features["tools"]["scontrol"]["version"] = version
    script = Partition.generate_autocomplete_options()
    options = next(
        line.split('="', 1)[1].rstrip('"')
        for line in script.splitlines()
        if 'local options="' in line
    )
    assert ("exclusive=" in options.split()) == (version == "26.11.0")
    assert "exclusiveuser=" in options.split()
    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        result = CliRunner().invoke(
            main, ["update", "partitions", "gpu", "exclusiveuser=yes"]
        )
    assert result.exit_code == 0, result.output
    native.assert_called_once()
