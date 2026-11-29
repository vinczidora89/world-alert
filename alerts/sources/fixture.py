"""Fixture sources: replay JSON files from alerts/fixtures/ (D-012, D-015)."""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from alerts.models import Category, Severity

from .base import BadItem, NormalisedEvent

log = logging.getLogger(__name__)

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _enum_severity(source: str, field: str, value, table: dict[str, Severity]) -> Severity:
    """Unknown enum values map to MINOR and are logged, so bad data never over-alerts."""
    sev = table.get(str(value).lower()) if value is not None else None
    if sev is None:
        log.warning("%s: unknown %s %r, using MINOR", source, field, value)
        return Severity.MINOR
    return sev


class _FixtureSource:
    key: str
    category: Category
    filename: str

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else FIXTURE_DIR / self.filename

    def _items(self) -> list[dict]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _normalise(self, item: dict) -> NormalisedEvent:
        raise NotImplementedError

    def fetch(self):
        for index, item in enumerate(self._items()):
            try:
                yield self._normalise(item)
            except Exception as exc:  # noqa: BLE001 - one bad item must not stop the rest (D-025)
                ref = item.get("id", index) if isinstance(item, dict) else index
                yield BadItem(ref=str(ref), error=f"{type(exc).__name__}: {exc}")


class FixtureNewsSource(_FixtureSource):
    key = "fixture_news"
    category = Category.NEWS
    filename = "news.json"
    PRIORITY = {
        "routine": Severity.MINOR,
        "notable": Severity.MODERATE,
        "major": Severity.SEVERE,
        "breaking": Severity.EXTREME,
    }

    def _normalise(self, item):
        return NormalisedEvent(
            external_id=str(item["id"]),
            category=self.category,
            title=item["title"],
            summary=item.get("summary", ""),
            url=item.get("url", ""),
            occurred_at=parse_iso(item["published_at"]),
            severity=_enum_severity(self.key, "priority", item.get("priority"), self.PRIORITY),
            raw=item,
        )


class FixtureDisastersSource(_FixtureSource):
    key = "fixture_disasters"
    category = Category.DISASTERS
    filename = "disasters.json"
    ALERT_LEVEL = {
        "green": Severity.MINOR,
        "yellow": Severity.MODERATE,
        "orange": Severity.SEVERE,
        "red": Severity.EXTREME,
    }

    def _normalise(self, item):
        return NormalisedEvent(
            external_id=str(item["id"]),
            category=self.category,
            title=item["title"],
            summary=item.get("summary", ""),
            url=item.get("url", ""),
            occurred_at=parse_iso(item["at"]),
            severity=_enum_severity(self.key, "alert_level", item.get("alert_level"), self.ALERT_LEVEL),
            raw=item,
        )


class FixtureMarketsSource(_FixtureSource):
    key = "fixture_markets"
    category = Category.MARKETS
    filename = "markets.json"

    @staticmethod
    def severity_for(change_pct) -> Severity:
        try:
            move = abs(float(change_pct))
        except (TypeError, ValueError):
            log.warning("fixture_markets: bad change_pct %r, using MINOR", change_pct)
            return Severity.MINOR
        if move >= 10:
            return Severity.EXTREME
        if move >= 5:
            return Severity.SEVERE
        if move >= 2:
            return Severity.MODERATE
        return Severity.MINOR

    def _normalise(self, item):
        return NormalisedEvent(
            external_id=str(item["id"]),
            category=self.category,
            title=item["title"],
            summary=f"{item.get('symbol', '')} {item.get('change_pct')}%".strip(),
            url=item.get("url", ""),
            occurred_at=parse_iso(item["at"]),
            severity=self.severity_for(item.get("change_pct")),
            raw=item,
        )
