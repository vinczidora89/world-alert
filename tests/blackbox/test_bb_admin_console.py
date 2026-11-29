"""Black-box acceptance tests: admin-console (spec/specs/admin-console/spec.md).

# AMBIGUITY: admin URLs are not spelled out; Django's standard
# /admin/<app_label>/<model>/ layout with app label `alerts` is assumed.
"""

import io

import pytest
from django.core.management import call_command
from django.utils import timezone

from alerts.dispatch import dispatch  # C-030: design §3 now names the module (was assumed alerts.pipeline)

pytestmark = pytest.mark.django_db

ADMIN = "/admin/"
MODEL_URLS = {
    "event": "/admin/alerts/event/",
    "notification": "/admin/alerts/notification/",
    "deliveryattempt": "/admin/alerts/deliveryattempt/",
    "alert": "/admin/alerts/alert/",
    "user": "/admin/auth/user/",
    "sourcesetting": "/admin/alerts/sourcesetting/",
    "importancerule": "/admin/alerts/importancerule/",
}


@pytest.fixture
def staff_client(client, make_user):
    staff = make_user("staffer", is_superuser=True)
    client.force_login(staff)
    client.staff_user = staff
    return client


def _messages(resp):
    ctx = resp.context
    if ctx is None or "messages" not in ctx:
        return []
    return [(m.level, str(m)) for m in ctx["messages"]]


def _post_list_editable(client, url, rows, field):
    """Submit a changelist list_editable formset: rows = [(pk, bool)]."""
    data = {
        "form-TOTAL_FORMS": str(len(rows)),
        "form-INITIAL_FORMS": str(len(rows)),
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
        "_save": "Save",
    }
    for i, (pk, value) in enumerate(rows):
        data[f"form-{i}-id"] = str(pk)
        if value:
            data[f"form-{i}-{field}"] = "on"
    return client.post(url, data)


# ---------------------------------------------------------------------------
# Requirement: Staff-only access
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [ADMIN, MODEL_URLS["event"]])
def test_non_staff_user_denied(client, make_user, make_event, path):
    """Scenario: Non-staff user denied."""
    ev = make_event(title="SECRET-EVENT-TITLE")
    client.force_login(make_user("plain"))
    resp = client.get(path)
    assert resp.status_code == 302
    assert resp["Location"].startswith("/admin/login/")
    assert ev.title not in resp.content.decode()


@pytest.mark.parametrize("path", [ADMIN, MODEL_URLS["event"], MODEL_URLS["alert"]])
def test_anonymous_denied(client, path):
    """Scenario: Non-staff user denied (anonymous clients)."""
    resp = client.get(path)
    assert resp.status_code == 302
    assert resp["Location"].startswith("/admin/login/")


def test_inactive_staff_denied(client, make_user):
    """Scenario: Non-staff user denied (only *active* staff)."""
    u = make_user("gone", is_superuser=True)
    u.is_active = False
    u.save()
    client.force_login(u)
    resp = client.get(ADMIN)
    assert resp.status_code == 302


def test_staff_user_allowed(client, django_user_model, settings):
    """Scenario: Staff user allowed."""
    settings.DEBUG = True  # C-030: seed is a dev tool; the amended spec ("Dev seed users") requires DEBUG
    # AMBIGUITY: the seeded admin's password is not specified, so the test logs in with force_login.
    call_command("seed", stdout=io.StringIO())
    admin = django_user_model.objects.get(username="admin")
    assert admin.is_staff and admin.is_superuser and admin.is_active
    client.force_login(admin)
    resp = client.get(ADMIN)
    assert resp.status_code == 200
    html = resp.content.decode()
    for name, url in MODEL_URLS.items():
        assert url in html, name


