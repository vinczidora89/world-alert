"""Black-box acceptance tests: notification-delivery (spec/specs/notification-delivery/spec.md)."""

import logging
import os

import pytest
from django.core.exceptions import ValidationError

from alerts.dispatch import dispatch  # C-030: design §3 now names the module (was assumed alerts.pipeline)

pytestmark = pytest.mark.django_db


class DummyChannel:
    """A third channel, defined only in the test (design §6 "How to add a channel")."""

    key = "dummy"
    label = "Dummy"

    def __init__(self, on_send=None):
        self.sent = []
        self.on_send = on_send

    def validate_destination(self, value):
        return value

    def mask(self, value):
        return "dummy:***"

    def send(self, destination, message):
        self.sent.append((destination, message))
        if self.on_send:
            hook, self.on_send = self.on_send, None
            hook()


# ---------------------------------------------------------------------------
# Requirement: Channel contract and registry
# ---------------------------------------------------------------------------

def test_builtin_channels_registered(get_channel):
    """Scenario: Registered channel appears in the alert form (built-ins email and slack exist)."""
    for key in ("email", "slack"):
        ch = get_channel(key)
        assert ch.key == key
        assert isinstance(ch.label, str) and ch.label
        for attr in ("validate_destination", "mask", "send"):
            assert callable(getattr(ch, attr))


def test_duplicate_channel_key_raises(register_channel):
    """Scenario: Dummy third channel works end to end (duplicate keys raise, design §6)."""
    register_channel(DummyChannel())
    with pytest.raises(Exception):  # noqa: B017 - the spec names no exception type (black-box)
        register_channel(DummyChannel())


def test_dummy_third_channel_works_end_to_end(m, pipeline, register_channel, make_user, make_alert):
    """Scenario: Dummy third channel works end to end."""
    dummy = DummyChannel()
    register_channel(dummy)
    alert = make_alert(make_user(), category="disasters", channel="dummy", destination="dummy-dest-42")
    pipeline.ingest()
    dispatch()
    notes = m.Notification.objects.filter(alert=alert)
    assert notes.exists(), "fixtures contain a severe disasters event"
    assert set(notes.values_list("status", flat=True)) == {"sent"}
    assert dummy.sent and {d for d, _ in dummy.sent} == {"dummy-dest-42"}
    assert len(dummy.sent) == notes.count()
    msg = dummy.sent[0][1]
    # design §4: Message(subject, text, url)
    assert hasattr(msg, "subject") and hasattr(msg, "text") and hasattr(msg, "url")


def test_registered_channel_appears_in_the_alert_form(client, register_channel, make_user):
    """Scenario: Registered channel appears in the alert form."""
    register_channel(DummyChannel())
    client.force_login(make_user())
    resp = client.get("/alerts/")
    assert resp.status_code == 200
    html = resp.content.decode()
    for key in ("email", "slack", "dummy"):
        assert f'value="{key}"' in html, key


# ---------------------------------------------------------------------------
# Requirement: Email destinations restricted to the company domain
# ---------------------------------------------------------------------------

def test_company_address_accepted(get_channel, client, make_user, m):
    """Scenario: Company address accepted."""
    get_channel("email").validate_destination("Ana@Example.com")  # must not raise
    user = make_user()
    client.force_login(user)
    resp = client.post("/alerts/", {"category": "news", "channel": "email", "destination": "Ana@Example.com"})
    assert resp.status_code == 302
    assert m.Alert.objects.filter(user=user, channel="email").count() == 1
    # AMBIGUITY: whether the stored address is normalised (e.g. lower-cased) is not specified.
    assert m.Alert.objects.get(user=user).destination.lower() == "ana@example.com"


@pytest.mark.parametrize("value", ["ana@other.example", "ana@example.com.evil.example", "ana@sub.example.com"])
def test_foreign_or_look_alike_domain_rejected(value, get_channel, client, make_user, m):
    """Scenario: Foreign or look-alike domain rejected."""
    with pytest.raises(ValidationError):
        get_channel("email").validate_destination(value)
    client.force_login(make_user())
    resp = client.post("/alerts/", {"category": "news", "channel": "email", "destination": value})
    assert resp.status_code == 200
    assert m.Alert.objects.count() == 0


