"""Submission-time metadata and explicit completed-job accounting edits."""

import shlex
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
            "sbatch": {
                "status": "ok",
                "version": "26.11.1",
                "options": ["--kv"],
                "commands": [],
                "checks": {},
                "json": {},
            },
            "sacctmgr": {
                "status": "ok",
                "version": "26.11.1",
                "options": ["-i"],
                "commands": ["modify job"],
                "checks": {},
                "json": {},
            },
            "scontrol": {"status": "not_installed"},
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    monkeypatch.setattr(
        features, "supports", lambda argv: features._supports(report, argv)
    )
    return report


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "job script.sh"
    path.write_text("#!/bin/bash\n#SBATCH --partition=normal\nprintf '%s\\n' \"$@\"\n")
    return str(path)


@pytest.mark.parametrize("command", ["sbatch", "submit"])
@pytest.mark.parametrize(
    "option", [['--kv={"project":"A B=x"}'], ["--kv", '{"project":"A B=x"}']]
)
def test_sbatch_attaches_metadata_and_keeps_script_arguments(command, option, script):
    output = "Submitted batch job 42\n"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, "")
    ) as run:
        result = CliRunner().invoke(
            main, [command, *option, script, "A B", "--kv=script argument"]
        )
    assert result.exit_code == 0, result.output
    assert result.output == output
    assert run.call_args.args[0] == [
        "sbatch",
        '--kv={"project":"A B=x"}',
        "--",
        script,
        "A B",
        "--kv=script argument",
    ]


@pytest.mark.parametrize("metadata", ["[]", "null", '{"x":NaN}', "not json"])
def test_sbatch_invalid_json_is_blocked_before_preview(script, metadata):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["sbatch", "--kv", metadata, "--dry-run", script]
        )
    assert result.exit_code != 0
    run.assert_not_called()


@pytest.mark.parametrize(
    "arguments", [["--dry-run", "sbatch"], ["sbatch", "--dry-run"]]
)
def test_sbatch_global_and_local_preview(arguments, script):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, [*arguments, "--kv={}", script])
    assert result.exit_code == 0, result.output
    assert "DRY RUN: sbatch" in result.output
    assert shlex.split(result.output.split("DRY RUN: ", 1)[1].strip()) == [
        "sbatch",
        "--kv={}",
        "--",
        script,
    ]
    run.assert_not_called()


def test_sbatch_legacy_submission_still_works_without_metadata(script, slurm_features):
    slurm_features["tools"]["sbatch"]["version"] = "24.05.5"
    slurm_features["tools"]["sbatch"]["options"].clear()
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "42\n", "")
    ) as run:
        result = CliRunner().invoke(main, ["sbatch", script, "--kv=script flag"])
        assert result.exit_code == 0, result.output
        assert run.call_args.args[0] == ["sbatch", "--", script, "--kv=script flag"]
        run.reset_mock()
        result = CliRunner().invoke(main, ["sbatch", "--kv={}", "--dry-run", script])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        run.assert_not_called()


def test_sbatch_empty_document_and_missing_file(script):
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as run:
        result = CliRunner().invoke(main, ["sbatch", "--kv=", script])
        assert result.exit_code == 0, result.output
        assert "--kv=" in run.call_args.args[0]
        run.reset_mock()
        result = CliRunner().invoke(main, ["sbatch", "/missing-job-script"])
        assert result.exit_code != 0
        run.assert_not_called()


@pytest.mark.parametrize("metadata", ['{"project":"A B=x"}', ""])
def test_completed_job_metadata_uses_accounting_without_live_client(metadata):
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, "Updated job 42\n", ""),
    ) as run:
        result = CliRunner().invoke(
            main, ["update", "jobs", "42", "KV=" + metadata, "--accounting", "--yes"]
        )
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == [
        "sacctmgr",
        "-i",
        "modify",
        "job",
        "where",
        "JobID=42",
        "set",
        "KV=" + metadata,
    ]
    run.assert_called_once()


def test_completed_job_cluster_and_preview():
    with patch("subprocess.run") as run, patch("click.confirm") as confirm:
        result = CliRunner().invoke(
            main,
            [
                "--dry-run",
                "update",
                "jobs",
                "42,43",
                "KV={}",
                "--accounting",
                "--cluster",
                "test",
            ],
        )
    assert result.exit_code == 0, result.output
    assert shlex.split(result.output.split("DRY RUN: ", 1)[1].strip()) == [
        "sacctmgr",
        "-i",
        "modify",
        "job",
        "where",
        "JobID=42,43",
        "Cluster=test",
        "set",
        "KV={}",
    ]
    run.assert_not_called()
    confirm.assert_not_called()


@pytest.mark.parametrize("answer,applies", [("y\n", True), ("n\n", False)])
def test_completed_job_confirmation(answer, applies):
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as run:
        result = CliRunner().invoke(
            main, ["update", "jobs", "42", "KV={}", "--accounting"], input=answer
        )
    assert run.called is applies
    assert (result.exit_code == 0) is applies