def test_seed_creates_regular_user_ana(django_user_model, settings):
    """Scenario: Staff user allowed (seed also creates the non-staff user `ana`, design §11)."""
    settings.DEBUG = True  # C-030: see test_staff_user_allowed
    call_command("seed", stdout=io.StringIO())
    ana = django_user_model.objects.get(username="ana")
    assert not ana.is_staff


@pytest.mark.parametrize("name", list(MODEL_URLS))
def test_staff_can_open_every_list(staff_client, name):
    """Scenario: Staff user allowed (every list opens)."""
    assert staff_client.get(MODEL_URLS[name]).status_code == 200


# ---------------------------------------------------------------------------
# Requirement: Read-only observation of events and deliveries
# ---------------------------------------------------------------------------

def test_filter_failed_deliveries(staff_client, m, make_user, make_alert, make_event, make_notification, bb):
    """Scenario: Filter failed deliveries."""
    alert = make_alert(make_user(), channel="slack", destination=bb.SLACK_SECRET_URL)
    n_fail = make_notification(alert, make_event())
    n_ok = make_notification(alert, make_event())
    failed = m.DeliveryAttempt.objects.create(notification=n_fail, attempt_no=1, ok=False, at=timezone.now(),
                                              error=f"HTTP 500 from {bb.SLACK_MASKED}")
    m.DeliveryAttempt.objects.create(notification=n_ok, attempt_no=1, ok=True, at=timezone.now(), error="")
    resp = staff_client.get(MODEL_URLS["deliveryattempt"] + "?ok__exact=0")
    assert resp.status_code == 200
    listed = list(resp.context["cl"].result_list)
    assert [a.pk for a in listed] == [failed.pk]
    html = resp.content.decode()
    assert bb.SLACK_MASKED in html
    assert bb.SLACK_SECRET_PART not in html


def test_failed_delivery_from_dispatch_is_masked_in_admin(staff_client, m, pipeline, get_channel, monkeypatch,
                                                          make_user, make_alert, make_event, make_notification, bb):
    """Scenario: Filter failed deliveries (error produced by a real dispatch is masked)."""
    monkeypatch.setattr(type(get_channel("slack")), "send",
                        lambda self, d, msg: (_ for _ in ()).throw(RuntimeError(f"failed POST {d}")))
    alert = make_alert(make_user(), channel="slack", destination=bb.SLACK_SECRET_URL)
    make_notification(alert, make_event())
    dispatch()
    html = staff_client.get(MODEL_URLS["deliveryattempt"] + "?ok__exact=0").content.decode()
    assert bb.SLACK_SECRET_PART not in html
    assert bb.SLACK_MASKED in html


@pytest.mark.parametrize("query", ["?category__exact=disasters", "?source__exact=usgs", "?severity__exact=3"])
def test_event_list_filters(staff_client, make_event, query):
    """Scenario: Filter failed deliveries (events filterable by category, source and severity)."""
    make_event(category="disasters", severity=3, source="usgs")
    make_event(category="news", severity=1, source="fixture_news")
    resp = staff_client.get(MODEL_URLS["event"] + query)
    assert resp.status_code == 200
    # Django admin redirects to ?e=1 when a filter lookup is not allowed.
    assert "e=1" not in resp.get("Location", "")
    assert len(list(resp.context["cl"].result_list)) == 1


def _two_notifications(make_user, make_alert, make_event, make_notification):
    u = make_user()
    make_notification(make_alert(u, channel="slack", destination="https://hooks.slack.com/x/aaaa"),
                      make_event(), status="failed")
    make_notification(make_alert(u, channel="email"), make_event(), status="sent")


def test_notification_list_filter_by_status(staff_client, make_user, make_alert, make_event, make_notification):
    """Scenario: Filter failed deliveries (notifications filterable by status)."""
    _two_notifications(make_user, make_alert, make_event, make_notification)
    resp = staff_client.get(MODEL_URLS["notification"] + "?status__exact=failed")
    assert resp.status_code == 200
    assert [n.status for n in resp.context["cl"].result_list] == ["failed"]


