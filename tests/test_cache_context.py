"""Resource and completion caches must follow the current cluster context."""

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.autocomplete_helpers import get_common_autocomplete_functions
from slurm_cli.utils.resources import Resource


@pytest.fixture
def scoped_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(Resource, "CACHE_DIR", str(tmp_path) + "/")
    monkeypatch.setattr(
        Resource, "CACHE_FILES", {"nodes": str(tmp_path / "slurm_cli_nodes.json")}
    )
    monkeypatch.setattr(
        Resource, "CACHE_LIST_FILES", {"nodes": str(tmp_path / "slurm_cli_nodes.list")}
    )
    monkeypatch.setattr(
        features,
        "_identity",
        lambda: {"config": os.environ.get("SLURM_CONF", "default")},
    )
    return tmp_path


def test_data_and_lists_follow_cluster_changes(scoped_cache, monkeypatch):
    def fetch(argv):
        name = os.environ["SLURM_CONF"]
        return {"nodes": [{"name": name, "state": ["IDLE"]}]}

    with patch.object(Resource, "run_cmd_json", side_effect=fetch) as native:
        for cluster in ("cluster-A", "cluster-B", "cluster-A"):
            monkeypatch.setenv("SLURM_CONF", cluster)
            assert set(Resource.cached_resource("nodes")) == {cluster}
            assert Resource.cached_resource_list("nodes") == [cluster]
        assert native.call_count == 2


def test_unscoped_legacy_cache_is_not_reused(scoped_cache, monkeypatch):
    (scoped_cache / "slurm_cli_nodes.json").write_text(
        json.dumps({"wrong-cluster": {}})
    )
    (scoped_cache / "slurm_cli_nodes.list").write_text('["wrong-cluster"]')
    monkeypatch.setenv("SLURM_CONF", "cluster-B")
    with patch.object(
        Resource, "run_cmd_json", return_value={"nodes": [{"name": "right-cluster"}]}
    ) as native:
        assert set(Resource.cached_resource("nodes")) == {"right-cluster"}
        assert Resource.cached_resource_list("nodes") == ["right-cluster"]
        native.assert_called_once()


def test_hidden_completion_cache_path_follows_context_without_probing(
    scoped_cache, monkeypatch
):
    directories = []
    with patch.object(
        features, "get_features", side_effect=AssertionError("must not probe")
    ):
        for cluster in ("cluster-A", "cluster-B"):
            monkeypatch.setenv("SLURM_CONF", cluster)
            result = CliRunner().invoke(main, ["_cache-dir"])
            assert result.exit_code == 0, result.output
            directory = Path(result.output.strip())
            assert directory.is_dir()
            assert directory.stat().st_mode & 0o777 == 0o700
            directories.append(directory)
    assert directories[0] != directories[1]


def test_bash_completion_rechecks_cache_context(scoped_cache, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    code = (
        get_common_autocomplete_functions()
        + """
slurm-cli() { printf '%s\n' "$CURRENT_CACHE"; }
COMP_WORDS=(slurm-cli show nodes)
CURRENT_CACHE="$A_CACHE"
_slurm_cache_context
printf '%s\n' "$_SLURM_CACHE_DIR"
CURRENT_CACHE="$B_CACHE"
_slurm_cache_context
printf '%s\n' "$_SLURM_CACHE_DIR"
"""
    )
    result = subprocess.run(
        ["bash", "-c", code],
        capture_output=True,
        text=True,
        env={**os.environ, "A_CACHE": str(a), "B_CACHE": str(b)},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(a), str(b)]


def test_events_cache_follows_cluster_changes(scoped_cache, monkeypatch, capsys):
    from slurm_cli.utils import events

    monkeypatch.setattr(
        events, "EVENTS_JSON_CACHE_FILE", str(scoped_cache / "events.json")
    )
    with patch.object(
        events.Event,
        "_fetch_events",
        side_effect=lambda _: [{"cluster": os.environ["SLURM_CONF"], "node": "node1"}],
    ) as fetch:
        for cluster in ("cluster-A", "cluster-B", "cluster-A"):
            monkeypatch.setenv("SLURM_CONF", cluster)
            events.Event.show(style="json")
            assert json.loads(capsys.readouterr().out)[0]["cluster"] == cluster
        assert fetch.call_count == 2