@pytest.mark.parametrize("value", ["not-an-email", "ana@", "@example.com"])
def test_syntactically_invalid_email_rejected(value, get_channel):
    """Scenario: Foreign or look-alike domain rejected (syntactic validity first)."""
    with pytest.raises(ValidationError):
        get_channel("email").validate_destination(value)


def test_company_domain_comes_from_setting(settings, get_channel):
    """Scenario: Company address accepted (configured company domain)."""
    settings.WORLD_ALERT_EMAIL_DOMAIN = "corp.test"
    get_channel("email").validate_destination("ana@corp.test")
    with pytest.raises(ValidationError):
        get_channel("email").validate_destination("ana@example.com")


# ---------------------------------------------------------------------------
# Requirement: Slack webhook destinations restricted to allowlisted HTTPS hosts
# ---------------------------------------------------------------------------

@pytest.fixture
def default_slack_hosts(settings):
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com"]
    return settings


def test_real_slack_webhook_accepted(default_slack_hosts, get_channel, bb):
    """Scenario: Real Slack webhook accepted."""
    get_channel("slack").validate_destination(bb.SLACK_SECRET_URL)


@pytest.mark.parametrize("value", ["http://169.254.169.254/latest/meta-data/", "https://169.254.169.254/"])
def test_ssrf_to_cloud_metadata_rejected(value, allow_loopback_slack, get_channel, client, make_user, m):
    """Scenario: SSRF to cloud metadata rejected."""
    with pytest.raises(ValidationError):
        get_channel("slack").validate_destination(value)
    client.force_login(make_user())
    resp = client.post("/alerts/", {"category": "news", "channel": "slack", "destination": value})
    assert resp.status_code == 200
    assert m.Alert.objects.count() == 0


@pytest.mark.parametrize("value", [
    "http://hooks.slack.com/services/x",
    "https://evil.example/hook",
    "https://hooks.slack.com.evil.example/x",
    "https://hooks.slack.com@evil.example/x",
])
def test_non_allowlisted_non_https_or_disguised_hosts_rejected(value, default_slack_hosts, get_channel):
    """Scenario: Non-allowlisted, non-HTTPS or disguised hosts rejected."""
    with pytest.raises(ValidationError):
        get_channel("slack").validate_destination(value)


def test_userinfo_trick_rejected_even_with_loopback_allowlisted(allow_loopback_slack, get_channel):
    """Scenario: Non-allowlisted, non-HTTPS or disguised hosts rejected (userinfo, design §8)."""
    for value in ("https://evil.example@hooks.slack.com/x", "http://user@127.0.0.1:8765/hook"):  # scrub: allow
        with pytest.raises(ValidationError):
            get_channel("slack").validate_destination(value)


def test_local_mock_only_when_allowlisted(settings, get_channel):
    """Scenario: Local mock only when allowlisted."""
    url = "http://127.0.0.1:8765/hook"
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com", "127.0.0.1"]
    get_channel("slack").validate_destination(url)
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com"]
    with pytest.raises(ValidationError):
        get_channel("slack").validate_destination(url)


def test_http_only_for_loopback_even_if_allowlisted(settings, get_channel):
    """Scenario: Local mock only when allowlisted (http only for 127.0.0.1/localhost)."""
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com", "127.0.0.1", "intranet.example"]
    with pytest.raises(ValidationError):
        get_channel("slack").validate_destination("http://intranet.example/hook")


@pytest.mark.parametrize("value", ["http://127.0.0.1:8000/admin/", "http://localhost:6379/"])
def test_default_settings_reject_loopback(value, default_slack_hosts, get_channel):
    """Scenario: Default settings reject loopback."""
    with pytest.raises(ValidationError):
        get_channel("slack").validate_destination(value)


@pytest.mark.skipif("WORLD_ALERT_SLACK_ALLOWED_HOSTS" in os.environ, reason="env overrides the default")
def test_default_allowlist_has_no_loopback():
    """Scenario: Default settings reject loopback (shipped default allowlist)."""
    from django.conf import settings as dj

    hosts = dj.WORLD_ALERT_SLACK_ALLOWED_HOSTS
    if isinstance(hosts, str):
        hosts = [h.strip() for h in hosts.split(",")]
    hosts = [h.lower() for h in hosts]
    assert "hooks.slack.com" in hosts
    assert not ({"127.0.0.1", "localhost", "::1"} & set(hosts))


