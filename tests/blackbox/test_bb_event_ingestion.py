"""Black-box acceptance tests: event-ingestion (spec/specs/event-ingestion/spec.md)."""

import io
import json
from pathlib import Path

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def _fixtures_dir():
    from django.apps import apps

    return Path(apps.get_app_config("alerts").path) / "fixtures"


def _disaster_level(item):
    return {"green": 1, "yellow": 2, "orange": 3, "red": 4}.get(item.get("alert_level"), 1)


def _market_level(item):
    v = abs(float(item["change_pct"]))
    if v < 2:
        return 1
    if v < 5:
        return 2
    if v < 10:
        return 3
    return 4


def _news_level(item):
    return {"routine": 1, "notable": 2, "major": 3, "breaking": 4}.get(item.get("priority"), 1)


# ---------------------------------------------------------------------------
# Requirement: Normalised severity scale
# ---------------------------------------------------------------------------

def test_usgs_magnitude_maps_to_severity(tmp_path, pipeline, m, usgs_from, bb):
    """Scenario: USGS magnitude maps to severity."""
    path = bb.write_usgs(tmp_path / "q.geojson", [
        bb.usgs_feature("bbq46", 4.6),
        bb.usgs_feature("bbq50", 5.0),
        bb.usgs_feature("bbq67", 6.7),
        bb.usgs_feature("bbq70", 7.0),
    ])
    pipeline.ingest([usgs_from(path)])
    got = {e.external_id: e for e in m.Event.objects.filter(source="usgs")}
    assert {k: got[k].severity for k in ("bbq46", "bbq50", "bbq67", "bbq70")} == {
        "bbq46": 1, "bbq50": 2, "bbq67": 3, "bbq70": 4,
    }
    assert {got[k].category for k in got} == {"disasters"}


def test_usgs_half_open_boundaries(tmp_path, pipeline, m, usgs_from, bb):
    """Scenario: USGS magnitude maps to severity (boundaries are half-open, design §5)."""
    path = bb.write_usgs(tmp_path / "q.geojson", [
        bb.usgs_feature("b499", 4.99),
        bb.usgs_feature("b599", 5.99),
        bb.usgs_feature("b600", 6.0),
        bb.usgs_feature("b699", 6.99),
    ])
    pipeline.ingest([usgs_from(path)])
    sev = {e.external_id: e.severity for e in m.Event.objects.filter(source="usgs")}
    assert sev == {"b499": 1, "b599": 2, "b600": 3, "b699": 3}


def test_usgs_event_with_no_magnitude(tmp_path, pipeline, m, usgs_from, bb):
    """Scenario: USGS event with no magnitude."""
    path = bb.write_usgs(tmp_path / "q.geojson", [bb.usgs_feature("bbnull", None, title="M ? - nowhere")])
    pipeline.ingest([usgs_from(path)])
    ev = m.Event.objects.get(source="usgs", external_id="bbnull")
    assert ev.severity == 1


def test_disaster_fixture_alert_level_maps_to_severity(tmp_path, pipeline, m, fixture_source_from):
    """Scenario: Disaster fixture alert level maps to severity."""
    items = [
        {"id": f"bbd-{lvl}", "kind": "flood", "title": f"Flood {lvl}", "summary": "s",
         "url": "https://example.com/d", "at": "2026-11-29T10:00:00Z", "alert_level": lvl}
        for lvl in ("green", "yellow", "orange", "red")
    ]
    p = tmp_path / "disasters.json"
    p.write_text(json.dumps(items), encoding="utf-8")
    pipeline.ingest([fixture_source_from("fixture_disasters", p)])
    # AMBIGUITY: external_id for fixture items is assumed to be the item's `id`.
    sev = {e.external_id: e.severity for e in m.Event.objects.filter(source="fixture_disasters")}
    assert sev == {"bbd-green": 1, "bbd-yellow": 2, "bbd-orange": 3, "bbd-red": 4}