@pytest.mark.parametrize(
    "resource,job,assignment,extra",
    [
        ("nodes", "42", "KV={}", []),
        ("jobs", "user=alice", "KV={}", []),
        ("jobs", "42", "KVPatch=[]", []),
        ("jobs", "42", "KV=[]", []),
        ("jobs", "42", "KV={}", ["comment=x"]),
        ("jobs", "42", "KV={}", ["KV={}"]),
        ("jobs", "42", "KV={}", ["--cluster", ""]),
        ("jobs", "all", "KV={}", []),
    ],
)
def test_accounting_rejects_unsafe_or_unsupported_forms(
    resource, job, assignment, extra
):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main,
            ["update", resource, job, assignment, *extra, "--accounting", "--dry-run"],
        )
    assert result.exit_code != 0, result.output
    run.assert_not_called()


@pytest.mark.parametrize("version", ["24.05.5", "26.05.1", None])
def test_completed_job_legacy_guard(version, slurm_features):
    slurm_features["tools"]["sacctmgr"]["version"] = version
    with patch("subprocess.run") as run, patch("click.confirm") as confirm:
        result = CliRunner().invoke(
            main, ["update", "jobs", "42", "KV={}", "--accounting", "--dry-run"]
        )
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        with pytest.raises(features.UnsupportedFeature):
            features.run_slurm(
                ["sacctmgr", "-i", "modify", "job", "where", "JobID=42", "set", "KV={}"]
            )
    run.assert_not_called()
    confirm.assert_not_called()


@pytest.mark.parametrize(
    "arguments",
    [["sbatch"], ["update", "jobs", "42", "KV={}", "--accounting", "--yes"]],
)
def test_native_errors_never_fall_back(arguments, script):
    if arguments == ["sbatch"]:
        arguments = [*arguments, "--kv={}", script]
    error = subprocess.CalledProcessError(
        1, "slurm", stderr="Native metadata request refused"
    )
    with patch("subprocess.run", side_effect=error) as run:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code != 0
    assert "Native metadata request refused" in result.output
    run.assert_called_once()


@pytest.mark.parametrize("metadata_supported", [False, True], ids=["legacy", "current"])
def test_completed_batch_script_and_metadata_flag(
    metadata_supported, slurm_features, script, complete, monkeypatch
):
    if not metadata_supported:
        slurm_features["tools"]["sbatch"]["options"].clear()
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    args = ["--inspect", "submit"]
    options = complete(*args, "--k")
    assert options == ({"--kv"} if metadata_supported else set())

    metadata = '{"project":"A B=x"}'
    option_args = ["--kv", metadata] if options else []
    if options:
        assert not complete(*args, "--kv", "")
    (filename,) = complete(*args, *option_args, script.rsplit(" ", 1)[0])
    assert filename == script
    script_args = ["A B", "--kv=script argument"]
    expected = ["sbatch"]
    if options:
        expected.append(f"--kv={metadata}")
    expected.extend(["--", script, *script_args])
    output = "Submitted batch job 42\n"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, "")
    ) as native:
        result = CliRunner().invoke(main, [*args, *option_args, filename, *script_args])
    assert result.exit_code == 0, result.output
    assert result.stdout == output
    native.assert_called_once_with(expected, capture_output=True, text=True, check=True)

    if not metadata_supported:
        with patch("subprocess.run") as native:
            result = CliRunner().invoke(main, [*args, "--kv", metadata, filename])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        native.assert_not_called()


def test_sbatch_missing_client_is_hidden_and_blocked(slurm_features, script):
    slurm_features["tools"]["sbatch"]["status"] = "not_installed"
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["--help"])
        assert "Submit a batch script" not in result.output
        result = CliRunner().invoke(main, ["sbatch", "--dry-run", script])
        assert result.exit_code != 0 and "recheck-features" in result.output
    run.assert_not_called()


def test_collects_sbatch_without_submitting(monkeypatch):
    from utils import collect_slurm_audit as collector

    calls = []

    def probe(argv, timeout):
        calls.append(tuple(argv))
        if argv[0] != "sbatch":
            return {"status": "not_installed"}, ""
        return {"status": "ok"}, (
            "slurm 26.11.1\n"
            if argv[1] == "--version"
            else "Usage: sbatch\n --kv=<json>\n --help\n"
        )

    monkeypatch.setattr(collector, "probe", probe)
    snapshot = collector.collect(1)
    assert snapshot["tools"]["sbatch"] == "26.11.1"
    assert "--kv" in snapshot["inventories"]["sbatch"]["options"]
    assert [argv for argv in calls if argv[0] == "sbatch"] == [
        ("sbatch", "--version"),
        ("sbatch", "--help"),
    ]


@pytest.mark.parametrize("accounting", [False, True])
def test_metadata_os_errors_are_readable(accounting, script):
    arguments = (
        ["update", "jobs", "42", "KV={}", "--accounting", "--yes"]
        if accounting
        else ["sbatch", "--kv={}", script]
    )
    with patch("subprocess.run", side_effect=OSError(7, "Argument list too long")):
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code != 0
    assert "Argument list too long" in result.output