# ---------------------------------------------------------------------------
# Requirement: Slack delivery does not follow redirects
# ---------------------------------------------------------------------------

def test_redirect_is_a_failure(m, pipeline, mock_server, allow_loopback_slack, make_user, make_alert, make_event,
                               make_notification):
    """Scenario: Redirect is a failure."""
    target = mock_server()
    hook = mock_server()
    hook.redirect_to = target.url("/stolen")
    alert = make_alert(make_user(), category="disasters", channel="slack", destination=hook.url("/hook"))
    n = make_notification(alert, make_event(category="disasters", severity=3))
    dispatch()
    assert len(hook.requests) == 1
    assert target.requests == []
    attempt = m.DeliveryAttempt.objects.get(notification=n)
    assert attempt.ok is False
    n.refresh_from_db()
    assert n.status in ("pending", "failed") and n.status != "sent"
    assert n.attempts == 1


# ---------------------------------------------------------------------------
# Requirement: Destination masking
# ---------------------------------------------------------------------------

def test_slack_url_masked(get_channel, bb):
    """Scenario: Slack URL masked."""
    assert get_channel("slack").mask(bb.SLACK_SECRET_URL) == bb.SLACK_MASKED


def test_email_masked(get_channel):
    """Scenario: Email masked."""
    assert get_channel("email").mask("ana@example.com") == "a***@example.com"


def test_error_text_never_contains_the_raw_destination(m, pipeline, get_channel, monkeypatch, make_user,
                                                       make_alert, make_event, make_notification, bb, caplog):
    """Scenario: Error text never contains the raw destination."""
    slack = get_channel("slack")

    def failing_send(self, destination, message):
        raise RuntimeError(f"could not POST to {destination}: boom")

    monkeypatch.setattr(type(slack), "send", failing_send)
    alert = make_alert(make_user(), category="disasters", channel="slack", destination=bb.SLACK_SECRET_URL)
    n = make_notification(alert, make_event(category="disasters", severity=3))
    with caplog.at_level(logging.DEBUG):
        dispatch()
    attempt = m.DeliveryAttempt.objects.get(notification=n)
    assert attempt.ok is False
    assert bb.SLACK_SECRET_PART not in attempt.error
    assert bb.SLACK_SECRET_URL not in attempt.error
    assert bb.SLACK_MASKED in attempt.error
    assert bb.SLACK_SECRET_PART not in caplog.text


def test_alert_str_never_contains_destination(make_user, make_alert, make_event, make_notification, bb):
    """Scenario: Slack URL masked (Alert/Notification __str__, design §4)."""
    alert = make_alert(make_user("ana"), category="disasters", channel="slack", destination=bb.SLACK_SECRET_URL)
    n = make_notification(alert, make_event())
    for text in (str(alert), str(n)):
        assert bb.SLACK_SECRET_PART not in text
        assert "hooks.slack.com/services" not in text
    assert str(alert) == f"Alert #{alert.id} · ana · disasters · slack"


# ---------------------------------------------------------------------------
# Requirement: Concurrent dispatch sends each notification at most once
# ---------------------------------------------------------------------------

def test_two_dispatch_runs_over_the_same_pending_row(m, pipeline, register_channel, make_user, make_alert,
                                                     make_event, make_notification):
    """Scenario: Two dispatch runs over the same pending row.

    Run A loads both pending rows, then (inside its first send) run B starts
    and processes the remaining row. When A reaches that row it still holds it
    from its pending query and must not send it again.
    """
    # AMBIGUITY: the spec does not say how the overlap is produced; a nested
    # dispatch() call from inside the channel's send is used as the second run.
    dummy = DummyChannel(on_send=lambda: dispatch())
    register_channel(dummy)
    u = make_user()
    a1 = make_alert(u, category="disasters", channel="dummy", destination="d1")
    a2 = make_alert(u, category="disasters", channel="dummy", destination="d2")
    ev = make_event(category="disasters", severity=3)
    n1 = make_notification(a1, ev)
    n2 = make_notification(a2, ev)
    dispatch()
    assert sorted(d for d, _ in dummy.sent) == ["d1", "d2"]
    for n in (n1, n2):
        n.refresh_from_db()
        assert n.status == "sent"
        assert m.DeliveryAttempt.objects.filter(notification=n).count() == 1


