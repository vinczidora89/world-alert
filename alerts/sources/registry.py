"""Module-level source registry. Duplicate keys raise."""
from __future__ import annotations

from .base import Source

_SOURCES: dict[str, Source] = {}


def register_source(source: Source) -> Source:
    if source.key in _SOURCES:
        raise ValueError(f"source {source.key!r} is already registered")
    _SOURCES[source.key] = source
    return source


def get_source(key: str) -> Source:
    try:
        return _SOURCES[key]
    except KeyError:
        raise KeyError(f"unknown source {key!r}") from None


def all_sources() -> list[Source]:
    return list(_SOURCES.values())
