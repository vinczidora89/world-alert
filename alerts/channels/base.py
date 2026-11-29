"""Channel plugin interface, message building and the delivery error type (design.md §6)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from alerts.models import Event, Severity


class DeliveryError(Exception):
    """Raised by a channel's `send` on any failed delivery."""


@dataclass(frozen=True)
class Message:
    """Design §4: Message(subject, text, url). C-030: was (subject, body), caught by the black-box tests."""

    subject: str
    text: str
    url: str = ""


class Channel(Protocol):
    key: str
    label: str

    def validate_destination(self, value: str) -> str:
        """Return the normalised destination or raise `django.core.exceptions.ValidationError`."""
        ...

    def mask(self, value: str) -> str: ...

    def send(self, destination: str, message: Message) -> None:
        """Raise `DeliveryError` on failure."""
        ...


def _one_line(text: str) -> str:
    return " ".join(text.split())


def build_message(event: Event) -> Message:
    severity = Severity(event.severity).label
    category = event.get_category_display()
    subject = _one_line(f"[World Alert] {severity} · {event.category}: {event.title}")  # design §4
    lines = [f"{severity} {category} alert", "", event.title]
    if event.summary:
        lines += ["", event.summary]
    if event.url:
        lines += ["", f"More: {event.url}"]
    lines += ["", f"Source: {event.source} · {event.occurred_at:%Y-%m-%d %H:%M} UTC"]
    return Message(subject=subject, text="\n".join(lines), url=event.url)