def test_sending_row_is_not_retried(m, pipeline, register_channel, make_user, make_alert, make_event,
                                    make_notification):
    """Scenario: Two dispatch runs over the same pending row (a `sending` row is not retried)."""
    dummy = DummyChannel()
    register_channel(dummy)
    alert = make_alert(make_user(), category="disasters", channel="dummy", destination="d1")
    n = make_notification(alert, make_event(), status="sending")
    dispatch()
    assert dummy.sent == []
    n.refresh_from_db()
    assert n.status == "sending"
    assert not m.DeliveryAttempt.objects.filter(notification=n).exists()


# ---------------------------------------------------------------------------
# Requirement: Dispatch records every attempt
# ---------------------------------------------------------------------------

def test_successful_email_delivery(m, pipeline, make_user, make_alert, make_event, make_notification, mailoutbox):
    """Scenario: Successful email delivery."""
    alert = make_alert(make_user(), category="disasters", channel="email", destination="ana@example.com")
    ev = make_event(category="disasters", severity=3, title="Big flood in BB-town")
    n = make_notification(alert, ev)
    dispatch()
    assert len(mailoutbox) == 1
    msg = mailoutbox[0]
    assert msg.to == ["ana@example.com"]
    full = f"{msg.subject}\n{msg.body}"
    assert "Big flood in BB-town" in full
    # AMBIGUITY: the severity label's exact casing is not fixed (design shows "SEVERE" in the subject).
    assert "severe" in full.lower()
    assert ev.url in msg.body
    n.refresh_from_db()
    assert n.status == "sent"
    assert n.sent_at is not None
    assert n.attempts == 1
    attempts = list(m.DeliveryAttempt.objects.filter(notification=n))
    assert len(attempts) == 1
    assert attempts[0].ok is True
    assert attempts[0].attempt_no == 1
    assert attempts[0].at is not None


def test_email_subject_format(pipeline, make_user, make_alert, make_event, make_notification, mailoutbox):
    """Scenario: Successful email delivery (subject format, design §4)."""
    alert = make_alert(make_user(), category="disasters", channel="email", destination="ana@example.com")
    make_notification(alert, make_event(category="disasters", severity=3, title="Quake X"))
    dispatch()
    assert mailoutbox[0].subject == "[World Alert] SEVERE · disasters: Quake X"


def test_successful_slack_delivery(m, pipeline, mock_slack, make_user, make_alert, make_event, make_notification):
    """Scenario: Successful Slack delivery."""
    alert = make_alert(make_user(), category="disasters", channel="slack", destination=mock_slack.url("/hook"))
    n = make_notification(alert, make_event(category="disasters", severity=3, title="Slack-worthy quake"))
    dispatch()
    posts = [r for r in mock_slack.requests if r["method"] == "POST"]
    assert len(posts) == 1
    assert posts[0]["path"] == "/hook"
    assert posts[0]["headers"].get("content-type", "").startswith("application/json")
    assert isinstance(posts[0]["json"], dict)
    assert "Slack-worthy quake" in posts[0]["json"]["text"]
    n.refresh_from_db()
    assert n.status == "sent"


def test_dispatch_oldest_first(m, pipeline, register_channel, make_user, make_alert, make_event,
                               make_notification):
    """Scenario: Successful email delivery (pending notifications processed oldest first)."""
    dummy = DummyChannel()
    register_channel(dummy)
    u = make_user()
    ev = make_event()
    first = make_notification(make_alert(u, channel="dummy", destination="first"), ev)
    second = make_notification(make_alert(u, channel="dummy", destination="second"), ev)
    assert first.created_at <= second.created_at
    dispatch()
    assert [d for d, _ in dummy.sent] == ["first", "second"]


# ---------------------------------------------------------------------------
# Requirement: Retry across runs, then fail
# ---------------------------------------------------------------------------

def test_three_failures_lead_to_failed(m, pipeline, mock_slack, make_user, make_alert, make_event,
                                       make_notification):
    """Scenario: Three failures lead to failed."""
    mock_slack.default_status = 500
    alert = make_alert(make_user(), category="disasters", channel="slack", destination=mock_slack.url("/hook"))
    n = make_notification(alert, make_event(category="disasters", severity=3))
    for run, expected in ((1, "pending"), (2, "pending"), (3, "failed")):
        dispatch()
        n.refresh_from_db()
        assert (n.status, n.attempts) == (expected, run)
    attempts = m.DeliveryAttempt.objects.filter(notification=n).order_by("attempt_no")
    assert [a.attempt_no for a in attempts] == [1, 2, 3]
    assert not any(a.ok for a in attempts)
    dispatch()
    assert m.DeliveryAttempt.objects.filter(notification=n).count() == 3
    assert len(mock_slack.requests) == 3


