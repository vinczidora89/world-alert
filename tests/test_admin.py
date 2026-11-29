import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from alerts.models import Alert, DeliveryAttempt, Event, ImportanceRule, Notification, SourceSetting

pytestmark = pytest.mark.django_db
User = get_user_model()
HOOK = "https://hooks.slack.com/services/T000/B000/XXXXabcd"
SECRET = "T000/B000/XXXXabcd"  # scrub: allow


@pytest.fixture
def admin_user():
    return User.objects.create_superuser("admin", "admin@example.com", "pw12345!")


@pytest.fixture
def ac(client, admin_user):
    client.force_login(admin_user)
    return client


@pytest.fixture
def slack_world(admin_user):
    u = User.objects.create_user("ana", password="pw12345!")  # scrub: allow
    alert = Alert.objects.create(user=u, category="disasters", channel="slack", destination=HOOK)
    ev = Event.objects.create(
        source="usgs", external_id="x1", category="disasters", title="Quake", occurred_at=timezone.now(), severity=3
    )
    n = Notification.objects.create(alert=alert, event=ev, status="failed", attempts=1)
    att = DeliveryAttempt.objects.create(
        notification=n, attempt_no=1, ok=False, error=f"HTTP 500 from {HOOK}"
    )
    return alert, ev, n, att


def url(model, kind, *args):
    return reverse(f"admin:alerts_{model}_{kind}", args=args)


def test_non_staff_denied(client):
    User.objects.create_user("bob", password="pw12345!")  # scrub: allow
    client.login(username="bob", password="pw12345!")  # scrub: allow
    for path in ("/admin/", url("event", "changelist")):
        r = client.get(path)
        assert r.status_code == 302 and r["Location"].startswith("/admin/login/")


def test_anonymous_denied(client):
    assert client.get("/admin/").status_code == 302


def test_staff_only_user_without_permissions_forbidden(client):
    User.objects.create_user("staffer", password="pw12345!", is_staff=True)  # scrub: allow
    client.login(username="staffer", password="pw12345!")  # scrub: allow
    assert client.get(url("event", "changelist")).status_code == 403


def test_superuser_index_lists_everything(ac):
    r = ac.get("/admin/")
    assert r.status_code == 200
    body = r.content.decode()
    for name in ("Events", "Notifications", "Delivery attempts", "Alerts", "Users", "Source settings", "Importance rules"):
        assert name in body


def test_read_only_models(ac, slack_world):
    alert, ev, n, att = slack_world
    for model, obj in (("event", ev), ("notification", n), ("deliveryattempt", att)):
        assert ac.get(url(model, "changelist")).status_code == 200
        assert ac.get(url(model, "change", obj.pk)).status_code == 200  # view works
        assert ac.get(url(model, "add")).status_code == 403
        assert ac.post(url(model, "delete", obj.pk), {"post": "yes"}).status_code == 403
    r = ac.post(url("event", "change", ev.pk), {"title": "Changed", "severity": 1})
    assert r.status_code == 403
    ev.refresh_from_db()
    assert ev.title == "Quake" and ev.severity == 3


def test_filter_failed_deliveries(ac, slack_world):
    _, _, n, _ = slack_world
    DeliveryAttempt.objects.create(notification=n, attempt_no=2, ok=True)
    r = ac.get(url("deliveryattempt", "changelist"), {"ok__exact": "0"})
    body = r.content.decode()
    assert "https://hooks.slack.com/…" in body and SECRET not in body
    assert r.context["cl"].result_count == 1


def test_event_and_notification_filters(ac, slack_world):
    assert ac.get(url("event", "changelist"), {"category": "disasters", "source": "usgs", "severity": "3"}).context["cl"].result_count == 1
    assert ac.get(url("notification", "changelist"), {"status": "sent"}).context["cl"].result_count == 0
    assert ac.get(url("notification", "changelist"), {"alert__channel": "slack"}).context["cl"].result_count == 1


def test_destination_absent_everywhere(ac, slack_world):
    alert, ev, n, att = slack_world
    # deactivate through the list_editable form
    r = ac.post(
        url("alert", "changelist"),
        {
            "form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1", "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000",
            "form-0-id": str(alert.pk), "_save": "Save",
        },
        follow=True,
    )
    assert r.status_code == 200
    alert.refresh_from_db()
    assert not alert.active
    pages = [
        url("alert", "changelist"), url("alert", "change", alert.pk),
        url("notification", "changelist"), url("notification", "change", n.pk),
        url("deliveryattempt", "changelist"), url("deliveryattempt", "change", att.pk),
        url("event", "change", ev.pk), "/admin/",
    ]
    for p in pages:
        body = ac.get(p).content.decode()
        assert SECRET not in body, p
        assert "XXXXabcd" not in body.replace("hooks.slack.com/…abcd", ""), p
    assert ("hooks.slack.com/…abcd") in ac.get(url("alert", "changelist")).content.decode()
    assert ("hooks.slack.com/…abcd") in ac.get(url("notification", "changelist")).content.decode()
    for e in LogEntry.objects.all():
        assert SECRET not in e.object_repr and SECRET not in e.get_change_message()
    assert LogEntry.objects.count() == 1
    # the index "recent actions" panel shows the action log
    assert SECRET not in ac.get("/admin/").content.decode()


def test_alert_change_form_has_no_raw_destination_field(ac, slack_world):
    alert = slack_world[0]
    r = ac.get(url("alert", "change", alert.pk))
    assert 'name="destination"' not in r.content.decode()
    assert ac.get(url("alert", "add")).status_code == 403
    assert ac.post(url("alert", "delete", alert.pk), {"post": "yes"}).status_code == 403