def test_market_fixture_move_maps_to_severity_using_absolute_value(tmp_path, pipeline, m, fixture_source_from):
    """Scenario: Market fixture move maps to severity using the absolute value."""
    moves = {"bbm-a": 1.9, "bbm-b": -2.0, "bbm-c": 5.0, "bbm-d": -10.0}
    items = [
        {"id": k, "symbol": "BB", "title": f"BB moves {v}%", "change_pct": v,
         "url": "https://example.com/m", "at": "2026-11-29T10:00:00Z"}
        for k, v in moves.items()
    ]
    p = tmp_path / "markets.json"
    p.write_text(json.dumps(items), encoding="utf-8")
    pipeline.ingest([fixture_source_from("fixture_markets", p)])
    evs = {e.external_id: e for e in m.Event.objects.filter(source="fixture_markets")}
    assert {k: evs[k].severity for k in moves} == {"bbm-a": 1, "bbm-b": 2, "bbm-c": 3, "bbm-d": 4}
    assert {e.category for e in evs.values()} == {"markets"}


def test_news_fixture_priority_maps_to_severity(tmp_path, pipeline, m, fixture_source_from):
    """Scenario: News fixture priority maps to severity."""
    items = [
        {"id": f"bbn-{p}", "title": f"News {p}", "summary": "s", "url": "https://example.com/n",
         "published_at": "2026-11-29T10:00:00Z", "priority": p}
        for p in ("routine", "notable", "major", "breaking")
    ]
    path = tmp_path / "news.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    pipeline.ingest([fixture_source_from("fixture_news", path)])
    evs = {e.external_id: e for e in m.Event.objects.filter(source="fixture_news")}
    assert {k: evs[k].severity for k in evs} == {
        "bbn-routine": 1, "bbn-notable": 2, "bbn-major": 3, "bbn-breaking": 4,
    }
    assert {e.category for e in evs.values()} == {"news"}


def test_unknown_enum_value_maps_to_minor(tmp_path, pipeline, m, fixture_source_from):
    """Scenario: News fixture priority maps to severity (unknown values map to 1, design §5)."""
    items = [{"id": "bbn-x", "title": "News ?", "summary": "s", "url": "https://example.com/n",
              "published_at": "2026-11-29T10:00:00Z", "priority": "apocalyptic"}]
    path = tmp_path / "news.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    pipeline.ingest([fixture_source_from("fixture_news", path)])
    assert m.Event.objects.get(source="fixture_news", external_id="bbn-x").severity == 1


@pytest.mark.parametrize("filename,source_key,category,level", [
    ("disasters.json", "fixture_disasters", "disasters", _disaster_level),
    ("markets.json", "fixture_markets", "markets", _market_level),
    ("news.json", "fixture_news", "news", _news_level),
])
def test_shipped_fixture_severities_follow_mapping_table(pipeline, m, filename, source_key, category, level):
    """Scenario: Disaster/Market/News fixture maps to severity (shipped fixture files, design §5)."""
    items = json.loads((_fixtures_dir() / filename).read_text(encoding="utf-8"))
    pipeline.ingest()
    stored = {e.external_id: e for e in m.Event.objects.filter(source=source_key)}
    assert stored, f"no events stored for {source_key}"
    expected_levels = set()
    for item in items:
        ev = stored.get(str(item.get("id")))
        if ev is None:
            continue  # e.g. a deliberately malformed item
        assert ev.category == category
        assert ev.severity == level(item), item
        expected_levels.add(ev.severity)
    # design §5: each fixture file contains at least one item per severity level
    assert expected_levels == {1, 2, 3, 4}


# ---------------------------------------------------------------------------
# Requirement: Recorded USGS payload is parsed as real data
# ---------------------------------------------------------------------------

