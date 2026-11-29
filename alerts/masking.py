"""Masking helpers so secret destinations (webhook URLs) never reach stored errors or logs (D-019, R-009).

Added in group 3 because ingest's `SourceSetting.last_error` needs it; group 4's channels reuse
`mask_in_text` for `DeliveryAttempt.error`.
"""
from __future__ import annotations

import re
from urllib.parse import quote, quote_plus, urlsplit

_URL_RE = re.compile(r"https?://[^\s'\"<>)\]]+")


def mask_url(url: str) -> str:
    """`https://host/secret/path?x` -> `https://host/…` (userinfo, path and query dropped)."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return "[url]"
    scheme = url.split("://", 1)[0]
    return f"{scheme}://{host}/…" if host else "[url]"


def mask_urls(text: str) -> str:
    """Replace every URL's path/query/userinfo in free text."""
    return _URL_RE.sub(lambda m: mask_url(m.group(0)), text)


def _variants(secret: str) -> list[str]:
    """The secret as it may be echoed back: as is, URL-encoded, and (for an address) its local part."""
    forms = {secret, quote(secret, safe=""), quote_plus(secret)}
    local, sep, _domain = secret.partition("@")
    if sep and len(local) >= 3:  # shorter local parts would mangle ordinary words
        forms |= {local, quote(local, safe=""), quote_plus(local)}
    return sorted(forms, key=len, reverse=True)  # longest first, so the whole address goes before its parts


def _pattern(form: str, secret: str) -> str:
    """Whole secrets match anywhere; a bare local part only as a whole word, so `ana` never eats `banana`."""
    if "@" in secret and "@" not in form and form not in (secret, quote(secret, safe=""), quote_plus(secret)):
        return rf"(?<![\w.+-]){re.escape(form)}(?![\w-])"
    return re.escape(form)


def mask_in_text(text: str, *secrets: str, replacement: str = "[masked]") -> str:
    """Remove the exact secrets (case-insensitive, also URL-encoded) from `text`, then mask any remaining URLs."""
    for secret in secrets:
        for form in _variants(secret) if secret and secret.strip() else ():
            whole = form in (secret, quote(secret, safe=""), quote_plus(secret))
            # The whole secret becomes the caller's masked form (spec: the error "contains the masked form", C-030);
            # a bare fragment (an address's local part) becomes "[masked]". A function replacement avoids
            # re's backslash-escape handling in the masked text.
            token = replacement if whole else "[masked]"
            text = re.sub(_pattern(form, secret), lambda _m, t=token: t, text, flags=re.IGNORECASE)
    return mask_urls(text)
