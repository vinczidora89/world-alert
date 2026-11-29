"""Module-level channel registry. Duplicate keys raise."""
from __future__ import annotations

from .base import Channel

_CHANNELS: dict[str, Channel] = {}


def register_channel(channel: Channel) -> Channel:
    if channel.key in _CHANNELS:
        raise ValueError(f"channel {channel.key!r} is already registered")
    _CHANNELS[channel.key] = channel
    return channel


def get_channel(key: str) -> Channel:
    try:
        return _CHANNELS[key]
    except KeyError:
        raise KeyError(f"unknown channel {key!r}") from None


def all_channels() -> list[Channel]:
    return list(_CHANNELS.values())