def test_recorded_payload_ingests_fully(pipeline, m, get_source, bb):
    """Scenario: Recorded payload ingests fully."""
    pipeline.ingest([get_source("usgs")])
    assert m.Event.objects.filter(source="usgs").count() == 20
    ev = m.Event.objects.get(source="usgs", external_id="us6000ueaf")
    assert ev.title == "M 4.6 - 59 km NE of Lae, Papua New Guinea"
    assert ev.occurred_at == bb.epoch_ms_to_utc(1795941497301)
    assert ev.category == "disasters"
    assert ev.url.startswith("https://")


def test_recorded_payload_has_one_alerting_event_with_seeded_rules(pipeline, m, get_source):
    """Scenario: Recorded payload ingests fully (design §5: only the M6.7 quake is >= severe)."""
    pipeline.ingest([get_source("usgs")])
    important = m.Event.objects.filter(source="usgs", severity__gte=3)
    assert important.count() == 1
    assert not m.Event.objects.filter(source="usgs", severity=4).exists()


# ---------------------------------------------------------------------------
# Requirement: Live USGS fetch is opt-in
# ---------------------------------------------------------------------------

def test_default_run_makes_no_network_call(pipeline, m, network_guard, settings):
    """Scenario: Default run makes no network call."""
    # AMBIGUITY: "default settings" - the setting name is assumed to mirror the
    # env var WORLD_ALERT_USGS_LIVE; it is not forced here so the real default is used.
    network_guard.clear()
    pipeline.ingest()
    assert network_guard == [], f"unexpected connections: {network_guard}"
    assert m.Event.objects.filter(source="usgs").count() == 20


def test_live_flag_switches_to_the_feed_url(pipeline, m, settings, mock_server, get_source, bb, tmp_path):
    """Scenario: Live flag switches to the feed URL."""
    feed = mock_server()
    payload_path = bb.write_usgs(tmp_path / "live.geojson", [bb.usgs_feature("bblive1", 6.2)])
    feed.get_body = payload_path.read_bytes()
    feed.get_content_type = "application/geo+json"
    # AMBIGUITY: settings assumed to be named like the env vars (design §11).
    # The "stubbed HTTP call" is a local loopback server, which is the most
    # implementation-independent stub.
    settings.WORLD_ALERT_USGS_LIVE = True
    settings.WORLD_ALERT_USGS_URL = feed.url("/feed/4.5_day.geojson")
    # AMBIGUITY: assumes the source reads the setting at fetch time, not at
    # construction in AppConfig.ready().
    pipeline.ingest([get_source("usgs")])
    gets = [r["path"] for r in feed.requests if r["method"] == "GET"]
    assert len(gets) == 1 and gets[0].startswith("/feed/4.5_day.geojson")
    assert m.Event.objects.filter(source="usgs", external_id="bblive1", severity=3).exists()
    assert not m.Event.objects.filter(source="usgs", external_id="us6000ueaf").exists()


# ---------------------------------------------------------------------------
# Requirement: Idempotent event storage
# ---------------------------------------------------------------------------

def test_second_ingest_of_the_same_fixtures(pipeline, m, make_user, make_alert, bb):
    """Scenario: Second ingest of the same fixtures."""
    u = make_user()
    for cat in ("news", "markets", "disasters"):
        make_alert(u, category=cat, channel="email", destination="ana@example.com")
    pipeline.ingest()
    events_1 = m.Event.objects.count()
    notes_1 = m.Notification.objects.count()
    assert events_1 > 0 and notes_1 > 0
    report = pipeline.ingest()
    assert m.Event.objects.count() == events_1
    assert m.Notification.objects.count() == notes_1
    assert bb.report_get(report, "notifications") == 0
    # AMBIGUITY: the IngestReport field holding the new-event count is not named;
    # common names are tried, otherwise only the DB counts above are checked.
    created = bb.report_get(report, "created", "events_created", "new_events", "created_events")
    if created is not None:
        total = sum(created.values()) if isinstance(created, dict) else created
        assert total == 0


def test_event_uniqueness_enforced_by_database(m, make_event):
    """Scenario: Second ingest of the same fixtures (UniqueConstraint(source, external_id))."""
    from django.db import IntegrityError, transaction

    make_event(source="usgs", external_id="dup-1")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_event(source="usgs", external_id="dup-1")


