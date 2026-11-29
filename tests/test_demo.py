import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError

from alerts.demo import REVISED_EVENT_ID, run_demo
from alerts.models import Event, ImportanceRule, Notification
from alerts.sources.registry import all_sources


def _expected_important():
    """Important fixture events per the seeded rules, derived from the sources (not hard-coded)."""
    mins = {r.category: r.min_severity for r in ImportanceRule.objects.filter(enabled=True)}
    return [
        item
        for source in all_sources()
        for item in source.fetch()
        if item.category in mins and int(item.severity) >= mins[item.category]
    ]


@pytest.mark.django_db
def test_run_demo_end_to_end(capsys, dev_mode):
    expected = _expected_important()
    assert expected, "fixtures must contain important events"
    result = run_demo()
    # Step 4: one email and one Slack message per important event (one alert of each kind per category).
    # (mail.outbox and the mock payloads are cumulative: the step-6 upgrade adds one more of each, checked below.)
    step4_emails = [m for m in mail.outbox if REVISED_EVENT_ID not in m.subject + m.body]
    step4_slack = [p for p in result.slack_payloads if REVISED_EVENT_ID not in str(p)]
    assert len(step4_emails) == len(expected)
    assert len(step4_slack) == len(expected)
    assert result.step4_ingest.notifications == 2 * len(expected)
    assert result.step4_dispatch.sent == 2 * len(expected) and result.step4_dispatch.failed == 0
    # Step 5: idempotent re-ingest.
    assert result.step5_ingest.created == 0 and result.step5_ingest.notifications == 0
    assert result.step5_dispatch.sent == 0
    # Step 6: revised USGS event crosses the threshold: email + Slack.
    assert result.step6_ingest.notifications == 2
    assert result.step6_dispatch.sent == 2
    event = Event.objects.get(external_id=REVISED_EVENT_ID)
    assert sorted(Notification.objects.filter(event=event).values_list("alert__channel", flat=True)) == [
        "email",
        "slack",
    ]
    assert len(mail.outbox) == len(expected) + 1
    assert len(result.slack_payloads) == len(expected) + 1


@pytest.mark.django_db
def test_run_demo_does_not_leak_loopback_allowlist(settings, dev_mode):
    run_demo()
    assert "127.0.0.1" not in settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS


@pytest.mark.django_db
def test_demo_command_refuses_non_empty_db():
    get_user_model().objects.create_user("someone")
    with pytest.raises(CommandError, match="never flushes"):
        call_command("demo")
    assert get_user_model().objects.count() == 1  # nothing was flushed or added


@pytest.mark.django_db
def test_demo_command_refuses_db_with_events_only():
    from django.utils import timezone

    Event.objects.create(
        source="x", external_id="1", category="news", title="t", occurred_at=timezone.now(), severity=1
    )
    with pytest.raises(CommandError):
        call_command("demo")
