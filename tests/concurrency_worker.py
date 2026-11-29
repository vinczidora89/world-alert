"""Child process for tests/test_concurrency.py (not a test module: pytest only collects test_*.py).

Usage: python tests/concurrency_worker.py setup <n>          create schema + n pending notifications
       python tests/concurrency_worker.py work <sendlog> <ready> <go>   wait for <go>, then dispatch()

The `counting` channel is registered here, in the child only, never in AlertsConfig.
"""
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "worldalert.settings")

import django  # noqa: E402

django.setup()


class CountingChannel:
    """One O_APPEND write per send: appends are atomic, so lines from different processes never interleave."""

    key = "counting"
    label = "Counting"

    def __init__(self, path):
        self.path = path

    def validate_destination(self, value):
        return value

    def mask(self, value):
        return "[dest]"

    def send(self, destination, message):
        time.sleep(0.005)  # widen the window between claim and completion, so a broken claim shows up
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, f"{destination}\n".encode())
        finally:
            os.close(fd)


def setup(n):
    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    from alerts.models import Alert, Event, Notification

    call_command("migrate", verbosity=0)
    user = get_user_model().objects.create_user("conc", "conc@example.com", None)
    event = Event.objects.create(
        source="s", external_id="e", category="disasters", title="Quake", occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
        severity=3,
    )
    for i in range(n):
        alert = Alert.objects.create(user=user, category="disasters", channel="counting", destination=f"n{i}")
        Notification.objects.create(alert=alert, event=event)


def work(sendlog, ready, go):
    from alerts.channels.registry import register_channel
    from alerts.dispatch import dispatch

    register_channel(CountingChannel(sendlog))
    Path(ready).write_text("ready")
    deadline = time.monotonic() + 60
    while not Path(go).exists():
        if time.monotonic() > deadline:
            sys.exit("timed out waiting for the start signal")
        time.sleep(0.001)
    report = dispatch()
    print(json.dumps(report.__dict__))


if __name__ == "__main__":
    if sys.argv[1] == "setup":
        setup(int(sys.argv[2]))
    else:
        work(*sys.argv[2:5])
