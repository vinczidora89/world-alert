from datetime import UTC, datetime
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from alerts import pipeline
from alerts.models import Alert, Category, Event, ImportanceRule, Notification, Severity, SourceSetting
from alerts.pipeline import evaluate, ingest
from alerts.sources.base import NormalisedEvent
from alerts.sources.fixture import FixtureDisastersSource, FixtureMarketsSource, FixtureNewsSource
from alerts.sources.usgs import DEFAULT_PATH, UsgsSource

FIX = DEFAULT_PATH.parent
User = get_user_model()
pytestmark = pytest.mark.django_db


def item(ext="e1", category=Category.DISASTERS, severity=Severity.SEVERE, title="T"):
    return NormalisedEvent(
        external_id=ext, category=category, title=title, summary="", url="",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC), severity=severity, raw={},
    )


class Stub:
    def __init__(self, key, items, category=Category.DISASTERS):
        self.key, self.items, self.category = key, items, category

    def fetch(self):
        return list(self.items)


class Boom(Stub):
    def fetch(self):
        raise RuntimeError("boom at https://hooks.slack.com/services/T0/B0/SECRET")


class Partway(Stub):
    def fetch(self):
        yield self.items[0]
        raise RuntimeError("died midway")


def user(name="a", active=True):
    return User.objects.create_user(name, f"{name}@example.com", "pw", is_active=active)


def alert(u, category="disasters", channel="email", active=True):
    return Alert.objects.create(user=u, category=category, channel=channel, destination=f"{u.username}@example.com", active=active)


def make_event(category="disasters", severity=3, ext="x1"):
    return Event.objects.create(
        source="s", external_id=ext, category=category, title="t",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC), severity=severity,
    )


# ---- 3.1 ingest
def test_second_ingest_is_idempotent():
    first = ingest()
    n = Event.objects.count()
    assert first.created == n > 0
    second = ingest()
    assert Event.objects.count() == n
    assert second.created == 0 and second.notifications == 0 and second.updated == 0


def test_recorded_usgs_ingests_fully():
    ingest([UsgsSource()])
    assert Event.objects.filter(source="usgs").count() == 20


def test_disabled_source_skipped_others_ingested():
    SourceSetting.objects.filter(key="fixture_news").update(enabled=False)
    report = ingest()
    assert not Event.objects.filter(source="fixture_news").exists()
    assert Event.objects.filter(source="fixture_disasters").exists()
    assert "fixture_news" in report.skipped


def test_explicit_disabled_source_still_skipped():
    SourceSetting.objects.filter(key="usgs").update(enabled=False)
    report = ingest([UsgsSource()])
    assert not Event.objects.filter(source="usgs").exists()
    assert report.skipped == ["usgs"]


def test_new_source_gets_setting():
    SourceSetting.objects.filter(key="fixture_news").delete()  # e.g. a source registered after migrate
    assert not SourceSetting.objects.filter(key="fixture_news").exists()
    ingest([FixtureNewsSource()])
    assert SourceSetting.objects.get(key="fixture_news").enabled is True


def test_explicit_list_still_syncs_every_registered_setting():
    ingest([FixtureNewsSource()])
    keys = set(SourceSetting.objects.values_list("key", flat=True))
    assert keys == {"usgs", "fixture_news", "fixture_markets", "fixture_disasters"}
    assert not Event.objects.exclude(source="fixture_news").exists()


def test_source_raises_others_still_stored_and_error_recorded():
    class BadMarkets(FixtureMarketsSource):
        def fetch(self):
            raise RuntimeError("market feed down")

    report = ingest([FixtureNewsSource(), BadMarkets(), FixtureDisastersSource()])
    assert Event.objects.filter(source="fixture_news").exists()
    assert Event.objects.filter(source="fixture_disasters").exists()
    s = SourceSetting.objects.get(key="fixture_markets")
    assert "market feed down" in s.last_error
    assert s.last_run_at is not None
    assert "fixture_markets" in report.errors


def test_source_fails_partway_keeps_valid_item():
    report = ingest([Partway("p", [item("ok"), item("never")]), Stub("later", [item("l1")])])
    assert Event.objects.filter(source="p", external_id="ok").exists()
    s = SourceSetting.objects.get(key="p")
    assert "died midway" in s.last_error and s.last_run_at is not None
    assert Event.objects.filter(source="later").exists()
    assert "p" in report.errors


def test_last_error_is_masked_and_cleared_on_success():
    ingest([Boom("b", [])])
    err = SourceSetting.objects.get(key="b").last_error
    assert "SECRET" not in err and "hooks.slack.com/…" in err
    ingest([Stub("b", [])])
    assert SourceSetting.objects.get(key="b").last_error == ""


# ---- 3.2 importance
def test_importance_at_threshold(default_rules):
    assert pipeline.rule_based_importance(make_event(severity=3))


def test_importance_below_threshold(default_rules):
    assert not pipeline.rule_based_importance(make_event(severity=2))