def test_notification_list_filter_by_channel(staff_client, make_user, make_alert, make_event, make_notification):
    """Scenario: Filter failed deliveries (notifications filterable by channel)."""
    _two_notifications(make_user, make_alert, make_event, make_notification)
    # AMBIGUITY: the channel filter's query parameter depends on how it is
    # declared (alert__channel or a custom filter); at least one form must work.
    for query in ("?alert__channel__exact=slack", "?alert__channel=slack", "?channel__exact=slack", "?channel=slack"):
        resp = staff_client.get(MODEL_URLS["notification"] + query)
        if resp.status_code == 200:
            listed = list(resp.context["cl"].result_list)
            assert [n.alert.channel for n in listed] == ["slack"]
            return
    pytest.fail("no channel filter accepted on the notification list")


def test_events_cannot_be_edited(staff_client, m, make_event):
    """Scenario: Events cannot be edited."""
    ev = make_event(title="Original title", severity=2)
    url = f"{MODEL_URLS['event']}{ev.pk}/change/"
    resp = staff_client.post(url, {"title": "Hacked title", "severity": "4", "source": ev.source,
                                   "external_id": ev.external_id, "category": ev.category})
    assert resp.status_code in (302, 403, 200)
    ev.refresh_from_db()
    assert ev.title == "Original title"
    assert ev.severity == 2


@pytest.mark.parametrize("model", ["event", "notification", "deliveryattempt"])
def test_read_only_models_have_no_add_or_delete(staff_client, model):
    """Scenario: Events cannot be edited (no add/change/delete for events, notifications, attempts)."""
    html = staff_client.get(MODEL_URLS[model]).content.decode()
    assert f"{MODEL_URLS[model]}add/" not in html
    assert 'value="delete_selected"' not in html
    assert staff_client.post(f"{MODEL_URLS[model]}add/", {}).status_code == 403


def test_event_cannot_be_deleted(staff_client, m, make_event):
    """Scenario: Events cannot be edited (delete refused)."""
    ev = make_event()
    resp = staff_client.post(f"{MODEL_URLS['event']}{ev.pk}/delete/", {"post": "yes"})
    assert resp.status_code == 403
    assert m.Event.objects.filter(pk=ev.pk).exists()


# ---------------------------------------------------------------------------
# Requirement: Masked destinations in the admin
# ---------------------------------------------------------------------------

def test_destination_absent_from_related_object_displays(staff_client, m, make_user, make_alert, make_event,
                                                         make_notification, bb):
    """Scenario: Destination absent from related-object displays."""
    from django.contrib.admin.models import LogEntry

    alert = make_alert(make_user(), channel="slack", destination=bb.SLACK_SECRET_URL)
    n = make_notification(alert, make_event())
    m.DeliveryAttempt.objects.create(notification=n, attempt_no=1, ok=False, at=timezone.now(),
                                     error=f"HTTP 500 {bb.SLACK_MASKED}")

    pages = [
        staff_client.get(f"{MODEL_URLS['notification']}{n.pk}/change/"),
        staff_client.get(MODEL_URLS["notification"]),
        staff_client.get(MODEL_URLS["deliveryattempt"]),
    ]
    attempt = m.DeliveryAttempt.objects.get(notification=n)
    pages.append(staff_client.get(f"{MODEL_URLS['deliveryattempt']}{attempt.pk}/change/"))
    for resp in pages:
        assert resp.status_code == 200
        assert bb.SLACK_SECRET_PART not in resp.content.decode()

    resp = _post_list_editable(staff_client, MODEL_URLS["alert"], [(alert.pk, False)], "active")
    assert resp.status_code == 302
    alert.refresh_from_db()
    assert alert.active is False
    entries = list(LogEntry.objects.all())
    assert entries, "list_editable save should write an admin log entry"
    for e in entries:
        assert bb.SLACK_SECRET_PART not in (e.object_repr or "")
        assert bb.SLACK_SECRET_PART not in (e.change_message or "")
    history = staff_client.get(f"{MODEL_URLS['alert']}{alert.pk}/history/")
    assert bb.SLACK_SECRET_PART not in history.content.decode()


