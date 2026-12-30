"""Tests for partition statistics."""

import json
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main, register_commands
from slurm_cli.utils.partition_stats import compute_stats, node_group, parse_gres

NODES = {
    "n1": {
        "state": ["IDLE"],
        "partitions": ["a"],
        "cpus": 8,
        "alloc_cpus": 0,
        "real_memory": 1024,
        "alloc_memory": 0,
        "gres": "gpu:a100:4(S:0-1)",
        "gres_used": "gpu:a100:0(IDX:N/A)",
    },
    "n2": {
        "state": ["MIXED"],
        "partitions": ["a", "b"],
        "cpus": 8,
        "alloc_cpus": 3,
        "real_memory": 1024,
        "alloc_memory": 512,
        "gres": "gpu:4",
        "gres_used": "gpu:a100:1(IDX:0)",
    },
    "n3": {
        "state": ["IDLE", "DRAIN"],
        "partitions": ["a"],
        "cpus": 8,
        "alloc_cpus": 0,
        "real_memory": 1024,
        "alloc_memory": 0,
    },
}
JOBS = [
    {
        "job_state": ["RUNNING"],
        "partition": "a",
        "user_name": "u1",
        "account": "x",
        "tres_alloc_str": "cpu=3,mem=1G,gres/gpu=1,gres/gpu:a100=1",
        "nodes": "n[1-2]",
    },
    {
        "job_state": ["PENDING"],
        "partition": "a,b",
        "user_name": "u1",
        "account": "x",
        "tres_req_str": "cpu=4,node=2,gres/gpu=2",
    },
    {"job_state": ["COMPLETING"], "partition": "b", "user_name": "u2", "account": "y"},
]


def test_helpers():
    assert parse_gres("gpu:a100:4(IDX:0,2),gpu:2,shard:8") == {"gpu": 6, "shard": 8}
    assert node_group(["IDLE", "DRAIN"]) == "drain"
    assert node_group(["DOWN", "NOT_RESPONDING"]) == "down"
    assert node_group(["ALLOCATED"]) == "alloc"
    assert node_group(["PLANNED"]) == "other"


def test_compute_stats():
    s = compute_stats(NODES, JOBS, {"a": {"State": "UP"}, "b": {}})
    a, b = s["a"], s["b"]
    assert a["nodes"]["total"] == 3
    assert a["nodes"]["groups"]["idle"] == 1 and a["nodes"]["groups"]["drain"] == 1
    assert a["resources"]["cpu"] == {"total": 24, "used": 3, "unavail": 8, "free": 13}
    assert a["resources"]["gpu"]["total"] == 8 and a["resources"]["gpu"]["used"] == 1
    assert a["jobs"] == {"running": 1, "pending": 1, "other": 0}
    assert a["users"]["u1"]["gpus"] == 1 and a["users"]["u1"]["cpus"] == 3
    assert b["jobs"] == {"running": 0, "pending": 1, "other": 1}
    assert list(compute_stats(NODES, JOBS, {"a": {}, "b": {}}, ["b"])) == ["b"]


@pytest.fixture
def runner():
    register_commands()
    return CliRunner()


def _fake(name, force=False):
    return {
        "nodes": NODES,
        "jobs": {"jobs": JOBS},
        "partitions": {"a": {"State": "UP"}},
    }[name]


def test_cli(runner):
    with patch("slurm_cli.utils.resources.Resource.cached_resource", side_effect=_fake):
        r = runner.invoke(main, ["pstats", "--users", "--states"])
        assert r.exit_code == 0, r.output
        assert "Partition statistics" in r.output and "u1" in r.output
        r = runner.invoke(main, ["pstats", "--json"])
        assert json.loads(r.output)["a"]["nodes"]["total"] == 3
        r = runner.invoke(main, ["pstats", "--csv"])
        assert r.output.splitlines()[1].startswith("a;UP;3;")


def test_format_option(runner):
    with patch("slurm_cli.utils.resources.Resource.cached_resource", side_effect=_fake):
        r = runner.invoke(
            main,
            ["pstats", "-o", "{name:-6}|{nodes_idle:+3}|{cpu_free}|{jobs_pending}"],
        )
        assert r.exit_code == 0, r.output
        assert "a     |  1|13|1" in r.output
        r = runner.invoke(
            main, ["pstats", "--csv", "-o", "pstats.columns=name,gpu_total"]
        )
        assert r.output.splitlines() == ["Partition;gpu_total", "a;8", "b;4"]
        r = runner.invoke(main, ["pstats", "-o", "help"])
        assert "jobs_pending" in r.output


def test_user_stats(runner):
    from slurm_cli.utils.partition_stats import user_stats

    u = user_stats(JOBS)
    assert u["u1"]["total"]["running"] == 1 and u["u1"]["total"]["pending"] == 1
    b = u["u1"]["partitions"]["b"]
    assert (b["running"], b["pending"], b["other"], b["nodes_pending"]) == (0, 1, 0, 2)
    assert (
        u["u1"]["total"]["nodes_running"] == 2 and u["u1"]["total"]["gpus_pending"] == 2
    )
    assert list(user_stats(JOBS, ["b"])) == ["u1", "u2"]
    assert "u2" not in user_stats(JOBS, ["a"])
    with patch("slurm_cli.utils.resources.Resource.cached_resource", side_effect=_fake):
        r = runner.invoke(main, ["pstats", "--by-user"], env={"COLUMNS": "200"})
        assert r.exit_code == 0, r.output
        assert "u1" in r.output and "1/1/0" in r.output
        r = runner.invoke(main, ["pstats", "-U", "--json"])
        assert json.loads(r.output)["u2"]["total"]["other"] == 1


def test_user_format(runner):
    with patch("slurm_cli.utils.resources.Resource.cached_resource", side_effect=_fake):
        r = runner.invoke(
            main, ["pstats", "-U", "-o", "{name:-4}|{jobs_pending}|{partitions}"]
        )
        assert "u1  |1|a:1/1/0 b:0/1/0" in r.output
        r = runner.invoke(
            main, ["pstats", "-U", "--csv", "-o", "pstats.columns=name,b"]
        )
        assert r.output.splitlines() == ["User;b", "u1;0/1/0", "u2;0/0/1"]
        r = runner.invoke(main, ["pstats", "-o", "help"])
        assert "--by-user" in r.output


def test_user_account_counts(runner):
    with patch("slurm_cli.utils.resources.Resource.cached_resource", side_effect=_fake):
        r = runner.invoke(
            main,
            [
                "pstats",
                "--csv",
                "-o",
                "pstats.columns=name,users_total,users_running,users_pending,users_other,"
                "accounts_total,accounts_other",
            ],
        )
        assert r.output.splitlines()[1:] == ["a;1;1;1;0;1;0", "b;2;0;1;1;2;1"]


def test_user_partition_pairs(runner):
    with patch("slurm_cli.utils.resources.Resource.cached_resource", side_effect=_fake):
        r = runner.invoke(
            main,
            [
                "pstats",
                "-U",
                "--csv",
                "-o",
                "pstats.columns=partition,name,jobs,nodes_running,nodes_pending,gpus_pending",
            ],
        )
        assert r.exit_code == 0, r.output
        assert r.output.splitlines()[1:] == [
            "a;u1;1/1/2;2;2;2",
            "b;u1;0/1/1;0;2;2",
            "b;u2;0/0/1;0;0;0",
        ]
