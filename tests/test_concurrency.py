"""Task 8.4: several OS processes dispatching at once send each notification exactly once (R-006, design.md §7).

Real SQLite file, real processes, no mocks. The children register a counting channel themselves
(tests/concurrency_worker.py), so nothing test-only lives in AlertsConfig.
"""
import json
import os
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "tests" / "concurrency_worker.py"
N = 30


def run_children(db: Path, tmp: Path, procs: int, n: int):
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "worldalert.settings", "WORLD_ALERT_DB": str(db)}
    subprocess.run([sys.executable, str(WORKER), "setup", str(n)], env=env, cwd=ROOT, check=True, timeout=120,
                   capture_output=True, text=True)
    sendlog, go = tmp / "sends.log", tmp / "go"
    children = []
    for i in range(procs):
        ready = tmp / f"ready-{i}"
        child = subprocess.Popen(
            [sys.executable, str(WORKER), "work", str(sendlog), str(ready), str(go)],
            env=env, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        children.append((child, ready))
    deadline = time.monotonic() + 60  # start barrier: release only once every child has finished importing Django
    while not all(r.exists() for _, r in children):
        assert time.monotonic() < deadline, "children never became ready"
        assert all(c.poll() is None for c, _ in children), "a child died before the barrier"
        time.sleep(0.01)
    go.touch()
    results = []
    for child, _ready in children:
        out, err = child.communicate(timeout=120)
        results.append((child.returncode, out, err))
    return sendlog, results


@pytest.mark.parametrize("procs", [2, 4])
def test_parallel_dispatch_sends_each_notification_exactly_once(tmp_path, procs):
    db = tmp_path / "conc.sqlite3"
    sendlog, results = run_children(db, tmp_path, procs, N)

    for code, _out, err in results:
        assert code == 0, f"child crashed (exit {code}):\n{err}"
        assert "database is locked" not in err and "OperationalError" not in err, err
        assert "Traceback" not in err, err

    reports = [json.loads(out.strip().splitlines()[-1]) for _, out, _ in results]
    assert sum(r["sent"] for r in reports) == N, reports
    assert sum(r["failed"] + r["retry"] + r["skipped"] for r in reports) == 0, reports

    lines = sendlog.read_text().splitlines()
    sends = Counter(lines)
    assert set(sends) == {f"n{i}" for i in range(N)}, "some notifications were never sent"
    assert {k: v for k, v in sends.items() if v != 1} == {}, "a notification was sent more than once"
    assert len(lines) == N

    con = sqlite3.connect(db)
    try:
        statuses = Counter(s for (s,) in con.execute("select status from alerts_notification"))
        attempts = con.execute("select count(*) from alerts_deliveryattempt").fetchone()[0]
        per_notification = con.execute(
            "select count(*) from (select notification_id from alerts_deliveryattempt group by notification_id "
            "having count(*) != 1)"
        ).fetchone()[0]
    finally:
        con.close()
    assert statuses == {"sent": N}
    assert attempts == N and per_notification == 0
    if procs > 1:  # the work really was shared, or the test would prove nothing about contention
        assert sum(1 for r in reports if r["sent"] > 0) > 1 or sum(r["lost_claim"] for r in reports) > 0, reports
