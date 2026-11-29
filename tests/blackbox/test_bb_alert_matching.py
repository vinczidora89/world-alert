"""Black-box acceptance tests: alert-matching (spec/specs/alert-matching/spec.md)."""

import pytest

pytestmark = pytest.mark.django_db


def _set_rule(m, category, *, min_severity=3, enabled=True):
    rule = m.ImportanceRule.objects.get(category=category)
    rule.min_severity = min_severity
    rule.enabled = enabled
    rule.save()
    return rule


# ---------------------------------------------------------------------------
# Requirement: Importance by category rule
# ---------------------------------------------------------------------------

def test_severity_at_the_threshold(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Severity at the threshold."""
    _set_rule(m, "disasters", min_severity=3)
    alert = make_alert(make_user(), category="disasters")
    ev = make_event(category="disasters", severity=3)
    created = pipeline.evaluate(ev)
    assert created == 1
    n = m.Notification.objects.get(alert=alert, event=ev)
    assert n.status == "pending"
    assert n.attempts == 0


def test_rule_based_importance_function(m, pipeline, make_event):
    """Scenario: Severity at the threshold / below the threshold (importance function, design §7)."""
    _set_rule(m, "disasters", min_severity=3)
    assert pipeline.rule_based_importance(make_event(category="disasters", severity=3)) is True
    assert pipeline.rule_based_importance(make_event(category="disasters", severity=4)) is True
    assert pipeline.rule_based_importance(make_event(category="disasters", severity=2)) is False


def test_severity_below_the_threshold(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Severity below the threshold."""
    _set_rule(m, "disasters", min_severity=3)
    make_alert(make_user(), category="disasters")
    ev = make_event(category="disasters", severity=2)
    assert pipeline.evaluate(ev) == 0
    assert not m.Notification.objects.filter(event=ev).exists()


# ---------------------------------------------------------------------------
# Requirement: Missing or disabled rule fails closed
# ---------------------------------------------------------------------------

def test_missing_rule(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Missing rule."""
    m.ImportanceRule.objects.filter(category="markets").delete()
    make_alert(make_user(), category="markets")
    ev = make_event(category="markets", severity=4)
    assert pipeline.evaluate(ev) == 0
    assert not m.Notification.objects.filter(event=ev).exists()


def test_disabled_rule(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Disabled rule."""
    _set_rule(m, "news", min_severity=1, enabled=False)
    make_alert(make_user(), category="news")
    ev = make_event(category="news", severity=4)
    assert pipeline.evaluate(ev) == 0
    assert not m.Notification.objects.filter(event=ev).exists()


# ---------------------------------------------------------------------------
# Requirement: Seeded default rules
# ---------------------------------------------------------------------------

def test_fresh_database(m):
    """Scenario: Fresh database."""
    rules = list(m.ImportanceRule.objects.all())
    assert len(rules) == 3
    assert {r.category for r in rules} == {"news", "markets", "disasters"}
    assert all(r.enabled for r in rules)
    assert all(r.min_severity == 3 for r in rules)


def test_category_and_severity_choices(m):
    """Scenario: Fresh database (fixed categories and 4-level scale, design §4)."""
    assert {c.value for c in m.Category} == {"news", "markets", "disasters"}
    assert {int(s.value) for s in m.Severity} == {1, 2, 3, 4}
    assert int(m.Severity.SEVERE) == 3
    assert int(m.Severity.EXTREME) == 4


# ---------------------------------------------------------------------------
# Requirement: Relevance to active alerts of active users
# ---------------------------------------------------------------------------

def test_matching_alerts_receive_notifications(m, pipeline, make_user, make_alert, make_event, bb):
    """Scenario: Matching alerts receive notifications."""
    a = make_user("user_a")
    email = make_alert(a, category="disasters", channel="email", destination="ana@example.com")
    slack = make_alert(a, category="disasters", channel="slack", destination=bb.SLACK_SECRET_URL)
    ev = make_event(category="disasters", severity=4)
    assert pipeline.evaluate(ev) == 2
    notes = m.Notification.objects.filter(event=ev)
    assert {n.alert_id for n in notes} == {email.id, slack.id}
    assert {n.status for n in notes} == {"pending"}


def test_inactive_alert_is_skipped(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Inactive alert is skipped."""
    alert = make_alert(make_user("user_a"), category="disasters", active=False)
    ev = make_event(category="disasters", severity=4)
    pipeline.evaluate(ev)
    assert not m.Notification.objects.filter(alert=alert).exists()


def test_inactive_user_is_skipped(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Inactive user is skipped."""
    b = make_user("user_b", is_active=False)
    alert_b = make_alert(b, category="disasters")
    a_alert = make_alert(make_user("user_a"), category="disasters")
    ev = make_event(category="disasters", severity=4)
    assert pipeline.evaluate(ev) == 1
    assert not m.Notification.objects.filter(alert=alert_b).exists()
    assert m.Notification.objects.filter(alert=a_alert).exists()


def test_other_categories_are_not_notified(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Other categories are not notified."""
    a = make_user("user_a")
    make_alert(a, category="news")
    ev = make_event(category="disasters", severity=4)
    assert pipeline.evaluate(ev) == 0
    assert not m.Notification.objects.filter(alert__user=a).exists()


def test_extra_relevance_stage_can_filter(m, pipeline, make_user, make_alert, make_event, monkeypatch):
    """Scenario: Extra relevance stage can filter."""
    a = make_user("user_a")
    c = make_user("user_c")
    make_alert(a, category="disasters")
    alert_c = make_alert(c, category="disasters")
    importance_before = pipeline.IMPORTANCE

    def drop_user_a(event, alerts):
        return alerts.exclude(user=a)

    stages = pipeline.RELEVANCE_STAGES
    # AMBIGUITY: RELEVANCE_STAGES is "a list"; appended in place (and replaced
    # as a fallback if it is immutable) so either lookup style in evaluate() works.
    if isinstance(stages, list):
        stages.append(drop_user_a)
        try:
            ev = make_event(category="disasters", severity=4)
            pipeline.evaluate(ev)
        finally:
            stages.remove(drop_user_a)
    else:
        monkeypatch.setattr(pipeline, "RELEVANCE_STAGES", type(stages)([*stages, drop_user_a]))
        ev = make_event(category="disasters", severity=4)
        pipeline.evaluate(ev)
    notes = m.Notification.objects.filter(event=ev)
    assert [n.alert_id for n in notes] == [alert_c.id]
    assert pipeline.IMPORTANCE is importance_before


def test_relevance_stages_are_plain_functions(pipeline, make_event, make_user, make_alert, m):
    """Scenario: Extra relevance stage can filter (stages are (event, queryset) -> queryset, design §7)."""
    a = make_user("user_a")
    good = make_alert(a, category="disasters")
    make_alert(a, category="news")
    make_alert(a, category="disasters", active=False)
    make_alert(make_user("user_b", is_active=False), category="disasters")
    ev = make_event(category="disasters", severity=4)
    alerts = m.Alert.objects.all()
    for stage in pipeline.RELEVANCE_STAGES:
        alerts = stage(ev, alerts)
    assert [x.id for x in alerts] == [good.id]


def test_importance_is_replaceable(m, pipeline, make_user, make_alert, make_event, monkeypatch):
    """Scenario: Extra relevance stage can filter (importance is a single replaceable function)."""
    alert = make_alert(make_user(), category="disasters")
    monkeypatch.setattr(pipeline, "IMPORTANCE", lambda event: True)
    ev = make_event(category="disasters", severity=1)
    # AMBIGUITY: assumes evaluate() looks up the module-level IMPORTANCE at call time.
    pipeline.evaluate(ev)
    assert m.Notification.objects.filter(alert=alert, event=ev).exists()


# ---------------------------------------------------------------------------
# Requirement: At most one notification per alert and event
# ---------------------------------------------------------------------------

def test_re_evaluating_the_same_event(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Re-evaluating the same event."""
    alert = make_alert(make_user(), category="disasters")
    ev = make_event(category="disasters", severity=4)
    assert pipeline.evaluate(ev) == 1
    assert pipeline.evaluate(ev) == 0
    assert m.Notification.objects.filter(alert=alert, event=ev).count() == 1


def test_unique_alert_event_enforced_by_database(m, make_user, make_alert, make_event, make_notification):
    """Scenario: Re-evaluating the same event (enforced by the database)."""
    from django.db import IntegrityError, transaction

    alert = make_alert(make_user(), category="disasters")
    ev = make_event(category="disasters", severity=4)
    make_notification(alert, ev)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_notification(alert, ev)


# ---------------------------------------------------------------------------
# Requirement: Revision upgrade notifies once, downgrade sends nothing
# ---------------------------------------------------------------------------

def _revise(tmp_path, pipeline, usgs_from, bb, fid, mag, n):
    path = bb.write_usgs(tmp_path / f"rev{n}.geojson",
                         [bb.usgs_feature(fid, mag, updated_ms=1795941500000 + n * 1000)])
    return pipeline.ingest([usgs_from(path)])


def test_upgrade_past_the_threshold(tmp_path, m, pipeline, usgs_from, make_user, make_alert, bb):
    """Scenario: Upgrade past the threshold."""
    alert = make_alert(make_user(), category="disasters")
    _revise(tmp_path, pipeline, usgs_from, bb, "bbup", 5.5, 1)
    ev = m.Event.objects.get(source="usgs", external_id="bbup")
    assert ev.severity == 2
    assert not m.Notification.objects.filter(alert=alert, event=ev).exists()
    _revise(tmp_path, pipeline, usgs_from, bb, "bbup", 6.1, 2)
    assert m.Notification.objects.filter(alert=alert, event=ev).count() == 1


def test_upgrade_of_an_already_notified_event(tmp_path, m, pipeline, usgs_from, make_user, make_alert, bb):
    """Scenario: Upgrade of an already-notified event."""
    alert = make_alert(make_user(), category="disasters")
    _revise(tmp_path, pipeline, usgs_from, bb, "bbup2", 6.2, 1)
    ev = m.Event.objects.get(source="usgs", external_id="bbup2")
    assert m.Notification.objects.filter(alert=alert, event=ev).count() == 1
    report = _revise(tmp_path, pipeline, usgs_from, bb, "bbup2", 7.3, 2)
    ev.refresh_from_db()
    assert ev.severity == 4
    assert m.Notification.objects.filter(alert=alert, event=ev).count() == 1
    assert bb.report_get(report, "notifications") == 0


def test_downgrade(tmp_path, m, pipeline, usgs_from, make_user, make_alert, bb):
    """Scenario: Downgrade."""
    make_alert(make_user(), category="disasters")
    _revise(tmp_path, pipeline, usgs_from, bb, "bbdown", 6.5, 1)
    ev = m.Event.objects.get(source="usgs", external_id="bbdown")
    before = list(m.Notification.objects.filter(event=ev).values("id", "status", "attempts"))
    assert len(before) == 1
    _revise(tmp_path, pipeline, usgs_from, bb, "bbdown", 5.4, 2)
    ev.refresh_from_db()
    assert ev.severity == 2
    after = list(m.Notification.objects.filter(event=ev).values("id", "status", "attempts"))
    assert after == before
    assert m.Notification.objects.count() == 1


def test_upgrade_via_evaluate_respects_existing_row(m, pipeline, make_user, make_alert, make_event):
    """Scenario: Upgrade of an already-notified event (evaluate after severity bump)."""
    alert = make_alert(make_user(), category="disasters")
    ev = make_event(category="disasters", severity=3)
    pipeline.evaluate(ev)
    ev.severity = 4
    ev.save()
    assert pipeline.evaluate(ev) == 0
    assert m.Notification.objects.filter(alert=alert, event=ev).count() == 1


# ---------------------------------------------------------------------------
# Requirement: No backfill for new alerts
# ---------------------------------------------------------------------------

def test_alert_created_after_the_event(m, pipeline, make_user, make_alert):
    """Scenario: Alert created after the event."""
    pipeline.ingest()
    assert m.Event.objects.filter(severity__gte=3).exists()
    alert = make_alert(make_user("user_a"), category="disasters")
    report = pipeline.ingest()
    assert not m.Notification.objects.filter(alert=alert).exists()
    assert report.notifications == 0
