"""Event caches must respect query identity, expiry and explicit refresh."""

import io
import json
import os
from contextlib import redirect_stdout
from unittest.mock import patch

import pytest

from slurm_cli.utils import events, features
from slurm_cli.utils.resources import Resource


@pytest.fixture
def event_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(events, "EVENTS_JSON_CACHE_FILE", str(tmp_path / "events.json"))
    monkeypatch.setattr(features, "_identity", lambda: {"cluster": "test"})
    monkeypatch.setattr(Resource, "CACHE_TIMEOUT", 600)
    return tmp_path


def show(field, **kwargs):
    out = io.StringIO()
    with redirect_stdout(out):
        events.Event.show(field=field, style="json", **kwargs)
    return out.getvalue()


def test_different_native_queries_do_not_share_results(event_cache):
    def fetch(filters):
        normalized = {key.lower(): value for key, value in filters.items()}
        return [
            {
                "node": normalized.get("nodes", "n1"),
                "reason": normalized.get("start", "default"),
                "start": normalized.get("start", "default"),
            }
        ]

    with patch.object(events.Event, "_fetch_events", side_effect=fetch) as native:
        for field in (
            "Nodes=n1 Start=2026-01-01",
            "Nodes=n2 Start=2026-01-01",
            "Nodes=n1 Start=2026-02-01",
        ):
            expected = dict(part.split("=", 1) for part in field.split())
            record = json.loads(show(field))[0]
            assert record == {
                "node": expected["Nodes"],
                "reason": expected["Start"],
                "start": expected["Start"],
            }
        assert native.call_count == 3


def test_query_order_and_key_case_reuse_fresh_cache(event_cache):
    with patch.object(
        events.Event,
        "_fetch_events",
        return_value=[{"node": "n1", "start": "2026-01-01"}],
    ) as native:
        assert json.loads(show("Nodes=n1 Start=2026-01-01"))[0]["node"] == "n1"
        assert json.loads(show("start=2026-01-01 nodes=n1"))[0]["node"] == "n1"
        native.assert_called_once()


def test_expired_event_cache_refreshes(event_cache):
    with patch.object(
        events.Event,
        "_fetch_events",
        side_effect=[
            [{"node": "n1", "reason": "old"}],
            [{"node": "n1", "reason": "new"}],
        ],
    ) as native:
        show("Nodes=n1")
        for path in event_cache.rglob("*.json"):
            os.utime(path, (0, 0))
        assert json.loads(show("Nodes=n1"))[0]["reason"] == "new"
        assert native.call_count == 2


def test_empty_result_is_cached_until_expiry(event_cache):
    with patch.object(events.Event, "_fetch_events", return_value=[]) as native:
        assert "No events" in show("Nodes=n1")
        assert "No events" in show("Nodes=n1")
        native.assert_called_once()


def test_force_update_bypasses_fresh_event_cache(event_cache):
    with patch.object(
        events.Event, "_fetch_events", return_value=[{"node": "n1"}]
    ) as native:
        show("Nodes=n1")
        show("Nodes=n1", force_cache_update=True)
        assert native.call_count == 2


@pytest.mark.parametrize("field", ["CondFlags=Open", "condflags=open"])
def test_open_events_always_query_live(event_cache, field):
    with patch.object(
        events.Event, "_fetch_events", return_value=[{"node": "n1"}]
    ) as native:
        show(field)
        show(field)
        assert native.call_count == 2
        assert not list(event_cache.rglob("*.json"))


def test_damaged_event_cache_refreshes(event_cache):
    with patch.object(
        events.Event, "_fetch_events", return_value=[{"node": "n1"}]
    ) as native:
        show("Nodes=n1")
        for path in event_cache.rglob("*.json"):
            path.write_text('{"events":[')
        assert json.loads(show("Nodes=n1"))[0]["node"] == "n1"
        assert native.call_count == 2
