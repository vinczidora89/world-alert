import dataclasses
import io
import json
import urllib.request
from datetime import UTC, datetime

import pytest

from alerts.models import Category, Severity
from alerts.sources.base import NormalisedEvent
from alerts.sources.fixture import (
    FixtureDisastersSource,
    FixtureMarketsSource,
    FixtureNewsSource,
)
from alerts.sources.usgs import DEFAULT_PATH, UsgsSource, severity_for_magnitude

FIX = DEFAULT_PATH.parent


# ---- registry (2.1)
class Dummy:
    key = "dummy"
    category = Category.NEWS

    def fetch(self):
        return []


def test_builtins_registered(source_registry):
    keys = {s.key for s in source_registry.all_sources()}
    assert keys == {"usgs", "fixture_news", "fixture_markets", "fixture_disasters"}


def test_register_get_all(source_registry):
    d = Dummy()
    source_registry.register_source(d)
    assert source_registry.get_source("dummy") is d
    assert d in source_registry.all_sources()


def test_duplicate_key_raises(source_registry):
    source_registry.register_source(Dummy())
    with pytest.raises(ValueError):
        source_registry.register_source(Dummy())


def test_unknown_key_raises(source_registry):
    with pytest.raises(KeyError):
        source_registry.get_source("nope")


def test_registry_restored_after_test(source_registry):
    # the previous tests registered "dummy"; the fixture must have removed it
    assert "dummy" not in {s.key for s in source_registry.all_sources()}


def test_normalised_event_is_frozen():
    ev = NormalisedEvent("1", Category.NEWS, "t", "", "", datetime.now(UTC), Severity.MINOR, {})
    with pytest.raises(dataclasses.FrozenInstanceError):
        ev.title = "x"


# ---- fixture sources (2.2)
def sev(source):
    return [e.severity for e in source.fetch()]


def test_news_priorities():
    events = list(FixtureNewsSource().fetch())
    assert [e.severity for e in events][:4] == [1, 2, 3, 4]
    assert {e.category for e in events} == {Category.NEWS}
    assert all(e.occurred_at.tzinfo is not None for e in events)


def test_disaster_alert_levels():
    events = list(FixtureDisastersSource().fetch())
    assert [e.severity for e in events] == [1, 2, 3, 4]
    assert {e.category for e in events} == {Category.DISASTERS}


def test_market_moves_use_absolute_value():
    events = list(FixtureMarketsSource().fetch())
    assert [e.raw["change_pct"] for e in events] == [1.9, -2.0, 5.0, -10.0]
    assert [e.severity for e in events] == [1, 2, 3, 4]
    assert {e.category for e in events} == {Category.MARKETS}


@pytest.mark.parametrize(
    "pct,expected",
    [(0, 1), (1.99, 1), (2, 2), (-4.99, 2), (4.99, 2), (5, 3), (-9.99, 3), (10, 4), (-25, 4)],
)
def test_market_boundaries(pct, expected):
    assert FixtureMarketsSource.severity_for(pct) == expected


@pytest.mark.parametrize("bad", [None, "abc"])
def test_market_unknown_value_is_minor(bad):
    assert FixtureMarketsSource.severity_for(bad) == Severity.MINOR


def test_unknown_enum_maps_to_minor_and_is_logged(tmp_path, caplog):
    p = tmp_path / "news.json"
    p.write_text(json.dumps([
        {"id": "x", "title": "t", "published_at": "2026-11-29T00:00:00Z", "priority": "apocalyptic"},
        {"id": "y", "title": "t", "published_at": "2026-11-29T00:00:00Z"},
    ]))
    with caplog.at_level("WARNING"):
        assert sev(FixtureNewsSource(p)) == [1, 1]
    assert "apocalyptic" in caplog.text


def test_unknown_alert_level_is_minor(tmp_path):
    p = tmp_path / "d.json"
    p.write_text(json.dumps([{"id": "x", "title": "t", "at": "2026-11-29T00:00:00Z", "alert_level": "purple"}]))
    assert sev(FixtureDisastersSource(p)) == [1]


def test_fixture_files_cover_every_level():
    for src in (FixtureNewsSource(), FixtureMarketsSource(), FixtureDisastersSource()):
        assert set(sev(src)) == {1, 2, 3, 4}


