"""Black-box acceptance tests: alert-management (spec/specs/alert-management/spec.md)."""

import pytest

pytestmark = pytest.mark.django_db

PASSWORD = "pw-Secret-123"  # scrub: allow


# ---------------------------------------------------------------------------
# Requirement: Authentication required
# ---------------------------------------------------------------------------

def test_anonymous_access_redirected(client):
    """Scenario: Anonymous access redirected."""
    resp = client.get("/alerts/")
    assert resp.status_code == 302
    assert resp["Location"].startswith("/accounts/login/")


def test_anonymous_toggle_redirected(client, make_user, make_alert, m):
    """Scenario: Anonymous access redirected (toggle URL)."""
    alert = make_alert(make_user())
    resp = client.post(f"/alerts/{alert.id}/toggle/")
    assert resp.status_code == 302
    assert "/accounts/login/" in resp["Location"]
    alert.refresh_from_db()
    assert alert.active is True


def test_login_then_list(client, make_user, make_alert, bb):
    """Scenario: Login then list."""
    ana = make_user("ana", password=PASSWORD)  # scrub: allow
    make_alert(ana, category="disasters", channel="slack", destination=bb.SLACK_SECRET_URL)
    resp = client.post("/accounts/login/", {"username": "ana", "password": PASSWORD})  # scrub: allow
    assert resp.status_code == 302
    assert resp["Location"] == "/alerts/"
    page = client.get("/alerts/")
    assert page.status_code == 200
    assert bb.SLACK_MASKED in page.content.decode()


def test_login_with_wrong_password_fails(client, make_user):
    """Scenario: Login then list (invalid credentials do not log in)."""
    make_user("ana", password=PASSWORD)  # scrub: allow
    resp = client.post("/accounts/login/", {"username": "ana", "password": "wrong"})
    assert resp.status_code == 200
    assert client.get("/alerts/").status_code == 302


def test_inactive_user_cannot_log_in(client, make_user):
    """Scenario: Login then list (only active users)."""
    make_user("bob", password=PASSWORD, is_active=False)  # scrub: allow
    client.post("/accounts/login/", {"username": "bob", "password": PASSWORD})  # scrub: allow
    assert client.get("/alerts/").status_code == 302


def test_logout_is_post(client, make_user):
    """Scenario: Login then list (log out with a POST request)."""
    client.force_login(make_user())
    resp = client.post("/accounts/logout/")
    assert resp.status_code in (200, 302)
    assert client.get("/alerts/").status_code == 302


# ---------------------------------------------------------------------------
# Requirement: List my alerts
# ---------------------------------------------------------------------------

def test_other_users_alerts_hidden(client, make_user, make_alert, get_channel, bb):
    """Scenario: Other users' alerts hidden."""
    a = make_user("user_a")
    b = make_user("user_b")
    make_alert(a, category="disasters", channel="slack", destination=bb.SLACK_SECRET_URL)
    b_url = "https://hooks.slack.com/services/T999/B999/ZZZZwxyz"  # scrub: allow
    make_alert(b, category="markets", channel="slack", destination=b_url)
    client.force_login(a)
    html = client.get("/alerts/").content.decode()
    assert bb.SLACK_MASKED in html
    assert bb.SLACK_SECRET_PART not in html
    assert bb.SLACK_SECRET_URL not in html
    assert "wxyz" not in html
    assert "T999" not in html


def test_list_shows_channel_label_and_masked_email(client, make_user, make_alert, get_channel):
    """Scenario: Other users' alerts hidden (list shows category, channel label, masked destination)."""
    a = make_user("user_a")
    make_alert(a, category="news", channel="email", destination="ana@example.com")
    client.force_login(a)
    html = client.get("/alerts/").content.decode()
    assert "a***@example.com" in html
    assert "ana@example.com" not in html
    assert get_channel("email").label in html
    # AMBIGUITY: category may be shown as value or label; both are "news"/"News".
    assert "news" in html.lower()


# ---------------------------------------------------------------------------
# Requirement: Create an alert
# ---------------------------------------------------------------------------

def test_valid_email_alert(client, make_user, m, settings):
    """Scenario: Valid email alert."""
    settings.WORLD_ALERT_EMAIL_DOMAIN = "example.com"
    a = make_user("user_a")
    client.force_login(a)
    resp = client.post("/alerts/", {"category": "disasters", "channel": "email", "destination": "ana@example.com"})
    assert resp.status_code == 302
    assert resp["Location"].endswith("/alerts/")
    alerts = list(m.Alert.objects.all())
    assert len(alerts) == 1
    al = alerts[0]
    assert (al.user_id, al.category, al.channel, al.destination, al.active) == (
        a.id, "disasters", "email", "ana@example.com", True)


