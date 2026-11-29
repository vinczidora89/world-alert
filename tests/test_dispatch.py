from datetime import UTC, datetime
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from alerts.channels.base import DeliveryError
from alerts.channels.registry import register_channel
from alerts.channels.slack import SlackChannel
from alerts.dispatch import dispatch
from alerts.models import Alert, DeliveryAttempt, Event, Notification
from alerts.pipeline import ingest
from alerts.sources.fixture import FixtureDisastersSource

User = get_user_model()
pytestmark = pytest.mark.django_db
S = Notification.Status


def make_user(name="ana", active=True):
    return User.objects.create_user(name, f"{name}@example.com", "pw", is_active=active)


def make_event(ext="e1", title="Big quake"):
    return Event.objects.create(
        source="s", external_id=ext, category="disasters", title=title, url="https://example.org/q",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC), severity=3,
    )


def make_notification(channel="email", destination="ana@example.com", user=None, active=True, event=None):
    user = user or make_user()
    a = Alert.objects.create(user=user, category="disasters", channel=channel, destination=destination, active=active)
    return Notification.objects.create(alert=a, event=event or make_event())


def test_email_delivery_recorded(mailoutbox):
    n = make_notification()
    report = dispatch()
    n.refresh_from_db()
    assert (report.sent, n.status, n.attempts) == (1, S.SENT, 1) and n.sent_at
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["ana@example.com"]
    assert "Big quake" in mailoutbox[0].body and "SEVERE" in mailoutbox[0].body
    assert "https://example.org/q" in mailoutbox[0].body
    att = n.delivery_attempts.get()
    assert att.ok and att.attempt_no == 1 and att.error == ""


def test_slack_delivery_to_mock(mock_webhook):
    n = make_notification("slack", mock_webhook.url)
    dispatch()
    n.refresh_from_db()
    assert n.status == S.SENT
    assert len(mock_webhook.received) == 1 and "Big quake" in mock_webhook.received[0]["text"]


def test_oldest_first(mailoutbox):
    u = make_user()
    first = make_notification(user=u, event=make_event("a", "First"))
    second = make_notification(user=u, event=make_event("b", "Second"))
    Notification.objects.filter(pk=first.pk).update(created_at=datetime(2020, 1, 1, tzinfo=UTC))
    dispatch()
    assert [m.subject.split(": ")[-1] for m in mailoutbox] == ["First", "Second"]
    assert second.pk != first.pk


def test_two_runs_over_same_pending_row_send_once(mailoutbox):
    n = make_notification()
    stale = list(Notification.objects.filter(status=S.PENDING))
    r1 = dispatch()
    r2 = dispatch(notifications=stale)  # second run still holds the row from its earlier query
    assert (r1.sent, r2.sent, r2.lost_claim) == (1, 0, 1)
    assert len(mailoutbox) == 1 and DeliveryAttempt.objects.filter(notification=n).count() == 1


def test_claimed_row_left_sending_is_not_retried(mailoutbox):
    n = make_notification()
    Notification.objects.filter(pk=n.pk).update(status=S.SENDING)
    assert dispatch().sent == 0 and not mailoutbox
    n.refresh_from_db()
    assert n.status == S.SENDING


def test_claim_is_conditional_update_sent_while_sending(channel_registry):
    """The channel observes the row as `sending` while the send is in flight."""
    seen = []

    class Spy:
        key, label = "spy", "Spy"

        def send(self, destination, message):
            seen.append(Notification.objects.get().status)

    register_channel(Spy())
    make_notification("spy", "x")
    dispatch()
    assert seen == [S.SENDING]


@pytest.mark.parametrize("what", ["alert", "user"])
def test_inactive_skipped_without_attempt(mailoutbox, what):
    n = make_notification(active=what != "alert", user=make_user(active=what != "user"))
    report = dispatch()
    n.refresh_from_db()
    assert (report.skipped, n.status, n.attempts) == (1, S.SKIPPED, 0)
    assert not mailoutbox and n.delivery_attempts.count() == 0


def test_reactivation_does_not_send_stale(mailoutbox):
    n = make_notification(active=False)
    dispatch()
    Alert.objects.update(active=True)
    assert dispatch().sent == 0 and not mailoutbox
    n.refresh_from_db()
    assert n.status == S.SKIPPED


def test_unknown_channel_recorded_and_others_dispatched(mailoutbox):
    u = make_user()
    bad = make_notification("pager", "p-123", user=u)
    good = make_notification(user=u, event=make_event("e2"))
    report = dispatch()
    bad.refresh_from_db(), good.refresh_from_db()
    assert good.status == S.SENT and len(mailoutbox) == 1
    assert (bad.status, bad.attempts, report.retry) == (S.PENDING, 1, 1)
    att = bad.delivery_attempts.get()
    assert not att.ok and "unknown channel" in att.error


