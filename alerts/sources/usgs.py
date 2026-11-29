"""USGS earthquake source: GeoJSON summary feed, recorded file by default, live opt-in (D-015)."""
from __future__ import annotations

import json
import logging
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings

from alerts.models import Category, Severity

from .base import BadItem, NormalisedEvent
from .fixture import FIXTURE_DIR

log = logging.getLogger(__name__)

DEFAULT_PATH = FIXTURE_DIR / "usgs-4.5_day.geojson"


def severity_for_magnitude(mag) -> Severity:
    """Half-open bands: < 5.0 or null -> 1, [5,6) -> 2, [6,7) -> 3, >= 7 -> 4."""
    if mag is None:
        return Severity.MINOR
    if mag >= 7.0:
        return Severity.EXTREME
    if mag >= 6.0:
        return Severity.SEVERE
    if mag >= 5.0:
        return Severity.MODERATE
    return Severity.MINOR


class UsgsSource:
    key = "usgs"
    category = Category.DISASTERS

    def __init__(self, path: str | Path | None = None):
        """An explicit `path` always reads that file; otherwise the live flag decides."""
        self.path = Path(path) if path else None

    def _load(self) -> dict:
        if self.path is None and settings.WORLD_ALERT_USGS_LIVE:
            url = settings.WORLD_ALERT_USGS_URL
            # https only, or http to loopback (a local test feed), like the Slack rule (D-023 S2). Never file:// etc.
            # (bandit B310, C-029; loopback exception after the black-box run, C-030)
            parts = urlsplit(url)
            loopback = parts.scheme == "http" and (parts.hostname or "") in {"127.0.0.1", "localhost"}
            if parts.scheme != "https" and not loopback:
                raise ValueError("WORLD_ALERT_USGS_URL must be an https URL (http only for loopback)")
            with urllib.request.urlopen(url, timeout=settings.WORLD_ALERT_HTTP_TIMEOUT) as resp:  # nosec B310
                return json.loads(resp.read().decode("utf-8"))
        return json.loads((self.path or DEFAULT_PATH).read_text(encoding="utf-8"))

    @staticmethod
    def _normalise(feature: dict) -> NormalisedEvent:
        props = feature["properties"]
        return NormalisedEvent(
            external_id=feature["id"],
            category=Category.DISASTERS,
            title=props["title"],
            summary=props.get("place") or "",
            url=props.get("url") or "",
            occurred_at=datetime.fromtimestamp(props["time"] / 1000, tz=UTC),
            severity=severity_for_magnitude(props.get("mag")),
            raw=feature,
        )

    def fetch(self):
        for index, feature in enumerate(self._load()["features"]):
            try:
                yield self._normalise(feature)
            except Exception as exc:  # noqa: BLE001 - one bad feature must not stop the rest (D-025)
                ref = feature.get("id", index) if isinstance(feature, dict) else index
                yield BadItem(ref=str(ref), error=f"{type(exc).__name__}: {exc}")
