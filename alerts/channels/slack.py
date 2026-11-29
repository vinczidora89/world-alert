"""Slack incoming-webhook channel. Destination rules: design.md §8 (D-019, D-023)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError

from .base import DeliveryError, Message

LOOPBACK_HOSTS = {"127.0.0.1", "localhost"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Plain build_opener() installs the default redirect handler; returning None makes a 3xx an HTTPError (R-010)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener_for(destination: str) -> urllib.request.OpenerDirector:
    """Built at send time so the proxy env vars are read then. Loopback (local mock) never goes through an
    http(s)_proxy env var (R-017); real hosts keep proxy support."""
    if (urlsplit(destination).hostname or "").lower() in LOOPBACK_HOSTS:
        return urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(NoRedirect)


class SlackChannel:
    key = "slack"
    label = "Slack"

    def validate_destination(self, value: str) -> str:
        value = (value or "").strip()
        bad = ValidationError("Enter an allowed Slack webhook URL.")
        if not value or any(c.isspace() for c in value):
            raise bad
        try:
            parts = urlsplit(value)
            host = (parts.hostname or "").lower()
            port = parts.port  # raises ValueError for a malformed port
        except ValueError:
            raise bad from None
        if "@" in parts.netloc or not host:
            raise bad
        allowed = {h.lower() for h in settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS}
        if host not in allowed:
            raise bad
        if parts.scheme == "https":
            if host not in LOOPBACK_HOSTS and port not in (None, 443):
                raise bad  # real Slack webhooks are on 443 only; other ports are rejected (C-028 h)
            return value
        if parts.scheme == "http" and host in LOOPBACK_HOSTS:  # host is allowlisted (checked above)
            return value
        raise bad

    def mask(self, value: str) -> str:
        try:
            host = urlsplit(value).hostname or ""
        except ValueError:
            host = ""
        if not host:
            return "[url]"
        return f"{host}/…{value[-4:]}"

    def send(self, destination: str, message: Message) -> None:
        body = json.dumps({"text": f"{message.subject}\n{message.text}"}).encode()
        req = urllib.request.Request(
            destination, data=body, method="POST", headers={"Content-Type": "application/json"}
        )
        try:
            opener = _opener_for(destination)
            with opener.open(req, timeout=settings.WORLD_ALERT_HTTP_TIMEOUT) as resp:
                if not 200 <= resp.status < 300:
                    raise DeliveryError(f"slack returned HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            exc.close()
            raise DeliveryError(f"slack returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise DeliveryError(f"slack request failed: {exc}") from exc
