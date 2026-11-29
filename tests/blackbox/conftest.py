"""Black-box acceptance test helpers for World Alert.

Written from the spec only (originalBrief, proposal, design, specs/*). Every
interface used here is named in design.md; where the design names a thing only
loosely (e.g. "get_* / all_*" registry functions), the helpers below look it up
defensively and the uncertainty is marked with `# AMBIGUITY:`.

No real network: an autouse guard refuses any socket connection that is not to
a loopback address, and records every connection attempt.
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import socket
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

SLACK_SECRET_URL = "https://hooks.slack.com/services/T000/B000/XXXXabcd"
SLACK_SECRET_PART = "T000/B000/XXXXabcd"
SLACK_MASKED = "hooks.slack.com/…abcd"  # "hooks.slack.com/…abcd"


# --------------------------------------------------------------------------
# Network guard
# --------------------------------------------------------------------------

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@pytest.fixture(autouse=True)
def network_guard(monkeypatch):
    """Record every outgoing socket connection; refuse non-loopback ones."""
    attempts: list = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def _host(address):
        if isinstance(address, tuple) and address:
            return str(address[0])
        return str(address)

    def guarded_connect(self, address):
        attempts.append(address)
        if self.family in (socket.AF_INET, socket.AF_INET6) and _host(address) not in _LOOPBACK:
            raise OSError(f"black-box tests: network access to {address!r} is blocked")
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        attempts.append(address)
        if self.family in (socket.AF_INET, socket.AF_INET6) and _host(address) not in _LOOPBACK:
            raise OSError(f"black-box tests: network access to {address!r} is blocked")
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    return attempts


# --------------------------------------------------------------------------
# Contract modules (imported lazily so a missing module fails per test)
# --------------------------------------------------------------------------

@pytest.fixture
def m():
    """alerts.models (design §4)."""
    return importlib.import_module("alerts.models")


@pytest.fixture
def pipeline():
    """alerts.pipeline (design §7): ingest, evaluate, dispatch, RELEVANCE_STAGES, IMPORTANCE."""
    return importlib.import_module("alerts.pipeline")


@pytest.fixture
def channel_registry():
    return importlib.import_module("alerts.channels.registry")


@pytest.fixture
def source_registry():
    return importlib.import_module("alerts.sources.registry")


def _module_dicts(module):
    return [v for k, v in vars(module).items() if isinstance(v, dict) and not k.startswith("__")]


@pytest.fixture(autouse=True)
def restore_registries():
    """Snapshot module-level registry dicts and restore them after each test.

    # AMBIGUITY: design §6 says the registries are "module-level dicts" with
    # register_*/get_*/all_* functions but does not name the dict or an
    # unregister function, so every module-level dict is snapshotted.
    """
    snapshots = []
    for name in ("alerts.channels.registry", "alerts.sources.registry"):
        try:
            mod = importlib.import_module(name)
        except Exception:  # pragma: no cover - reported by the tests themselves
            continue
        for d in _module_dicts(mod):
            snapshots.append((d, dict(d)))
    yield
    for d, snap in snapshots:
        d.clear()
        d.update(snap)


def _lookup(module, key, getter_name):
    # AMBIGUITY: "get_*" in design §6; assumed get_channel / get_source(key).
    getter = getattr(module, getter_name, None)
    if callable(getter):
        return getter(key)
    for d in _module_dicts(module):
        if key in d:
            return d[key]
    raise LookupError(f"{key!r} not found in {module.__name__}")


def _all(module, all_name):
    # AMBIGUITY: "all_*" in design §6; assumed all_channels / all_sources().
    fn = getattr(module, all_name, None)
    if callable(fn):
        return list(fn())
    out = []
    for d in _module_dicts(module):
        out.extend(d.values())
    return out


@pytest.fixture
def get_channel(channel_registry):
    return lambda key: _lookup(channel_registry, key, "get_channel")


@pytest.fixture
def get_source(source_registry):
    return lambda key: _lookup(source_registry, key, "get_source")


@pytest.fixture
def all_sources(source_registry):
    return lambda: _all(source_registry, "all_sources")


@pytest.fixture
def all_channels(channel_registry):
    return lambda: _all(channel_registry, "all_channels")


@pytest.fixture
def register_channel(channel_registry):
    """register_channel(obj) from design §6; cleanup by restore_registries."""
    return channel_registry.register_channel


@pytest.fixture
def register_source(source_registry):
    return source_registry.register_source


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def company_domain(settings):
    settings.WORLD_ALERT_EMAIL_DOMAIN = "example.com"
    return "example.com"


@pytest.fixture
def allow_loopback_slack(settings):
    """Add 127.0.0.1 to the Slack allowlist, as design §8 says tests do.

    # AMBIGUITY: the env var is comma-separated; the Django setting's Python
    # type (list vs str) is not stated. A list is assumed.
    """
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com", "127.0.0.1"]
    return settings


# --------------------------------------------------------------------------
# Mock HTTP server (Slack webhook / USGS live feed)
# --------------------------------------------------------------------------

class MockServer:
    def __init__(self):
        self.requests: list[dict] = []
        self.statuses: list[int] = []  # queue of statuses for POSTs; default 200
        self.default_status = 200
        self.redirect_to: str | None = None
        self.get_body: bytes = b""
        self.get_content_type = "application/json"
        self._lock = threading.Lock()
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence
                pass

            def _record(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                entry = {
                    "method": method,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
                try:
                    entry["json"] = json.loads(body.decode("utf-8")) if body else None
                except Exception:
                    entry["json"] = None
                with server._lock:
                    server.requests.append(entry)

            def do_POST(self):
                self._record("POST")
                if server.redirect_to:
                    self.send_response(302)
                    self.send_header("Location", server.redirect_to)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                with server._lock:
                    status = server.statuses.pop(0) if server.statuses else server.default_status
                body = b"ok" if 200 <= status < 300 else b"error"
                self.send_response(status)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._record("GET")
                body = server.get_body
                self.send_response(200)
                self.send_header("Content-Type", server.get_content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path="/hook", host="127.0.0.1"):
        return f"http://{host}:{self.port}{path}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def mock_server():
    servers = []

    def make():
        s = MockServer()
        servers.append(s)
        return s

    yield make
    for s in servers:
        s.close()


@pytest.fixture
def mock_slack(mock_server, allow_loopback_slack):
    return mock_server()


# --------------------------------------------------------------------------
# Data builders (only fields named in design §4)
# --------------------------------------------------------------------------

_counter = {"n": 0}


def _next():
    _counter["n"] += 1
    return _counter["n"]


@pytest.fixture
def make_user(django_user_model):
    def make(username=None, *, is_active=True, is_staff=False, is_superuser=False, password="pw-Secret-123"):  # scrub: allow
        username = username or f"user{_next()}"
        if is_superuser:
            u = django_user_model.objects.create_superuser(username=username, password=password, email="")  # scrub: allow
        else:
            u = django_user_model.objects.create_user(username=username, password=password)  # scrub: allow
        u.is_active = is_active
        u.is_staff = is_staff or is_superuser
        u.save()
        return u

    return make


@pytest.fixture
def make_alert(m):
    from django.utils import timezone

    def make(user, *, category="disasters", channel="email", destination="ana@example.com", active=True):
        return m.Alert.objects.create(
            user=user, category=category, channel=channel, destination=destination,
            active=active, created_at=timezone.now(),
        )

    return make


@pytest.fixture
def make_event(m):
    from django.utils import timezone

    def make(*, category="disasters", severity=3, source="bb_test", external_id=None, title=None):
        n = _next()
        now = timezone.now()
        return m.Event.objects.create(
            source=source,
            external_id=external_id or f"bb-{n}",
            category=category,
            title=title or f"Black-box event {n}",
            summary="summary",
            url=f"https://example.com/events/{n}",
            occurred_at=now,
            severity=severity,
            raw={},
            first_seen_at=now,
            updated_at=now,
        )

    return make


@pytest.fixture
def make_notification(m):
    from django.utils import timezone

    def make(alert, event, *, status="pending", attempts=0):
        return m.Notification.objects.create(
            alert=alert, event=event, status=status, attempts=attempts, created_at=timezone.now(),
        )

    return make


@pytest.fixture
def set_source_enabled(m):
    def set_(key, enabled):
        obj, _ = m.SourceSetting.objects.get_or_create(key=key)
        obj.enabled = enabled
        obj.save()
        return obj

    return set_


# --------------------------------------------------------------------------
# USGS payload builder and source construction
# --------------------------------------------------------------------------

def usgs_feature(fid, mag, *, title=..., time_ms=1795941497301, updated_ms=None, place="Somewhere"):
    props = {
        "mag": mag,
        "place": place,
        "time": time_ms,
        "updated": updated_ms if updated_ms is not None else time_ms + 1000,
        "url": f"https://earthquake.usgs.gov/earthquakes/eventpage/{fid}",
        "alert": None,
        "type": "earthquake",
    }
    if title is ...:
        props["title"] = f"M {mag} - {place}"
    elif title is not None:
        props["title"] = title
    # title=None -> key omitted (malformed item)
    return {
        "type": "Feature",
        "properties": props,
        "geometry": {"type": "Point", "coordinates": [150.0, -6.0, 10.0]},
        "id": fid,
    }


def write_usgs(path, features):
    payload = {
        "type": "FeatureCollection",
        "metadata": {"generated": 1795941497301, "status": 200, "title": "bb", "count": len(features)},
        "features": features,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.fixture
def usgs_from(get_source):
    """Build a USGS source reading a given file: UsgsSource(path=...) (design §11 step 6).

    # AMBIGUITY: the module path of UsgsSource is not named; its class is taken
    # from the registered `usgs` source instead.
    """
    def make(path):
        cls = type(get_source("usgs"))
        return cls(path=str(path))

    return make


@pytest.fixture
def fixture_source_from(get_source):
    """Build a fixture source reading a custom file.

    # AMBIGUITY: only UsgsSource is documented to accept `path=`. Fixture
    # sources are assumed to accept the same keyword; tests skip otherwise.
    """
    def make(key, path):
        cls = type(get_source(key))
        try:
            return cls(path=str(path))
        except TypeError as exc:
            pytest.skip(f"fixture source {key!r} does not accept path= ({exc}); not testable via contract")

    return make


@pytest.fixture
def sample_normalised(get_source):
    """A real NormalisedEvent instance, obtained from a fixture source.

    # AMBIGUITY: the module holding NormalisedEvent is not named; the class is
    # taken from an item the `fixture_disasters` source yields.
    """
    def make(**changes):
        src = get_source("fixture_disasters")
        for item in src.fetch():
            if hasattr(item, "external_id") and hasattr(item, "severity") and dataclasses.is_dataclass(item):
                return dataclasses.replace(item, **changes)
        raise LookupError("no NormalisedEvent from fixture_disasters")

    return make


def epoch_ms_to_utc(ms):
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def report_get(report, *names, default=None):
    """Read a report attribute whose exact name the design does not fix."""
    for n in names:
        if hasattr(report, n):
            return getattr(report, n)
        if isinstance(report, dict) and n in report:
            return report[n]
    return default


def contains_key(container, key):
    if container is None:
        return False
    try:
        return key in container
    except TypeError:
        return False


@pytest.fixture
def bb():
    """Module-level helpers exposed as a fixture (avoids importing conftest)."""
    import types

    return types.SimpleNamespace(
        usgs_feature=usgs_feature,
        write_usgs=write_usgs,
        epoch_ms_to_utc=epoch_ms_to_utc,
        report_get=report_get,
        contains_key=contains_key,
        SLACK_SECRET_URL=SLACK_SECRET_URL,
        SLACK_SECRET_PART=SLACK_SECRET_PART,
        SLACK_MASKED=SLACK_MASKED,
    )
