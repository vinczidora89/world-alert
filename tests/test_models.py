import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from alerts.models import Alert, Event, Notification


def make_event(**kw):
    defaults = dict(
        source="fixture_news", external_id="n1", category="news", title="T",
        occurred_at=timezone.now(), severity=3,
    )
    defaults.update(kw)
    return Event.objects.create(**defaults)


@pytest.fixture
def alert(db):
    user = get_user_model().objects.create_user("u1", password="x")
    return Alert.objects.create(
        user=user, category="news", channel="slack",
        destination="https://hooks.slack.com/services/T000/B000/SECRETSECRET",
    )


def test_duplicate_event_source_external_id_rejected(db):
    make_event()
    with pytest.raises(IntegrityError), transaction.atomic():
        make_event(title="other")
    make_event(external_id="n2")  # different id is fine


def test_duplicate_notification_alert_event_rejected(alert):
    event = make_event()
    Notification.objects.create(alert=alert, event=event)
    with pytest.raises(IntegrityError), transaction.atomic():
        Notification.objects.create(alert=alert, event=event)


def test_alert_str_has_no_destination(alert):
    assert "SECRETSECRET" not in str(alert)
    assert "hooks.slack.com" not in str(alert)
    assert str(alert) == f"Alert #{alert.pk} · u1 · news · slack"


def test_notification_str_has_no_destination(alert):
    n = Notification.objects.create(alert=alert, event=make_event())
    assert "SECRETSECRET" not in str(n)


def test_delivery_chain_is_protected(alert):
    n = Notification.objects.create(alert=alert, event=make_event())
    with pytest.raises(Exception) as exc:
        alert.delete()
    assert "protected" in str(exc.value).lower()
    assert Notification.objects.filter(pk=n.pk).exists()


def test_sqlite_options_applied(db):
    opts = connection.settings_dict["OPTIONS"]
    assert opts["transaction_mode"] == "IMMEDIATE"
    assert opts["timeout"] > 0
    assert connection.transaction_mode == "IMMEDIATE"