def test_missing_rule_fails_closed(default_rules):
    ImportanceRule.objects.filter(category="markets").delete()
    assert not pipeline.rule_based_importance(make_event("markets", 4))


def test_disabled_rule_fails_closed(default_rules):
    ImportanceRule.objects.filter(category="news").update(enabled=False)
    assert not pipeline.rule_based_importance(make_event("news", 4))


def test_evaluate_below_threshold_creates_nothing(default_rules):
    alert(user())
    assert evaluate(make_event(severity=2)) == 0
    assert Notification.objects.count() == 0


def test_importance_is_replaceable(monkeypatch):
    monkeypatch.setattr(pipeline, "IMPORTANCE", lambda e: True)
    alert(user())
    assert evaluate(make_event(severity=1)) == 1


# ---- 3.3 relevance
def test_matching_alerts_notified():
    u = user()
    a1, a2 = alert(u), alert(u, channel="slack")
    e = make_event()
    assert evaluate(e) == 2
    assert set(Notification.objects.filter(event=e).values_list("alert", flat=True)) == {a1.pk, a2.pk}
    assert set(Notification.objects.values_list("status", flat=True)) == {"pending"}


def test_inactive_alert_skipped():
    alert(user(), active=False)
    assert evaluate(make_event()) == 0


def test_inactive_user_skipped():
    alert(user("b", active=False))
    assert evaluate(make_event()) == 0


def test_other_category_not_notified():
    alert(user(), category="news")
    assert evaluate(make_event()) == 0


def test_extra_stage_can_filter(monkeypatch):
    a, c = user("a"), user("c")
    alert(a)
    ac = alert(c)
    monkeypatch.setattr(
        pipeline, "RELEVANCE_STAGES", [*pipeline.RELEVANCE_STAGES, lambda ev, qs: qs.exclude(user=a)]
    )
    assert evaluate(make_event()) == 1
    assert Notification.objects.get().alert == ac


def test_reevaluating_creates_one_notification():
    alert(user())
    e = make_event()
    assert evaluate(e) == 1
    assert evaluate(e) == 0
    assert Notification.objects.count() == 1


def test_no_backfill_for_new_alert():
    ingest([Stub("s", [item("old")])])
    assert Notification.objects.count() == 0
    alert(user())
    report = ingest([Stub("s", [item("old")])])
    assert report.notifications == 0 and Notification.objects.count() == 0


def test_ingest_creates_notifications_for_new_events():
    alert(user())
    report = ingest([Stub("s", [item("a"), item("b", severity=Severity.MINOR)])])
    assert report.notifications == 1


# ---- 3.4 revisions
def test_usgs_revision_changes_severity_and_matches():
    ingest([UsgsSource()])
    assert Event.objects.get(source="usgs", external_id="us6000ue4w").severity == 2
    alert(user())
    report = ingest([UsgsSource(FIX / "usgs-revised.geojson")])
    e = Event.objects.get(source="usgs", external_id="us6000ue4w")
    assert e.severity == 3
    assert report.updated == 1 and report.notifications == 1
    assert Notification.objects.get().event == e


def test_non_severity_change_updates_without_matching(monkeypatch):
    alert(user())
    ingest([Stub("s", [item("a", title="old")])])
    calls = []
    monkeypatch.setattr(pipeline, "evaluate", lambda ev: calls.append(ev) or 0)
    report = ingest([Stub("s", [item("a", title="new")])])
    assert Event.objects.get(external_id="a").title == "new"
    assert calls == [] and report.updated == 1


def test_upgrade_of_notified_event_does_not_renotify():
    alert(user())
    ingest([Stub("s", [item("a", severity=Severity.SEVERE)])])
    report = ingest([Stub("s", [item("a", severity=Severity.EXTREME)])])
    assert report.notifications == 0
    assert Notification.objects.count() == 1


def test_downgrade_sends_nothing_and_keeps_existing():
    alert(user())
    ingest([Stub("s", [item("a", severity=Severity.SEVERE)])])
    n = Notification.objects.get()
    report = ingest([Stub("s", [item("a", severity=Severity.MODERATE)])])
    assert report.notifications == 0
    assert Notification.objects.get() == n and Notification.objects.count() == 1
    assert Event.objects.get().severity == 2


# ---- 3.5 command
def test_ingest_command_prints_counts():
    alert(user())
    out = StringIO()
    call_command("ingest", "--once", stdout=out)
    text = out.getvalue()
    assert f"created={Event.objects.count()}" in text
    assert f"notifications={Notification.objects.count()}" in text
    assert Notification.objects.count() > 0


def test_ingest_and_dispatch_log_one_info_line_each(caplog):
    """R-019 / design §11: Python logging at INFO for each run."""
    import logging

    from alerts.dispatch import dispatch

    with caplog.at_level(logging.INFO, logger="alerts"):
        ingest([FixtureNewsSource()])
        dispatch()
    msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert any(m.startswith("ingest: IngestReport(") for m in msgs)
    assert any(m.startswith("dispatch: DispatchReport(") for m in msgs)
