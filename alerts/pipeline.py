"""Ingest and matching pipeline (design.md §7). `ingest` never sends; dispatch is wired in 4.5."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from django.db import DatabaseError, transaction
from django.utils import timezone

from .masking import mask_urls
from .models import Alert, Event, ImportanceRule, Notification, SourceSetting
from .sources.base import BadItem
from .sources.registry import all_sources

log = logging.getLogger(__name__)


@dataclass
class IngestReport:
    created: int = 0
    updated: int = 0
    notifications: int = 0
    skipped: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    bad_items: dict[str, int] = field(default_factory=dict)  # source key -> items skipped (D-025)


# ---- importance (replaceable, L7 / R-014)
def rule_based_importance(event: Event) -> bool:
    """Missing or disabled rule fails closed (R-003)."""
    rule = ImportanceRule.objects.filter(category=event.category).first()
    return bool(rule and rule.enabled and event.severity >= rule.min_severity)


IMPORTANCE = rule_based_importance


# ---- relevance stages: (event, queryset) -> queryset, starting from all alerts (R-014)
def same_category(event, alerts):
    return alerts.filter(category=event.category)


def active_alerts_of_active_users(event, alerts):
    return alerts.filter(active=True, user__is_active=True)


RELEVANCE_STAGES = [same_category, active_alerts_of_active_users]


def evaluate(event: Event) -> int:
    """Create pending notifications for relevant alerts; return how many were newly created."""
    if not IMPORTANCE(event):
        return 0
    alerts = Alert.objects.all()
    for stage in RELEVANCE_STAGES:
        alerts = stage(event, alerts)
    created = 0
    for alert in alerts:
        _, was_created = Notification.objects.get_or_create(
            alert=alert, event=event, defaults={"status": Notification.Status.PENDING}
        )
        created += was_created
    return created


# ---- ingest
_FIELDS = ("category", "title", "summary", "url", "occurred_at", "raw")


def _upsert(source, item, report: IngestReport) -> None:
    with transaction.atomic():
        event = Event.objects.filter(source=source.key, external_id=item.external_id).first()
        if event is None:
            event = Event.objects.create(
                source=source.key,
                external_id=item.external_id,
                category=item.category,
                title=item.title,
                summary=item.summary,
                url=item.url,
                occurred_at=item.occurred_at,
                severity=int(item.severity),
                raw=item.raw,
            )
            report.created += 1
            report.notifications += evaluate(event)
            return
        severity_changed = event.severity != int(item.severity)
        changed = severity_changed
        for name in _FIELDS:
            new = getattr(item, name)
            if getattr(event, name) != new:
                setattr(event, name, new)
                changed = True
        if not changed:
            return
        event.severity = int(item.severity)
        event.save()
        report.updated += 1
        if severity_changed:  # revisions re-evaluate on severity change only (D-019)
            report.notifications += evaluate(event)


def sync_source_settings(using="default") -> None:
    """Ensure a SourceSetting row exists for every registered source key (design §4). Idempotent.

    Called after every `migrate` (post_migrate, D-026) so the admin lists sources on a fresh install,
    and at the start of `ingest()` for sources registered since.
    """
    for registered in all_sources():
        SourceSetting.objects.using(using).get_or_create(key=registered.key)


def ingest(sources=None) -> IngestReport:
    report = IngestReport()
    # Sync a SourceSetting row for every registered key, even when an explicit list is given (design §4/§7).
    sync_source_settings()
    sources = list(all_sources() if sources is None else sources)
    for source in sources:
        setting, _ = SourceSetting.objects.get_or_create(key=source.key)
        if not setting.enabled:
            report.skipped.append(source.key)
            continue
        bad: list[str] = []  # error texts of skipped items; the first one goes into last_error
        try:
            for item in source.fetch():  # try covers fetch() and iteration (R-007)
                if isinstance(item, BadItem):
                    bad.append(f"{item.ref}: {item.error}")
                    continue
                try:
                    _upsert(source, item, report)
                except DatabaseError as exc:  # atomic() in _upsert keeps the DB consistent (D-025)
                    bad.append(f"{item.external_id}: {type(exc).__name__}: {exc}")
            if bad:
                report.bad_items[source.key] = len(bad)
                setting.last_error = f"{len(bad)} bad item(s) skipped; first: {mask_urls(bad[0])}"
            else:
                setting.last_error = ""
        except Exception as exc:  # noqa: BLE001 - isolate any source failure
            setting.last_error = mask_urls(str(exc)) or type(exc).__name__
            report.errors[source.key] = setting.last_error
            if bad:
                report.bad_items[source.key] = len(bad)
            log.warning("source %s failed: %s", source.key, setting.last_error)
        finally:
            setting.last_run_at = timezone.now()
            setting.save()
    log.info("ingest: %s", report)
    return report