def test_valid_slack_alert(client, make_user, m, settings, bb):
    """Scenario: Valid email alert (Slack variant with an allowlisted webhook)."""
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com"]
    a = make_user()
    client.force_login(a)
    resp = client.post("/alerts/", {"category": "news", "channel": "slack", "destination": bb.SLACK_SECRET_URL})
    assert resp.status_code == 302
    assert m.Alert.objects.get(user=a).channel == "slack"


def test_invalid_slack_destination(client, make_user, m, allow_loopback_slack):
    """Scenario: Invalid Slack destination."""
    client.force_login(make_user())
    resp = client.post("/alerts/", {"category": "disasters", "channel": "slack",
                                    "destination": "http://169.254.169.254/"})
    assert resp.status_code == 200
    form = resp.context.get("form") if resp.context else None
    if form is not None:
        assert form.errors
    assert m.Alert.objects.count() == 0


def test_unregistered_channel_rejected(client, make_user, m):
    """Scenario: Invalid Slack destination (channel must be a registered one)."""
    client.force_login(make_user())
    resp = client.post("/alerts/", {"category": "disasters", "channel": "pager", "destination": "x"})
    assert resp.status_code == 200
    assert m.Alert.objects.count() == 0


def test_unknown_category_rejected(client, make_user, m):
    """Scenario: Invalid Slack destination (category must be one of the fixed three)."""
    client.force_login(make_user())
    resp = client.post("/alerts/", {"category": "sports", "channel": "email", "destination": "ana@example.com"})
    assert resp.status_code == 200
    assert m.Alert.objects.count() == 0


def test_owner_cannot_be_forged(client, make_user, m):
    """Scenario: Owner cannot be forged."""
    a = make_user("user_a")
    b = make_user("user_b")
    client.force_login(a)
    resp = client.post("/alerts/", {"category": "news", "channel": "email", "destination": "ana@example.com",
                                    "user": str(b.id)})
    assert resp.status_code == 302
    assert m.Alert.objects.get().user_id == a.id
    assert not m.Alert.objects.filter(user=b).exists()


def test_create_requires_csrf(make_user, m):
    """Scenario: Valid email alert (CSRF on by default, design §10)."""
    from django.test import Client

    c = Client(enforce_csrf_checks=True)
    c.force_login(make_user())
    resp = c.post("/alerts/", {"category": "news", "channel": "email", "destination": "ana@example.com"})
    assert resp.status_code == 403
    assert m.Alert.objects.count() == 0


# ---------------------------------------------------------------------------
# Requirement: Turn my alert on or off
# ---------------------------------------------------------------------------

def test_switch_own_alert_off_and_on(client, make_user, make_alert):
    """Scenario: Switch own alert off and on."""
    a = make_user("user_a")
    alert = make_alert(a, category="news", channel="email", destination="ana@example.com")
    client.force_login(a)
    url = f"/alerts/{alert.id}/toggle/"

    client.post(url)
    alert.refresh_from_db()
    assert alert.active is False
    assert "a***@example.com" in client.get("/alerts/").content.decode()

    client.post(url)
    alert.refresh_from_db()
    assert alert.active is True
    assert "a***@example.com" in client.get("/alerts/").content.decode()


def test_toggled_off_alert_is_not_matched(client, make_user, make_alert, make_event, pipeline, m):
    """Scenario: Switch own alert off and on (an alert that is off is never matched)."""
    a = make_user()
    alert = make_alert(a, category="disasters")
    client.force_login(a)
    client.post(f"/alerts/{alert.id}/toggle/")
    pipeline.evaluate(make_event(category="disasters", severity=4))
    assert not m.Notification.objects.filter(alert=alert).exists()


def test_toggle_someone_elses_alert(client, make_user, make_alert):
    """Scenario: Toggle someone else's alert."""
    a = make_user("user_a")
    b = make_user("user_b")
    b_alert = make_alert(b)
    client.force_login(a)
    resp = client.post(f"/alerts/{b_alert.id}/toggle/")
    assert resp.status_code == 404
    b_alert.refresh_from_db()
    assert b_alert.active is True


def test_toggle_nonexistent_alert(client, make_user):
    """Scenario: Toggle someone else's alert (unknown id is also 404)."""
    client.force_login(make_user())
    assert client.post("/alerts/999999/toggle/").status_code == 404


def test_get_does_not_toggle(client, make_user, make_alert):
    """Scenario: GET does not toggle."""
    a = make_user()
    alert = make_alert(a)
    client.force_login(a)
    resp = client.get(f"/alerts/{alert.id}/toggle/")
    assert resp.status_code == 405
    alert.refresh_from_db()
    assert alert.active is True


def test_alerts_cannot_be_deleted(m, make_user, make_alert, make_event, make_notification):
    """Scenario: Switch own alert off and on (alerts are never deleted; history kept, PROTECT)."""
    from django.db.models import ProtectedError

    alert = make_alert(make_user())
    make_notification(alert, make_event())
    with pytest.raises(ProtectedError):
        alert.delete()