def test_deactivated_alert_gets_no_notification(ac, default_rules):
    from alerts.pipeline import ingest
    from alerts.sources.registry import get_source

    u = User.objects.create_user("ana", password="pw12345!")  # scrub: allow
    a = Alert.objects.create(user=u, category="disasters", channel="email", destination="ana@example.com", active=False)
    ingest([get_source("usgs")])
    assert not Notification.objects.filter(alert=a).exists()


def test_disable_source_via_list_editable(ac, default_rules):
    from alerts.pipeline import ingest

    ingest()  # creates SourceSetting rows
    s = SourceSetting.objects.get(key="fixture_markets")
    Event.objects.all().delete()
    data = {"form-TOTAL_FORMS": str(SourceSetting.objects.count()), "form-INITIAL_FORMS": str(SourceSetting.objects.count()),
            "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000", "_save": "Save"}
    for i, ss in enumerate(SourceSetting.objects.order_by("-pk")):  # changelist default order is -pk
        data[f"form-{i}-id"] = str(ss.pk)
        if ss.key != "fixture_markets":
            data[f"form-{i}-enabled"] = "on"
    r = ac.post(url("sourcesetting", "changelist"), data, follow=True)
    assert r.status_code == 200
    s.refresh_from_db()
    assert not s.enabled
    ingest()
    assert not Event.objects.filter(source="fixture_markets").exists()
    assert Event.objects.exists()


def test_ingest_now_on_usgs(ac, default_rules):
    from alerts.pipeline import ingest

    ingest([])  # sync settings rows
    s = SourceSetting.objects.get(key="usgs")
    r = ac.post(url("sourcesetting", "changelist"), {"action": "ingest_now", "_selected_action": [s.pk]}, follow=True)
    assert r.status_code == 200
    assert Event.objects.filter(source="usgs").exists()
    s.refresh_from_db()
    assert s.last_run_at is not None
    msgs = [str(m) for m in r.context["messages"]]
    n = Event.objects.filter(source="usgs").count()
    assert any(f"{n} events created" in m for m in msgs), msgs
    assert not Event.objects.exclude(source="usgs").exists()


def test_ingest_now_skips_disabled_and_dispatches(ac, default_rules):
    from alerts.pipeline import ingest

    ingest([])
    s = SourceSetting.objects.get(key="usgs")
    s.enabled = False
    s.save()
    u = User.objects.create_user("ana", password="pw12345!")  # scrub: allow
    Alert.objects.create(user=u, category="disasters", channel="email", destination="ana@example.com")
    r = ac.post(url("sourcesetting", "changelist"), {"action": "ingest_now", "_selected_action": [s.pk]}, follow=True)
    msgs = [str(m) for m in r.context["messages"]]
    assert any("Disabled, skipped: usgs" in m for m in msgs), msgs
    assert not Event.objects.exists()


def test_ingest_now_dispatches_notifications(ac, default_rules, mailoutbox):
    from alerts.pipeline import ingest

    ingest([])
    u = User.objects.create_user("ana", password="pw12345!")  # scrub: allow
    Alert.objects.create(user=u, category="disasters", channel="email", destination="ana@example.com")
    s = SourceSetting.objects.get(key="usgs")
    ac.post(url("sourcesetting", "changelist"), {"action": "ingest_now", "_selected_action": [s.pk]})
    assert Notification.objects.exists()
    assert not Notification.objects.filter(status="pending").exists()
    assert Notification.objects.filter(status="sent").exists()
    assert len(mailoutbox) == Notification.objects.filter(status="sent").count()


def test_rule_edit_records_editor_and_applies(ac, admin_user, default_rules):
    rule = ImportanceRule.objects.get(category="markets")
    assert rule.min_severity == 3
    r = ac.post(url("importancerule", "change", rule.pk), {"min_severity": "2", "enabled": "on"})
    assert r.status_code == 302
    rule.refresh_from_db()
    assert rule.min_severity == 2 and rule.updated_by == admin_user


def test_rule_severity_out_of_range_rejected(ac, default_rules):
    rule = ImportanceRule.objects.get(category="markets")
    r = ac.post(url("importancerule", "change", rule.pk), {"min_severity": "5", "enabled": "on"})
    assert r.status_code == 200
    assert "errorlist" in r.content.decode()
    rule.refresh_from_db()
    assert rule.min_severity == 3 and rule.updated_by is None


def test_rules_cannot_be_added_or_deleted(ac, default_rules):
    r = ac.get(url("importancerule", "changelist"))
    body = r.content.decode()
    assert r.context["has_add_permission"] is False
    assert "/alerts/importancerule/add/" not in body
    assert "delete_selected" not in body
    rule = ImportanceRule.objects.first()
    assert ac.get(url("importancerule", "add")).status_code == 403
    assert ac.post(url("importancerule", "add"), {"category": "news", "min_severity": 1}).status_code == 403
    assert ac.post(url("importancerule", "delete", rule.pk), {"post": "yes"}).status_code == 403
    assert ImportanceRule.objects.count() == 3


def test_disabled_rule_warned(ac, default_rules):
    ImportanceRule.objects.filter(category="news").update(enabled=False)
    body = ac.get(url("importancerule", "changelist")).content.decode()
    assert "No enabled importance rule for &#x27;news&#x27;" in body or "No enabled importance rule for 'news'" in body
    assert "will not alert" in body


def test_no_warning_when_all_enabled(ac, default_rules):
    assert "will not alert" not in ac.get(url("importancerule", "changelist")).content.decode()
