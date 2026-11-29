"""Malformed item isolation (D-025, spec event-ingestion)."""
import json
from datetime import UTC, datetime

import pytest

from alerts.models import Category, Event, Severity, SourceSetting
from alerts.pipeline import ingest
from alerts.sources.base import BadItem, NormalisedEvent
from alerts.sources.fixture import FixtureNewsSource
from alerts.sources.usgs import DEFAULT_PATH, UsgsSource

pytestmark = pytest.mark.django_db


def feature(fid, title="M 5.0 - somewhere", mag=5.0):
    props = {"mag": mag, "place": "somewhere", "time": 1795941497301, "url": "", "title": title}
    if title is None:
        del props["title"]
    return {"type": "Feature", "properties": props, "geometry": None, "id": fid}


def usgs_file(tmp_path, features):
    p = tmp_path / "usgs.geojson"
    p.write_text(json.dumps({"features": features}))
    return p


def test_usgs_one_malformed_item_among_valid_ones(tmp_path):
    path = usgs_file(tmp_path, [feature("a1"), feature("b2", title=None), feature("c3")])
    report = ingest([UsgsSource(path)])
    assert set(Event.objects.filter(source="usgs").values_list("external_id", flat=True)) == {"a1", "c3"}
    assert report.bad_items == {"usgs": 1}
    assert report.created == 2 and report.errors == {}
    err = SourceSetting.objects.get(key="usgs").last_error
    assert "1 bad item(s) skipped" in err and "b2" in err and "title" in err


def test_fixture_unparseable_timestamp_counted_not_stored(tmp_path):
    items = [
        {"id": "n1", "title": "ok one", "published_at": "2026-11-29T06:00:00Z", "priority": "routine"},
        {"id": "n2", "title": "bad time", "published_at": "not-a-date", "priority": "routine"},
        {"id": "n3", "title": "ok two", "published_at": "2026-11-29T07:00:00Z", "priority": "major"},
    ]
    p = tmp_path / "news.json"
    p.write_text(json.dumps(items))
    report = ingest([FixtureNewsSource(p)])
    assert set(Event.objects.filter(source="fixture_news").values_list("external_id", flat=True)) == {"n1", "n3"}
    assert report.bad_items == {"fixture_news": 1}


def test_fixture_bad_item_without_id_uses_index(tmp_path):
    p = tmp_path / "news.json"
    p.write_text(json.dumps([{"title": "no id", "published_at": "2026-11-29T06:00:00Z"}, "not a dict"]))
    bad = [x for x in FixtureNewsSource(p).fetch() if isinstance(x, BadItem)]
    assert [b.ref for b in bad] == ["0", "1"]


def test_storing_one_item_fails_others_still_stored(monkeypatch):
    from django.db import DatabaseError

    from alerts import pipeline

    real = pipeline._upsert

    def flaky(source, item, report):
        if item.external_id == "boom":
            raise DatabaseError("disk I/O error")
        return real(source, item, report)

    class Src:
        key, category = "s", Category.DISASTERS

        def fetch(self):
            for ext in ("one", "boom", "two"):
                yield NormalisedEvent(ext, Category.DISASTERS, "t", "", "", datetime(2026, 1, 1, tzinfo=UTC), Severity.MINOR, {})

    monkeypatch.setattr(pipeline, "_upsert", flaky)
    report = ingest([Src()])
    assert set(Event.objects.values_list("external_id", flat=True)) == {"one", "two"}
    assert report.bad_items == {"s": 1}
    assert "boom" in SourceSetting.objects.get(key="s").last_error


def test_clean_run_clears_bad_item_error(tmp_path):
    path = usgs_file(tmp_path, [feature("a1"), feature("b2", title=None)])
    ingest([UsgsSource(path)])
    assert SourceSetting.objects.get(key="usgs").last_error
    report = ingest([UsgsSource(DEFAULT_PATH)])
    assert SourceSetting.objects.get(key="usgs").last_error == ""
    assert report.bad_items == {}


def test_bad_item_error_is_masked(tmp_path):
    p = tmp_path / "news.json"
    p.write_text(json.dumps([{"id": "https://hooks.slack.com/services/T0/B0/SECRET", "title": "x", "published_at": "nope"}]))
    ingest([FixtureNewsSource(p)])
    assert "SECRET" not in SourceSetting.objects.get(key="fixture_news").last_error


def test_ingest_command_and_admin_message_show_bad_items(tmp_path, admin_client):
    from io import StringIO

    from django.core.management import call_command
    from django.urls import reverse

    from alerts.sources.registry import get_source

    p = tmp_path / "news.json"
    p.write_text(json.dumps([{"id": "n2", "title": "bad", "published_at": "nope"}]))
    src = get_source("fixture_news")
    src.path = p
    try:
        out = StringIO()
        call_command("ingest", "--once", stdout=out)
        assert "bad items fixture_news: 1" in out.getvalue()
        ingest([])
        s = SourceSetting.objects.get(key="fixture_news")
        r = admin_client.post(
            reverse("admin:alerts_sourcesetting_changelist"),
            {"action": "ingest_now", "_selected_action": [s.pk]},
            follow=True,
        )
        assert "fixture_news: 1 bad item(s) skipped" in r.content.decode()
    finally:
        src.path = type(src)().path
