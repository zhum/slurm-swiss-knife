"""Tests for the auser / aaccount filters."""

import json
from unittest.mock import patch

from click.testing import CliRunner

from slurm_cli.cli import main, register_commands
from slurm_cli.utils.active import active_accounts, active_users

JOBS = {
    "jobs": [
        {"user_name": "ann", "job_state": ["COMPLETED"]},
        {"user_name": "bob", "job_state": ["PENDING"]},
        {"user_name": ""},
    ]
}
ASSOCS = {
    "associations": [
        {"account": "root", "user": ""},  # account row, no user
        {"account": "a1", "user": "ann"},
        {"account": "a2", "user": "bob"},
        {"account": "a3", "user": "carl"},  # carl has no jobs
    ]
}


def fake_cache(name, force=False):
    return {"jobs": JOBS, "associations": ASSOCS}.get(name, {})


def test_active_sets():
    with patch(
        "slurm_cli.utils.resources.Resource.cached_resource", side_effect=fake_cache
    ):
        assert active_users() == {"ann", "bob"}
        assert active_accounts() == {"a1", "a2"}


def _sacctmgr(kind, names):
    out = json.dumps({kind: [{"name": n} for n in names]})
    return type("R", (), {"stdout": out, "stderr": "", "returncode": 0})()


def test_show_auser_and_aaccount():
    register_commands()
    runner = CliRunner()
    with (
        patch(
            "slurm_cli.utils.resources.Resource.cached_resource", side_effect=fake_cache
        ),
        patch("subprocess.run") as run,
    ):
        run.return_value = _sacctmgr("users", ["ann", "bob", "carl"])
        r = runner.invoke(main, ["--json", "show", "users", "auser"])
        assert [u["name"] for u in json.loads(r.output)["users"]] == ["ann", "bob"]
        run.return_value = _sacctmgr("accounts", ["root", "a1", "a2", "a3"])
        r = runner.invoke(main, ["--json", "show", "accounts", "aaccount"])
        assert [a["name"] for a in json.loads(r.output)["accounts"]] == ["a1", "a2"]
