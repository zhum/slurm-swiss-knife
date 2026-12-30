"""Native accounting-file imports, declarative compatibility, and previews."""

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
            "sacctmgr": {
                "status": "ok",
                "commands": ["load"],
                "options": ["-i"],
                "checks": {},
                "json": {},
                "version": "26.11.1",
            }
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    monkeypatch.setattr(
        features, "supports", lambda argv: features._supports(report, argv)
    )
    return report


@pytest.fixture
def accounting_file(tmp_path):
    filename = tmp_path / "accounting layout.cfg"
    filename.write_text(
        "Cluster - test\nParent - root\nAccount - science:FairShare=10\n"
    )
    return str(filename)


@pytest.mark.parametrize("declarative", [False, True])
def test_load_preserves_file_argument_and_native_io(accounting_file, declarative):
    arguments = ["load", accounting_file, "--yes"]
    expected = ["sacctmgr", "-i", "load", f"file={accounting_file}"]
    if declarative:
        arguments.append("--declarative")
        expected.append("declarative")
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code == 0, result.output
    run.assert_called_once_with(expected, check=False)


@pytest.mark.parametrize(
    "arguments",
    [
        ["load", "{file}", "--declarative", "--dry-run"],
        ["--dry-run", "load", "{file}", "--declarative"],
    ],
)
def test_preview_never_imports_or_confirms(accounting_file, arguments):
    arguments = [arg.replace("{file}", accounting_file) for arg in arguments]
    with patch("subprocess.run") as run, patch("click.confirm") as confirm:
        result = CliRunner().invoke(main, arguments)
    assert result.exit_code == 0, result.output
    assert "DRY RUN:" in result.output
    assert shlex.split(result.output.split("DRY RUN: ", 1)[1].strip()) == [
        "sacctmgr",
        "-i",
        "load",
        f"file={accounting_file}",
        "declarative",
    ]
    run.assert_not_called()
    confirm.assert_not_called()


@pytest.mark.parametrize("answer,applies", [("y\n", True), ("n\n", False)])
def test_confirmation_explains_reset_and_partial_changes(
    accounting_file, answer, applies
):
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(
            main, ["load", accounting_file, "--declarative"], input=answer
        )
    assert "omitted" in result.output.lower()
    assert "partial" in result.output.lower()
    assert run.called is applies
    assert (result.exit_code == 0) is applies


@pytest.mark.parametrize("prefix,suffix", [(["--yes"], []), ([], ["-y"])])
def test_local_and_global_yes(accounting_file, prefix, suffix):
    with (
        patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as run,
        patch("click.confirm") as confirm,
    ):
        result = CliRunner().invoke(
            main, [*prefix, "load", accounting_file, "--declarative", *suffix]
        )
    assert result.exit_code == 0, result.output
    run.assert_called_once()
    confirm.assert_not_called()


@pytest.mark.parametrize("version", ["24.05.5", "26.05.2", None, "unknown"])
def test_declarative_requires_saved_new_client(
    accounting_file, slurm_features, version
):
    slurm_features["tools"]["sacctmgr"]["version"] = version
    with patch("subprocess.run") as run, patch("click.confirm") as confirm:
        result = CliRunner().invoke(
            main, ["load", accounting_file, "--declarative", "--dry-run"]
        )
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        with pytest.raises(features.UnsupportedFeature):
            features.run_slurm(
                ["sacctmgr", "-i", "load", f"file={accounting_file}", "declarative"]
            )
    run.assert_not_called()
    confirm.assert_not_called()


def test_legacy_normal_import_stays_usable(accounting_file, slurm_features):
    slurm_features["tools"]["sacctmgr"]["version"] = "24.05.5"
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
    ) as run:
        result = CliRunner().invoke(main, ["load", accounting_file, "--yes"])
    assert result.exit_code == 0, result.output
    run.assert_called_once_with(
        ["sacctmgr", "-i", "load", f"file={accounting_file}"], check=False
    )


@pytest.mark.parametrize("clean", ["clean", "clean=account,qos,user"])
def test_native_clean_cannot_accompany_declarative(accounting_file, clean):
    with patch("subprocess.run") as run:
        with pytest.raises(features.UnsupportedFeature):
            features.run_slurm(
                [
                    "sacctmgr",
                    "-i",
                    "load",
                    f"file={accounting_file}",
                    "declarative",
                    clean,
                ]
            )
    run.assert_not_called()


def test_no_clean_option_or_extra_native_tokens(accounting_file):
    with patch("subprocess.run") as run:
        for extra in (["--clean"], ["clean"], ["extra.cfg"]):
            result = CliRunner().invoke(
                main, ["load", accounting_file, "--declarative", "--yes", *extra]
            )
            assert result.exit_code != 0
    run.assert_not_called()


@pytest.mark.parametrize("filename", ["missing.cfg", ".", "-"])
def test_requires_readable_regular_file(filename):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["load", filename, "--declarative", "--yes"])
    assert result.exit_code != 0
    run.assert_not_called()


@pytest.mark.parametrize("code", [0, 1, 2, -15])
def test_preserves_failure_status(accounting_file, code):
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], code)):
        result = CliRunner().invoke(
            main, ["load", accounting_file, "--declarative", "--yes"]
        )
    assert result.exit_code == (code if code >= 0 else 128 - code)


def test_reports_missing_client(accounting_file):
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        result = CliRunner().invoke(
            main, ["load", accounting_file, "--declarative", "--yes"]
        )
    assert result.exit_code != 0
    assert "sacctmgr not found" in result.output


def test_unavailable_load_is_hidden_and_blocked(accounting_file, slurm_features):
    slurm_features["tools"]["sacctmgr"]["commands"].clear()
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, ["--help"])
        assert "Load accounting configuration" not in result.output
        result = CliRunner().invoke(main, ["load", accounting_file, "--dry-run"])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
    run.assert_not_called()


@pytest.mark.parametrize("version", ["24.05.5", "26.11.1"])
def test_completed_accounting_file_and_import_mode(
    version, accounting_file, slurm_features, complete, monkeypatch
):
    slurm_features["tools"]["sacctmgr"]["version"] = version
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    args = ["-i", "--yes", "loa"]
    (filename,) = complete(*args, accounting_file.rsplit(" ", 1)[0])
    assert filename == accounting_file

    options = complete(*args, filename, "--dec")
    declarative = version == "26.11.1"
    assert options == ({"--declarative"} if declarative else set())
    expected = ["sacctmgr", "-i", "load", f"file={accounting_file}"]
    if declarative:
        expected.append("declarative")

    with (
        patch(
            "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
        ) as native,
        patch("click.confirm") as confirm,
    ):
        result = CliRunner().invoke(main, [*args, filename, *sorted(options)])
    assert result.exit_code == 0, result.output
    native.assert_called_once_with(expected, check=False)
    confirm.assert_not_called()

    if not declarative:
        with patch("subprocess.run") as native:
            result = CliRunner().invoke(main, [*args, filename, "--declarative"])
        assert result.exit_code != 0
        assert "26.11+" in result.output
        native.assert_not_called()
