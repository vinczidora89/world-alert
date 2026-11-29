"""Source plugin interface (design.md §6)."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from alerts.models import Category, Severity


@dataclass(frozen=True)
class NormalisedEvent:
    external_id: str
    category: Category
    title: str
    summary: str
    url: str
    occurred_at: datetime
    severity: Severity
    raw: dict


@dataclass(frozen=True)
class BadItem:
    """Yielded by an adapter for one item it could not normalise (D-025). `ref` is the item id, else its index."""

    ref: str
    error: str


class Source(Protocol):
    key: str
    category: Category

    def fetch(self) -> Iterable[NormalisedEvent | BadItem]:
        """Return normalised events (or `BadItem` markers for items that fail); maps the native signal to severity (design.md §5)."""
        ...
