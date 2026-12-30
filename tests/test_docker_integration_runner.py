"""Check the Docker matrix runner without requiring Docker or changing a cluster."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from utils import run_slurm_integration as runner


@pytest.fixture
def cluster_repo(tmp_path):
    repo = tmp_path / "cluster"
    repo.mkdir()
    (repo / "Dockerfile").write_text(
        "FROM rockylinux:8\nARG SLURM_TAG=default\n"
        "RUN git clone https://github.com/SchedMD/slurm.git\n"
    )
    return repo


@pytest.mark.parametrize("version", ["24.05.5", "26.11.1"])
def test_release_plan_builds_the_requested_tag_in_a_fresh_project(
    tmp_path, cluster_repo, version
):
    plan = runner.prepare(version, cluster_repo, tmp_path / version, "run123")
    compose = json.loads(Path(plan["compose_file"]).read_text())
    build = plan["build_slurm"]
    assert f"SLURM_TAG=slurm-{version.replace('.', '-')}-1" in build
    assert build[-1] == str(cluster_repo)
    assert "--project-name" in plan["compose"]
    assert plan["project"].endswith("run123")
    assert version.replace(".", "-") in plan["project"]
    for service in compose["services"].values():
        assert "container_name" not in service
        assert "ports" not in service
    for volume in compose["volumes"].values():
        assert not volume.get("external")
        assert "name" not in volume
    assert compose["services"]["mysql"]["image"] == "mysql:8.0"
    assert compose["services"]["c1"]["image"] == plan["image"]
    assert "json-c-devel" not in cluster_repo.joinpath("Dockerfile").read_text()


def test_serializer_headers_are_installed_before_building_slurm(tmp_path, cluster_repo):
    plan = runner.prepare("24.05.5", cluster_repo, tmp_path / "run", "run123")
    build = plan["build_slurm"]
    dockerfile = Path(build[build.index("--file") + 1]).read_text()
    for package in ("json-c-devel", "libyaml-devel"):
        assert dockerfile.index(package) < dockerfile.index("git clone")


@pytest.mark.parametrize(
    "version", ["latest", "26.11", "26.11.1;touch x", "../24.05.5"]
)
def test_bad_release_fails_before_creating_files_or_running_docker(
    tmp_path, cluster_repo, version
):
    output = tmp_path / "output"
    with patch("subprocess.run") as native, pytest.raises(ValueError, match="release"):
        runner.prepare(version, cluster_repo, output, "run123")
    native.assert_not_called()
    assert not output.exists()


def test_cleanup_runs_after_a_failed_test_and_saves_logs(tmp_path, cluster_repo):
    plan = runner.prepare("26.11.1", cluster_repo, tmp_path / "run", "run123")
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        if "--version" in argv:
            return subprocess.CompletedProcess(argv, 0, "slurm 26.11.1\n", "")
        if "smoke.py" in " ".join(argv):
            raise subprocess.CalledProcessError(1, argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    with patch("subprocess.run", side_effect=run), patch.object(runner, "wait_ready"):
        with pytest.raises(subprocess.CalledProcessError):
            runner.run_release(plan, skip_slurm_build=True, keep=False, timeout=1)
    assert any("logs" in command for command in calls)
    assert [*plan["compose"], "down", "--volumes"] in calls
    assert calls[-1] == ["docker", "image", "rm", plan["image"]]
    assert not any(
        "slurm-docker-testing-cluster" in command and "down" in command
        for command in calls
    )


def test_reused_image_version_mismatch_stops_before_starting_services(
    tmp_path, cluster_repo
):
    plan = runner.prepare("24.05.5", cluster_repo, tmp_path / "run", "run123")
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, "slurm 26.11.1\n", ""),
    ) as native:
        with pytest.raises(ValueError, match="version"):
            runner.run_release(plan, skip_slurm_build=True, keep=False, timeout=1)
    assert not any("up" in call.args[0] for call in native.call_args_list)


def test_keep_preserves_only_the_generated_project(tmp_path, cluster_repo):
    plan = runner.prepare("26.11.1", cluster_repo, tmp_path / "run", "run123")
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, "slurm 26.11.1\n", ""),
    ) as native, patch.object(runner, "wait_ready"):
        runner.run_release(plan, skip_slurm_build=True, keep=True, timeout=1)
    assert not any("down" in call.args[0] for call in native.call_args_list)


def test_dry_run_writes_a_plan_without_contacting_docker(
    tmp_path, cluster_repo, capsys
):
    with patch("subprocess.run") as native:
        status = runner.main(
            [
                "--cluster-repo",
                str(cluster_repo),
                "--output-dir",
                str(tmp_path / "results"),
                "--versions",
                "24.05.5",
                "26.11.1",
                "--dry-run",
            ]
        )
    assert status == 0
    native.assert_not_called()
    plans = json.loads(capsys.readouterr().out)
    assert [plan["version"] for plan in plans] == ["24.05.5", "26.11.1"]
    assert plans[0]["project"] != plans[1]["project"]


def test_readiness_has_a_deadline_and_reports_the_last_error():
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 1, "", "not ready"),
    ), patch.object(runner.time, "monotonic", side_effect=[0, 0, 2]), patch.object(
        runner.time, "sleep"
    ):
        with pytest.raises(TimeoutError, match="not ready"):
            runner.wait_ready(
                ["docker", "compose"], "slurmdbd", ["sacctmgr"], timeout=1
            )


def test_failed_release_is_reported_and_remaining_versions_still_run(
    tmp_path, cluster_repo, capsys
):
    with patch.object(
        runner,
        "run_release",
        side_effect=[
            subprocess.CalledProcessError(1, ["docker"], stderr="permission denied"),
            None,
        ],
    ) as run:
        status = runner.main(
            [
                "--cluster-repo",
                str(cluster_repo),
                "--output-dir",
                str(tmp_path / "results"),
                "--versions",
                "24.05.5",
                "26.11.1",
            ]
        )
    assert status == 1
    assert run.call_count == 2
    (summary_file,) = (tmp_path / "results").glob("*/summary.json")
    summary = json.loads(summary_file.read_text())
    assert [result["status"] for result in summary] == ["failed", "passed"]
    assert "permission denied" in summary[0]["error"]