def test_slack_url_hidden_in_alert_list(staff_client, make_user, make_alert, bb):
    """Scenario: Slack URL hidden in alert list."""
    make_alert(make_user(), channel="slack", destination=bb.SLACK_SECRET_URL)
    html = staff_client.get(MODEL_URLS["alert"]).content.decode()
    assert bb.SLACK_MASKED in html
    assert bb.SLACK_SECRET_PART not in html


def test_alert_detail_hides_destination(staff_client, make_user, make_alert, bb):
    """Scenario: Slack URL hidden in alert list (detail page, admins cannot edit destinations)."""
    alert = make_alert(make_user(), channel="slack", destination=bb.SLACK_SECRET_URL)
    resp = staff_client.get(f"{MODEL_URLS['alert']}{alert.pk}/change/")
    assert resp.status_code == 200
    assert bb.SLACK_SECRET_PART not in resp.content.decode()


def test_email_destination_masked_in_admin(staff_client, make_user, make_alert, make_event, make_notification):
    """Scenario: Slack URL hidden in alert list (email variant)."""
    alert = make_alert(make_user(), channel="email", destination="ana@example.com")
    make_notification(alert, make_event())
    for url in (MODEL_URLS["alert"], MODEL_URLS["notification"]):
        html = staff_client.get(url).content.decode()
        assert "a***@example.com" in html
        assert "ana@example.com" not in html


def test_alerts_cannot_be_added_or_deleted_in_admin(staff_client, m, make_user, make_alert):
    """Scenario: Slack URL hidden in alert list (alert admin has no add/delete, design §9)."""
    alert = make_alert(make_user())
    assert staff_client.post(f"{MODEL_URLS['alert']}add/", {}).status_code == 403
    assert staff_client.post(f"{MODEL_URLS['alert']}{alert.pk}/delete/", {"post": "yes"}).status_code == 403
    assert m.Alert.objects.filter(pk=alert.pk).exists()


# ---------------------------------------------------------------------------
# Requirement: Moderation toggles
# ---------------------------------------------------------------------------

def test_deactivate_an_alert(staff_client, m, pipeline, make_user, make_alert):
    """Scenario: Deactivate an alert."""
    alert = make_alert(make_user(), category="disasters")
    resp = _post_list_editable(staff_client, MODEL_URLS["alert"], [(alert.pk, False)], "active")
    assert resp.status_code == 302
    alert.refresh_from_db()
    assert alert.active is False
    pipeline.ingest()
    assert m.Event.objects.filter(category="disasters", severity__gte=3).exists()
    assert not m.Notification.objects.filter(alert=alert).exists()


def test_disable_a_source(staff_client, m, pipeline, all_sources):
    """Scenario: Disable a source."""
    for s in all_sources():
        m.SourceSetting.objects.get_or_create(key=s.key)
    rows = [(r.pk, r.key != "fixture_markets") for r in m.SourceSetting.objects.all()]
    resp = _post_list_editable(staff_client, MODEL_URLS["sourcesetting"], rows, "enabled")
    assert resp.status_code == 302
    assert m.SourceSetting.objects.get(key="fixture_markets").enabled is False
    pipeline.ingest()
    assert not m.Event.objects.filter(category="markets").exists()
    assert m.Event.objects.filter(category="news").exists()


def test_deactivated_user_not_notified(m, pipeline, make_user, make_alert):
    """Scenario: Deactivate an alert (user deactivation takes effect on next ingest)."""
    # The user form's is_active flag is Django's built-in admin; the effect is
    # checked through the model it writes.
    u = make_user()
    alert = make_alert(u, category="disasters")
    u.is_active = False
    u.save()
    pipeline.ingest()
    assert not m.Notification.objects.filter(alert=alert).exists()