# ---------------------------------------------------------------------------
# Requirement: Revision detection
# ---------------------------------------------------------------------------

def test_severity_changes_on_revision(tmp_path, pipeline, m, usgs_from, make_user, make_alert, bb):
    """Scenario: Severity changes on revision."""
    make_alert(make_user(), category="disasters")
    first = bb.write_usgs(tmp_path / "a.geojson", [bb.usgs_feature("bbrev", 5.5, updated_ms=1795941500000)])
    pipeline.ingest([usgs_from(first)])
    ev = m.Event.objects.get(source="usgs", external_id="bbrev")
    assert ev.severity == 2
    assert m.Notification.objects.filter(event=ev).count() == 0

    second = bb.write_usgs(tmp_path / "b.geojson", [bb.usgs_feature("bbrev", 6.1, updated_ms=1795945000000)])
    pipeline.ingest([usgs_from(second)])
    ev.refresh_from_db()
    assert ev.severity == 3
    assert m.Event.objects.filter(source="usgs", external_id="bbrev").count() == 1
    # matching ran: the active disasters alert now has a notification
    assert m.Notification.objects.filter(event=ev).count() == 1


def test_recorded_revision_fixture_upgrades_us6000ue4w(pipeline, m, get_source, usgs_from):
    """Scenario: Severity changes on revision (shipped usgs-revised.geojson, design §5)."""
    pipeline.ingest([get_source("usgs")])
    ev = m.Event.objects.get(source="usgs", external_id="us6000ue4w")
    assert ev.severity == 2
    pipeline.ingest([usgs_from(_fixtures_dir() / "usgs-revised.geojson")])
    ev.refresh_from_db()
    assert ev.severity == 3


def test_non_severity_change_only(tmp_path, pipeline, m, usgs_from, make_user, make_alert, bb):
    """Scenario: Non-severity change only."""
    first = bb.write_usgs(tmp_path / "a.geojson", [bb.usgs_feature("bbtitle", 6.3, title="Old title")])
    pipeline.ingest([usgs_from(first)])
    ev = m.Event.objects.get(source="usgs", external_id="bbtitle")
    assert ev.severity == 3
    # An alert created now would get a notification if matching re-ran.
    make_alert(make_user(), category="disasters")
    second = bb.write_usgs(tmp_path / "b.geojson", [bb.usgs_feature("bbtitle", 6.4, title="New title")])
    report = pipeline.ingest([usgs_from(second)])
    ev.refresh_from_db()
    assert ev.title == "New title"
    assert ev.severity == 3
    assert m.Notification.objects.filter(event=ev).count() == 0
    assert bb.report_get(report, "notifications") == 0


# ---------------------------------------------------------------------------
# Requirement: Source enablement
# ---------------------------------------------------------------------------

def test_disabled_source_is_skipped(pipeline, m, set_source_enabled, bb):
    """Scenario: Disabled source is skipped."""
    set_source_enabled("fixture_news", False)
    report = pipeline.ingest()
    assert m.Event.objects.filter(category="news").count() == 0
    assert m.Event.objects.filter(source="fixture_markets").exists()
    assert m.Event.objects.filter(source="fixture_disasters").exists()
    assert m.Event.objects.filter(source="usgs").exists()
    assert bb.contains_key(bb.report_get(report, "skipped"), "fixture_news")


def test_explicitly_requested_disabled_source_is_still_skipped(pipeline, m, set_source_enabled, get_source, bb):
    """Scenario: Explicitly requested disabled source is still skipped."""
    set_source_enabled("usgs", False)
    report = pipeline.ingest([get_source("usgs")])
    assert m.Event.objects.filter(source="usgs").count() == 0
    assert bb.contains_key(bb.report_get(report, "skipped"), "usgs")