def test_error_never_contains_raw_destination(channel_registry):
    url = "https://hooks.slack.com/services/T000/B000/SECRETxyz9"

    class Leaky(SlackChannel):
        key = "leaky"

        def send(self, destination, message):
            raise DeliveryError(f"POST to {destination} failed: connection reset ({destination})")

    register_channel(Leaky())
    n = make_notification("leaky", url)
    dispatch()
    err = n.delivery_attempts.get().error
    assert err and url not in err and "SECRETxyz9" not in err and "T000/B000" not in err
    assert "hooks.slack.com/…xyz9" in err  # spec: the error "contains the masked form" (C-030), not a bare [masked]


def test_non_url_destination_also_masked_from_error(channel_registry):
    class Leaky:
        key, label = "leaky2", "Leaky"

        def send(self, destination, message):
            raise RuntimeError(f"bad token {destination}")

    register_channel(Leaky())
    n = make_notification("leaky2", "tok-SECRET-123")
    dispatch()
    assert "tok-SECRET-123" not in n.delivery_attempts.get().error


def test_three_failures_lead_to_failed(mock_webhook):
    mock_webhook.status = 500
    n = make_notification("slack", mock_webhook.url)
    seen = []
    for _ in range(3):
        dispatch()
        n.refresh_from_db()
        seen.append((n.status, n.attempts))
    assert seen == [(S.PENDING, 1), (S.PENDING, 2), (S.FAILED, 3)]
    assert dispatch().retry == 0 and len(mock_webhook.received) == 3
    assert n.delivery_attempts.filter(ok=False).count() == 3
    assert "500" in n.delivery_attempts.first().error


def test_recovery_on_later_run(mock_webhook):
    n = make_notification("slack", mock_webhook.url)
    mock_webhook.status = 503
    dispatch()
    mock_webhook.status = 200
    dispatch()
    n.refresh_from_db()
    assert (n.status, n.attempts) == (S.SENT, 2)
    assert [a.ok for a in n.delivery_attempts.order_by("attempt_no")] == [False, True]


def test_max_attempts_setting_respected(mock_webhook, settings):
    settings.WORLD_ALERT_MAX_ATTEMPTS = 1
    mock_webhook.status = 500
    n = make_notification("slack", mock_webhook.url)
    dispatch()
    n.refresh_from_db()
    assert n.status == S.FAILED


def test_redirect_is_failed_attempt_via_dispatch(make_webhook):
    hook, target = make_webhook(), make_webhook()
    hook.redirect_to = target.url
    n = make_notification("slack", hook.url)
    dispatch()
    assert target.received == []
    assert n.delivery_attempts.get().ok is False


# ---- 4.5 command
def test_ingest_command_dispatches(mailoutbox):
    u = make_user()
    for cat in ("news", "markets", "disasters"):
        Alert.objects.create(user=u, category=cat, channel="email", destination=u.email)
    out = StringIO()
    call_command("ingest", "--once", stdout=out)
    n = Notification.objects.count()
    assert n > 0 and Notification.objects.filter(status=S.SENT).count() == n
    assert len(mailoutbox) == n
    text = out.getvalue()
    assert f"notifications={n}" in text and f"delivery sent={n} failed=0 retry=0 skipped=0" in text


# ---- 4.7 dummy third channel
def test_dummy_channel_end_to_end(channel_registry):
    sent = []

    class Dummy:
        key, label = "dummy", "Dummy"

        def validate_destination(self, value):
            return value

        def mask(self, value):
            return "d***"

        def send(self, destination, message):
            sent.append((destination, message))

    register_channel(Dummy())
    u = make_user()
    Alert.objects.create(user=u, category="disasters", channel="dummy", destination="room-7")
    ingest([FixtureDisastersSource()])
    dispatch()
    assert Notification.objects.count() >= 1
    assert all(n.status == S.SENT for n in Notification.objects.all())
    assert len(sent) == Notification.objects.count() and {d for d, _ in sent} == {"room-7"}
    assert sent[0][1].subject.startswith("[World Alert]")


def test_error_masks_url_not_equal_to_destination(channel_registry):
    """A different URL in the error text (e.g. from the HTTP library) is masked too."""

    class Other:
        key, label = "other", "Other"

        def send(self, destination, message):
            raise DeliveryError("failed for https://hooks.slack.com/services/T9/B9/OTHERSECRET")  # scrub: allow

    register_channel(Other())
    n = make_notification("other", "x")
    dispatch()
    err = n.delivery_attempts.get().error
    assert "OTHERSECRET" not in err and "hooks.slack.com" in err