# ---------------------------------------------------------------------------
# Requirement: Importance rule editing
# ---------------------------------------------------------------------------

def _rule_url(m, category):
    rule = m.ImportanceRule.objects.get(category=category)
    return rule, f"{MODEL_URLS['importancerule']}{rule.pk}/change/"


def test_lower_a_threshold(staff_client, m, pipeline, make_user, make_alert):
    """Scenario: Lower a threshold."""
    rule, url = _rule_url(m, "markets")
    assert rule.min_severity == 3
    resp = staff_client.post(url, {"category": "markets", "min_severity": "2", "enabled": "on"})
    assert resp.status_code == 302
    rule.refresh_from_db()
    assert rule.min_severity == 2
    assert rule.enabled is True
    assert rule.updated_by_id == staff_client.staff_user.id
    assert rule.updated_at is not None
    alert = make_alert(make_user(), category="markets")
    pipeline.ingest()
    assert m.Notification.objects.filter(alert=alert, event__severity=2).exists()


def test_out_of_range_severity_rejected(staff_client, m):
    """Scenario: Out-of-range severity rejected."""
    rule, url = _rule_url(m, "markets")
    resp = staff_client.post(url, {"category": "markets", "min_severity": "5", "enabled": "on"})
    assert resp.status_code == 200
    assert resp.context["adminform"].form.errors
    rule.refresh_from_db()
    assert rule.min_severity == 3
    assert rule.updated_by_id is None


def test_rule_edit_not_retroactive(staff_client, m, pipeline, make_user, make_alert):
    """Scenario: Lower a threshold (applies only to events evaluated afterwards)."""
    alert = make_alert(make_user(), category="markets")
    pipeline.ingest()
    assert not m.Notification.objects.filter(alert=alert, event__severity=2).exists()
    _, url = _rule_url(m, "markets")
    staff_client.post(url, {"category": "markets", "min_severity": "2", "enabled": "on"})
    pipeline.ingest()  # unchanged fixtures: not re-evaluated
    assert not m.Notification.objects.filter(alert=alert, event__severity=2).exists()


# ---------------------------------------------------------------------------
# Requirement: Fixed rule set and disabled-rule warning
# ---------------------------------------------------------------------------

def test_rules_cannot_be_added_or_deleted(staff_client, m):
    """Scenario: Rules cannot be added or deleted."""
    html = staff_client.get(MODEL_URLS["importancerule"]).content.decode()
    assert f"{MODEL_URLS['importancerule']}add/" not in html
    assert 'value="delete_selected"' not in html
    add = staff_client.post(f"{MODEL_URLS['importancerule']}add/", {"category": "news", "min_severity": "1",
                                                                     "enabled": "on"})
    assert add.status_code == 403
    rule = m.ImportanceRule.objects.get(category="news")
    delete = staff_client.post(f"{MODEL_URLS['importancerule']}{rule.pk}/delete/", {"post": "yes"})
    assert delete.status_code == 403
    assert m.ImportanceRule.objects.count() == 3


def test_disabled_rule_warned(staff_client, m):
    """Scenario: Disabled rule warned."""
    from django.contrib import messages as dj_messages

    m.ImportanceRule.objects.filter(category="news").update(enabled=False)
    resp = staff_client.get(MODEL_URLS["importancerule"])
    assert resp.status_code == 200
    warnings = [text for level, text in _messages(resp) if level == dj_messages.WARNING]
    assert any("news" in w.lower() for w in warnings), warnings
    # AMBIGUITY: exact wording is not fixed; "will not alert" is checked loosely.
    assert any("news" in w.lower() and "alert" in w.lower() for w in warnings), warnings
    assert not any("disasters" in w.lower() or "markets" in w.lower() for w in warnings), warnings