def test_new_source_gets_a_setting(pipeline, m, all_sources):
    """Scenario: New source gets a setting."""
    m.SourceSetting.objects.all().delete()
    pipeline.ingest()
    keys = {s.key for s in all_sources()}
    assert {"usgs", "fixture_news", "fixture_markets", "fixture_disasters"} <= keys
    settings_rows = {s.key: s for s in m.SourceSetting.objects.all()}
    assert keys <= set(settings_rows)
    assert all(settings_rows[k].enabled for k in keys)


def test_last_run_time_set_after_ingest(pipeline, m):
    """Scenario: New source gets a setting (last run time persisted)."""
    pipeline.ingest()
    for row in m.SourceSetting.objects.filter(key__in=["usgs", "fixture_news"]):
        assert row.last_run_at is not None
        assert row.last_error == ""


# ---------------------------------------------------------------------------
# Requirement: Source failure isolation
# ---------------------------------------------------------------------------

def test_one_source_raises(pipeline, m, get_source, monkeypatch, bb):
    """Scenario: One source raises."""
    markets = get_source("fixture_markets")

    def boom(self):
        raise RuntimeError("market feed exploded BB-ERR-42")

    monkeypatch.setattr(type(markets), "fetch", boom)
    report = pipeline.ingest()
    assert m.Event.objects.filter(category="news").exists()
    assert m.Event.objects.filter(source="fixture_disasters").exists()
    assert not m.Event.objects.filter(source="fixture_markets").exists()
    row = m.SourceSetting.objects.get(key="fixture_markets")
    assert "BB-ERR-42" in row.last_error
    assert row.last_run_at is not None
    assert bb.contains_key(bb.report_get(report, "errors"), "fixture_markets")


def test_source_fails_partway_through_its_items(pipeline, m, register_source, sample_normalised):
    """Scenario: Source fails partway through its items."""
    good = sample_normalised(external_id="bbgen-1", title="Generator item 1")

    class GenSource:
        key = "bb_gen"
        category = good.category

        def fetch(self):
            yield good
            raise RuntimeError("generator broke BB-GEN-ERR")

    register_source(GenSource())
    pipeline.ingest()
    assert m.Event.objects.filter(source="bb_gen", external_id="bbgen-1").exists()
    row = m.SourceSetting.objects.get(key="bb_gen")
    assert "BB-GEN-ERR" in row.last_error
    assert row.last_run_at is not None
    assert m.Event.objects.filter(source="fixture_news").exists()
    assert m.Event.objects.filter(source="usgs").exists()


def test_previous_events_stay_stored_when_source_later_fails(pipeline, m, get_source, monkeypatch):
    """Scenario: One source raises (events already stored stay stored, design §7)."""
    pipeline.ingest()
    before = m.Event.objects.filter(source="fixture_markets").count()
    assert before > 0
    monkeypatch.setattr(type(get_source("fixture_markets")), "fetch",
                        lambda self: (_ for _ in ()).throw(RuntimeError("down")))
    pipeline.ingest()
    assert m.Event.objects.filter(source="fixture_markets").count() == before


# ---------------------------------------------------------------------------
# Requirement: Malformed item isolation
# ---------------------------------------------------------------------------

def test_one_malformed_item_among_valid_ones(tmp_path, pipeline, m, usgs_from, bb):
    """Scenario: One malformed item among valid ones."""
    path = bb.write_usgs(tmp_path / "q.geojson", [
        bb.usgs_feature("bbok1", 5.1),
        bb.usgs_feature("bbbad", 5.2, title=None),  # no `title`
        bb.usgs_feature("bbok2", 5.3),
    ])
    report = pipeline.ingest([usgs_from(path)])
    ids = set(m.Event.objects.filter(source="usgs").values_list("external_id", flat=True))
    assert ids == {"bbok1", "bbok2"}
    bad = bb.report_get(report, "bad_items")
    assert bad is not None and bad.get("usgs") == 1
    last_error = m.SourceSetting.objects.get(key="usgs").last_error
    # design §7: "<n> bad item(s) skipped; first: <masked error>"
    assert "1" in last_error and "skip" in last_error.lower()