def test_dispatch_does_not_sleep(pipeline, mock_slack, make_user, make_alert, make_event, make_notification,
                                 monkeypatch):
    """Scenario: Three failures lead to failed (no sleep or retry within a run)."""
    import time

    def no_sleep(*a, **k):
        raise AssertionError("dispatch must not sleep")

    monkeypatch.setattr(time, "sleep", no_sleep)
    mock_slack.default_status = 500
    alert = make_alert(make_user(), category="disasters", channel="slack", destination=mock_slack.url("/hook"))
    make_notification(alert, make_event())
    dispatch()
    assert len(mock_slack.requests) == 1


def test_recovery_on_a_later_run(m, pipeline, mock_slack, make_user, make_alert, make_event, make_notification):
    """Scenario: Recovery on a later run."""
    mock_slack.statuses = [500]
    alert = make_alert(make_user(), category="disasters", channel="slack", destination=mock_slack.url("/hook"))
    n = make_notification(alert, make_event(category="disasters", severity=3))
    dispatch()
    dispatch()
    n.refresh_from_db()
    assert n.status == "sent"
    attempts = list(m.DeliveryAttempt.objects.filter(notification=n).order_by("attempt_no"))
    assert [(a.attempt_no, a.ok) for a in attempts] == [(1, False), (2, True)]


# ---------------------------------------------------------------------------
# Requirement: Dispatch skips notifications of inactive alerts or users
# ---------------------------------------------------------------------------

def test_alert_deactivated_before_dispatch(m, pipeline, make_user, make_alert, make_event, make_notification,
                                           mailoutbox):
    """Scenario: Alert deactivated before dispatch."""
    alert = make_alert(make_user(), category="disasters")
    n = make_notification(alert, make_event())
    alert.active = False
    alert.save()
    dispatch()
    assert mailoutbox == []
    assert not m.DeliveryAttempt.objects.filter(notification=n).exists()
    n.refresh_from_db()
    assert n.status == "skipped"


def test_user_deactivated_before_dispatch(m, pipeline, make_user, make_alert, make_event, make_notification,
                                          mailoutbox):
    """Scenario: Alert deactivated before dispatch (user variant of the requirement)."""
    user = make_user()
    n = make_notification(make_alert(user), make_event())
    user.is_active = False
    user.save()
    dispatch()
    assert mailoutbox == []
    n.refresh_from_db()
    assert n.status == "skipped"
    assert not m.DeliveryAttempt.objects.filter(notification=n).exists()


def test_reactivation_does_not_send_stale_notifications(m, pipeline, make_user, make_alert, make_event,
                                                        make_notification, mailoutbox):
    """Scenario: Reactivation does not send stale notifications."""
    alert = make_alert(make_user(), active=False)
    n = make_notification(alert, make_event())
    dispatch()
    n.refresh_from_db()
    assert n.status == "skipped"
    alert.active = True
    alert.save()
    dispatch()
    assert mailoutbox == []
    n.refresh_from_db()
    assert n.status == "skipped"
    assert not m.DeliveryAttempt.objects.filter(notification=n).exists()


# ---------------------------------------------------------------------------
# Requirement: Unknown channel is a recorded failure
# ---------------------------------------------------------------------------

def test_channel_removed_from_code(m, pipeline, make_user, make_alert, make_event, make_notification, mailoutbox):
    """Scenario: Channel removed from code."""
    u = make_user()
    ev = make_event()
    pager = make_notification(make_alert(u, channel="pager", destination="pager-123"), ev)
    email = make_notification(make_alert(u, channel="email", destination="ana@example.com"), ev)
    dispatch()
    attempt = m.DeliveryAttempt.objects.get(notification=pager)
    assert attempt.ok is False
    assert "unknown channel" in attempt.error.lower()
    pager.refresh_from_db()
    assert pager.attempts == 1
    assert pager.status == "pending"  # normal retry rule: attempts 1 < max 3
    email.refresh_from_db()
    assert email.status == "sent"
    assert len(mailoutbox) == 1