def test_missing_rule_warned(staff_client, m):
    """Scenario: Disabled rule warned (a category with no rule at all is also named)."""
    from django.contrib import messages as dj_messages

    m.ImportanceRule.objects.filter(category="markets").delete()
    resp = staff_client.get(MODEL_URLS["importancerule"])
    warnings = [text for level, text in _messages(resp) if level == dj_messages.WARNING]
    assert any("markets" in w.lower() for w in warnings), warnings


def test_no_warning_when_all_rules_enabled(staff_client):
    """Scenario: Disabled rule warned (no warning when every category has an enabled rule)."""
    from django.contrib import messages as dj_messages

    resp = staff_client.get(MODEL_URLS["importancerule"])
    assert not [t for level, t in _messages(resp) if level == dj_messages.WARNING]


# ---------------------------------------------------------------------------
# Requirement: Ingest-now action
# ---------------------------------------------------------------------------

def _ingest_now_action(client):
    resp = client.get(MODEL_URLS["sourcesetting"])
    form = resp.context["action_form"]
    # AMBIGUITY: the action's internal name is not specified; it is found by its label.
    for value, label in form.fields["action"].choices:
        if value and "ingest" in str(label).lower():
            return value
    raise AssertionError("no 'ingest now' action offered on the source-setting list")


def test_ingest_now_on_fixtures(staff_client, m, all_sources):
    """Scenario: Ingest now on fixtures."""
    for s in all_sources():
        m.SourceSetting.objects.get_or_create(key=s.key)
    usgs = m.SourceSetting.objects.get(key="usgs")
    action = _ingest_now_action(staff_client)
    resp = staff_client.post(MODEL_URLS["sourcesetting"],
                             {"action": action, "_selected_action": [str(usgs.pk)], "index": "0",
                              "select_across": "0"}, follow=True)
    assert resp.status_code == 200
    assert m.Event.objects.filter(source="usgs").count() == 20
    assert not m.Event.objects.exclude(source="usgs").exists()  # only the selected source ran
    usgs.refresh_from_db()
    assert usgs.last_run_at is not None
    texts = [t for _, t in _messages(resp)]
    assert any("20" in t for t in texts), texts


def test_ingest_now_skips_disabled_source(staff_client, m, all_sources):
    """Scenario: Ingest now on fixtures (a disabled selected source is skipped and reported)."""
    for s in all_sources():
        m.SourceSetting.objects.get_or_create(key=s.key)
    m.SourceSetting.objects.filter(key="usgs").update(enabled=False)
    usgs = m.SourceSetting.objects.get(key="usgs")
    action = _ingest_now_action(staff_client)
    resp = staff_client.post(MODEL_URLS["sourcesetting"],
                             {"action": action, "_selected_action": [str(usgs.pk)], "index": "0",
                              "select_across": "0"}, follow=True)
    assert m.Event.objects.filter(source="usgs").count() == 0
    texts = " ".join(t for _, t in _messages(resp)).lower()
    assert "usgs" in texts and "skip" in texts


def test_ingest_now_also_dispatches(staff_client, m, all_sources, make_user, make_alert, mailoutbox):
    """Scenario: Ingest now on fixtures (ingest plus dispatch)."""
    for s in all_sources():
        m.SourceSetting.objects.get_or_create(key=s.key)
    alert = make_alert(make_user(), category="disasters", channel="email", destination="ana@example.com")
    usgs = m.SourceSetting.objects.get(key="usgs")
    staff_client.post(MODEL_URLS["sourcesetting"],
                      {"action": _ingest_now_action(staff_client), "_selected_action": [str(usgs.pk)],
                       "index": "0", "select_across": "0"}, follow=True)
    notes = m.Notification.objects.filter(alert=alert)
    assert notes.count() == 1  # only the M6.7 quake is severe in the recorded payload
    assert notes.get().status == "sent"
    assert len(mailoutbox) == 1
