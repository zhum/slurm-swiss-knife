"""Regression checks for exclusions, resource names, cache expiry and help."""

import json
import os
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features, job_filter, node_filter
from slurm_cli.utils.resources import Resource


@pytest.mark.parametrize("excluded", [[], ["2"]])
def test_exclusion_only_jobs_start_with_all_even_when_no_matches(excluded):
    with (
        patch.object(job_filter, "resolve_job_filter", return_value=excluded),
        patch.object(job_filter, "_get_all_jobs", return_value=["1", "2"]),
    ):
        assert job_filter.resolve_job_filters(["not:user=absent"])[0] == {
            "1",
            "2",
        } - set(excluded)


@pytest.mark.parametrize("excluded", ["", "n2"])
def test_exclusion_only_nodes_start_with_all_even_when_no_matches(excluded):
    with (
        patch.object(node_filter, "resolve_node_filter", return_value=excluded),
        patch.object(node_filter, "_get_all_nodes", return_value={"n1", "n2"}),
    ):
        assert node_filter.resolve_node_filters(["not:partition=absent"])[0] == {
            "n1",
            "n2",
        } - ({excluded} if excluded else set())


@pytest.mark.parametrize("kind", ["accounts", "users", "qos"])
@pytest.mark.parametrize("names", [[], ["alice", "bob"]])
def test_accounting_name_lists_keep_native_json_shape(
    monkeypatch, tmp_path, kind, names
):
    monkeypatch.setattr(features, "_identity", lambda: {"cluster": "test"})
    monkeypatch.setitem(Resource.CACHE_FILES, kind, str(tmp_path / "data.json"))
    monkeypatch.setitem(Resource.CACHE_LIST_FILES, kind, str(tmp_path / "names.list"))
    payload = {kind: [{"name": name} for name in names], "errors": [], "meta": {}}
    with patch.object(Resource, "run_cmd_json", return_value=payload) as native:
        assert Resource.cached_resource(kind) == payload
        assert Resource.cached_resource_list(kind) == names
        native.assert_called_once()


@pytest.mark.parametrize("age,expected_reads", [(29, 1), (30, 2), (31, 2)])
def test_name_lists_use_resource_timeout(monkeypatch, tmp_path, age, expected_reads):
    monkeypatch.setattr(features, "_identity", lambda: {"cluster": "test"})
    monkeypatch.setitem(Resource.CACHE_FILES, "nodes", str(tmp_path / "nodes.json"))
    monkeypatch.setitem(
        Resource.CACHE_LIST_FILES, "nodes", str(tmp_path / "nodes.list")
    )
    monkeypatch.setitem(Resource.CACHE_TIMEOUTS, "nodes", 30)
    with patch.object(
        Resource,
        "run_cmd_json",
        side_effect=[{"nodes": [{"name": "old"}]}, {"nodes": [{"name": "new"}]}],
    ) as native:
        assert Resource.cached_resource_list("nodes") == ["old"]
        for list_file in (False, True):
            os.utime(Resource.cache_path("nodes", list_file=list_file), (1000, 1000))
        with patch("slurm_cli.utils.resources.time.time", return_value=1000 + age):
            expected = "new" if expected_reads == 2 else "old"
            assert Resource.cached_resource_list("nodes") == [expected]
        assert native.call_count == expected_reads
        with open(Resource.cache_path("nodes")) as stream:
            assert list(json.load(stream)) == [expected]


@pytest.mark.parametrize("kind", ["nodes", "reservations"])
def test_expired_name_lists_clear_records_removed_from_cluster(
    monkeypatch, tmp_path, kind
):
    monkeypatch.setattr(features, "_identity", lambda: {"cluster": "test"})
    monkeypatch.setitem(Resource.CACHE_FILES, kind, str(tmp_path / "data.json"))
    monkeypatch.setitem(Resource.CACHE_LIST_FILES, kind, str(tmp_path / "names.list"))
    with patch.object(
        Resource,
        "run_cmd_json",
        side_effect=[{kind: [{"name": "removed"}]}, {kind: []}],
    ) as native:
        assert Resource.cached_resource_list(kind) == ["removed"]
        for list_file in (False, True):
            os.utime(Resource.cache_path(kind, list_file=list_file), (0, 0))
        assert Resource.cached_resource_list(kind) == []
        assert Resource.cached_resource_list(kind) == []
        assert native.call_count == 2


@pytest.mark.parametrize(
    "action,resource,needle",
    [
        ("show", "nodes", "Syntax:"),
        ("update", "partitions", "state="),
        ("create", "users", "Syntax:"),
        ("sho", "node", "Syntax:"),
    ],
)
def test_two_word_resource_help_is_local(action, resource, needle):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["help", action, resource])
    assert result.exit_code == 0, result.output
    assert needle in result.output
    assert "Unknown command" not in result.output
    native.assert_not_called()