# ---- USGS (2.3)
@pytest.mark.parametrize(
    "mag,expected",
    [(None, 1), (4.5, 1), (4.6, 1), (4.99, 1), (5.0, 2), (5.99, 2), (6.0, 3), (6.7, 3), (6.99, 3), (7.0, 4), (8.8, 4)],
)
def test_usgs_magnitude_boundaries(mag, expected):
    assert severity_for_magnitude(mag) == expected


def _feature_collection(*mags):
    return {"type": "FeatureCollection", "features": [
        {"id": f"t{i}", "properties": {"mag": m, "title": f"M {m}", "place": "p", "url": "u", "time": 1_700_000_000_000}}
        for i, m in enumerate(mags)
    ]}


def test_usgs_synthetic_levels_incl_7_0_and_null(tmp_path):
    p = tmp_path / "f.geojson"
    p.write_text(json.dumps(_feature_collection(4.6, 5.0, 6.7, 7.0, None)))
    events = list(UsgsSource(p).fetch())
    assert [e.severity for e in events] == [1, 2, 3, 4, 1]
    assert {e.category for e in events} == {Category.DISASTERS}


def test_recorded_payload_parses_fully():
    events = list(UsgsSource().fetch())
    assert len(events) == 20
    assert len({e.external_id for e in events}) == 20
    e = next(e for e in events if e.external_id == "us6000ueaf")
    assert e.title == "M 4.6 - 59 km NE of Lae, Papua New Guinea"
    assert e.occurred_at == datetime.fromtimestamp(1795941497301 / 1000, tz=UTC)
    assert e.occurred_at.utcoffset().total_seconds() == 0
    assert e.url.startswith("https://earthquake.usgs.gov/")
    assert e.summary == "59 km NE of Lae, Papua New Guinea"
    assert e.raw["id"] == "us6000ueaf"


def test_recorded_payload_only_yelizovo_alerts_at_default_threshold():
    events = list(UsgsSource().fetch())
    assert [e.title for e in events if e.severity >= 3] == ["M 6.7 - 62 km NNW of Yelizovo, Russia"]
    assert max(e.severity for e in events) == 3  # recording has no M7.0+


def test_fixture_copy_identical_to_evidence():
    from pathlib import Path

    ev = Path(__file__).resolve().parent.parent / "documents/planning/evidence/usgs-4.5_day-2026-11-29.geojson"
    assert DEFAULT_PATH.read_bytes() == ev.read_bytes()


def test_revised_fixture_upgrades_us6000ue4w():
    old = next(e for e in UsgsSource().fetch() if e.external_id == "us6000ue4w")
    new = list(UsgsSource(FIX / "usgs-revised.geojson").fetch())
    assert len(new) == 1 and new[0].external_id == "us6000ue4w"
    assert (old.severity, new[0].severity) == (2, 3)
    assert new[0].raw["properties"]["updated"] > old.raw["properties"]["updated"]


# ---- live flag (2.4)
class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_default_makes_no_network_call(monkeypatch, settings):
    settings.WORLD_ALERT_USGS_LIVE = False

    def boom(*a, **k):
        raise AssertionError("network call")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert len(list(UsgsSource().fetch())) == 20


def test_live_flag_requests_configured_url(monkeypatch, settings):
    settings.WORLD_ALERT_USGS_LIVE = True
    settings.WORLD_ALERT_USGS_URL = "https://feed.test/x.geojson"
    settings.WORLD_ALERT_HTTP_TIMEOUT = 2.5
    calls = []

    def fake(url, timeout=None):
        calls.append((url, timeout))
        return FakeResponse(json.dumps(_feature_collection(7.2)).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    events = list(UsgsSource().fetch())
    assert calls == [("https://feed.test/x.geojson", 2.5)]
    assert [(e.external_id, e.severity) for e in events] == [("t0", 4)]


def test_explicit_path_ignores_live_flag(monkeypatch, settings):
    settings.WORLD_ALERT_USGS_LIVE = True
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("network call"))
    assert len(list(UsgsSource(FIX / "usgs-revised.geojson").fetch())) == 1


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://earthquake.usgs.gov/x.geojson", "ftp://x/y"])
def test_live_url_must_be_https(monkeypatch, settings, url):
    """C-029 (bandit B310): a non-https WORLD_ALERT_USGS_URL is never opened."""
    settings.WORLD_ALERT_USGS_LIVE = True
    settings.WORLD_ALERT_USGS_URL = url
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("opened a non-https URL"))
    with pytest.raises(ValueError, match="https"):
        list(UsgsSource().fetch())