def test_malformed_item_in_a_fixture_source(tmp_path, pipeline, m, fixture_source_from, bb):
    """Scenario: Malformed item in a fixture source."""
    items = [
        {"id": "bbn-1", "title": "N1", "summary": "s", "url": "https://example.com/1",
         "published_at": "2026-11-29T10:00:00Z", "priority": "major"},
        {"id": "bbn-bad", "title": "N2", "summary": "s", "url": "https://example.com/2",
         "published_at": "not-a-timestamp", "priority": "major"},
        {"id": "bbn-3", "title": "N3", "summary": "s", "url": "https://example.com/3",
         "published_at": "2026-11-29T11:00:00Z", "priority": "routine"},
    ]
    path = tmp_path / "news.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    report = pipeline.ingest([fixture_source_from("fixture_news", path)])
    ids = set(m.Event.objects.filter(source="fixture_news").values_list("external_id", flat=True))
    assert ids == {"bbn-1", "bbn-3"}
    assert bb.report_get(report, "bad_items").get("fixture_news") == 1


def test_storing_one_item_fails(pipeline, m, register_source, sample_normalised, bb):
    """Scenario: Storing one item fails."""
    a = sample_normalised(external_id="bbst-1", title="Store 1")
    # AMBIGUITY: there is no documented way to force a DatabaseError from the
    # outside; a NOT NULL violation (title=None) is used, assuming the pipeline
    # passes the field to the ORM unchanged.
    broken = sample_normalised(external_id="bbst-2", title=None)
    c = sample_normalised(external_id="bbst-3", title="Store 3")

    class StoreSource:
        key = "bb_store"
        category = a.category

        def fetch(self):
            yield a
            yield broken
            yield c

    register_source(StoreSource())
    report = pipeline.ingest()
    ids = set(m.Event.objects.filter(source="bb_store").values_list("external_id", flat=True))
    assert ids == {"bbst-1", "bbst-3"}
    assert bb.report_get(report, "bad_items").get("bb_store") == 1


def test_clean_run_clears_the_error(tmp_path, pipeline, m, usgs_from, bb):
    """Scenario: Clean run clears the error."""
    bad = bb.write_usgs(tmp_path / "bad.geojson", [
        bb.usgs_feature("bbc1", 5.1), bb.usgs_feature("bbc2", 5.2, title=None),
    ])
    pipeline.ingest([usgs_from(bad)])
    assert m.SourceSetting.objects.get(key="usgs").last_error != ""
    good = bb.write_usgs(tmp_path / "good.geojson", [bb.usgs_feature("bbc1", 5.1)])
    pipeline.ingest([usgs_from(good)])
    assert m.SourceSetting.objects.get(key="usgs").last_error == ""


# ---------------------------------------------------------------------------
# Requirement: Ingest command
# ---------------------------------------------------------------------------

def test_ingest_command_runs_the_pipeline(m, make_user, make_alert, mailoutbox):
    """Scenario: Ingest command runs the pipeline."""
    u = make_user()
    for cat in ("news", "markets", "disasters"):
        make_alert(u, category=cat, channel="email", destination="ana@example.com")
    out = io.StringIO()
    call_command("ingest", "--once", stdout=out)
    notes = m.Notification.objects.all()
    assert notes.count() > 0
    assert set(notes.values_list("status", flat=True)) == {"sent"}
    assert len(mailoutbox) == notes.count()
    assert all(msg.to == ["ana@example.com"] for msg in mailoutbox)
    text = out.getvalue()
    assert text.strip()
    # AMBIGUITY: the report format is not specified; we only check that the
    # created-event and notification counts appear somewhere in it.
    assert str(m.Event.objects.count()) in text
    assert str(notes.count()) in text


def test_ingest_command_default_is_once(m):
    """Scenario: Ingest command runs the pipeline (`--once` is the default)."""
    call_command("ingest", stdout=io.StringIO())
    assert m.Event.objects.exists()
