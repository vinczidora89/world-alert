# Design: add-world-alert-mvp

_Architecture deliverable (M1). 2026-11-29. Source: `documents/planning/03-design-outline.md` (agreed, D-021, D-022). Motivation and scope: see `proposal.md`. Behaviour contracts: see `specs/`._

## 1. Context

- Brief: alerts on "something important" (news, markets, disasters), email + Slack, "flexible enough that we can add more channels later", "an admin view". Everything else is our assumption (P2, D-009–D-022).
- Constraints: ~3h build incl. tests (D-006); offline demo and tests, no secrets (CLAUDE.md); internal tool for one organisation (D-010); small scale, SQLite (A14).
- Verified environment (C-014): Python 3.12 via `uv`, Django 6.1.3, pytest-django 4.14, Django's test runner uses the locmem mail backend (`mail.outbox`).

## 2. Goals / Non-Goals

**Goals**
- One importance definition per category, edited by admins, failing closed (D-009, R-003).
- Importance and relevance as separate stages; relevance as a stage list (D-009 addendum).
- Two plugin seams with the same shape: `Source` and `Channel`, each with a registry (A12).
- Exactly-once notification records per (alert, event); delivery state in the DB (A6, D-017).
- Safe user-entered destinations (D-019).
- Deterministic offline demo and tests.

**Non-Goals (design level)**
- No queue, worker or scheduler library (L6). No async I/O.
- No per-user filters, digests or cooldowns (L2, L5). No retraction on downgrade.
- No runtime channel/source configuration; channels and sources are code.
- No encryption at rest for webhook URLs (see Risks).

## 3. Architecture

```
             ┌──────────── one Django codebase, one SQLite DB ────────────┐
 web server  │ /accounts/login  /alerts/ (user UI)   /admin/ (staff)      │
 (runserver) │        │                                  │ "ingest now"   │
             │        ▼                                  ▼                │
 manage.py   │  ingest(sources) ──► evaluate(event) ──► Notification      │
 ingest      │   Source registry     importance →        (pending)  ◄── DB hand-off
 --once|     │   upsert Event        relevance stages        │            │
 --loop N    │                                             dispatch()     │
             │                                   Channel registry → send  │
             │                                   DeliveryAttempt rows     │
             └────────────────────────────────────────────────────────────┘
```

| Entry point | Calls | Notes |
|---|---|---|
| `manage.py ingest [--once \| --loop N]` | `ingest()` then `dispatch()` | `--loop N`: sleep N seconds between runs; Ctrl-C exits. Production: cron/systemd or `--loop` |
| Admin action "ingest now" (SourceSetting) | `ingest(selected)` then `dispatch()` | Synchronous; fine at A14 scale |
| `manage.py seed` | creates demo users and alerts | Rules and source settings come from a data migration / registry sync |
| `manage.py demo` | seed + mock Slack + ingest + dispatch + revision | §11 |
| tests | the same functions | No separate code path |

Modules (named so black-box tests can target them, C-030): `alerts/pipeline.py` has `ingest`, `evaluate`, `IMPORTANCE`, `RELEVANCE_STAGES`; `alerts/dispatch.py` has `dispatch`; channels are in `alerts/channels/` (`registry.get_channel`, `all_channels`), sources in `alerts/sources/` (`registry.get_source`, `all_sources`; `base.NormalisedEvent`, `base.BadItem`); `alerts/masking.py` has `mask_in_text`.

Why A2 (D-017): deterministic, no broker. Dispatch only reads `pending` rows, so moving it to a worker (L6) changes how it is *scheduled*, not the pipeline or the schema.

## 4. Data model

| Model | Fields | Constraints / notes |
|---|---|---|
| `User` (django.contrib.auth) | `is_staff` (admin role), `is_active` | A13 |
| `Category` | `TextChoices`: `news`, `markets`, `disasters` | Fixed in code: sources are code |
| `Severity` | `IntegerChoices`: 1 MINOR, 2 MODERATE, 3 SEVERE, 4 EXTREME | §5 |
| `SourceSetting` | `key` (unique), `enabled` (default True), `last_run_at`, `last_error` (text, blank) | Rows created for every registered key after every `migrate` (`post_migrate`, D-026) and at the start of `ingest()` (`get_or_create`) |
| `Event` | `source`, `external_id`, `category`, `title`, `summary`, `url`, `occurred_at` (aware UTC), `severity`, `raw` (JSON), `first_seen_at`, `updated_at` | `UniqueConstraint(source, external_id)`; index on `(category, severity)` |
| `ImportanceRule` | `category` (unique), `min_severity` (Severity choices), `enabled`, `updated_by` (FK User, null), `updated_at` | Seeded by data migration: 3 rows, min 3, enabled |
| `Alert` | `user` (FK, `PROTECT`), `category`, `channel` (registry key, `CharField`), `destination`, `active` (default True), `created_at` | One destination per alert (D-019). Alerts are **never deleted**: users and admins switch `active` off, so delivery history is always kept (R-013, simplified by S1, C-017). `__str__` = `Alert #<id> · <username> · <category> · <channel>`, **never the destination** (R-009). `channel` choices are set on the *form* from the registry, not on the model field, so registering a channel needs no migration |
| `Notification` | `alert` (FK, `PROTECT`), `event` (FK, `PROTECT`), `status` (`pending`/`sending`/`sent`/`failed`/`skipped`), `attempts` (int, 0), `created_at`, `sent_at` | `UniqueConstraint(alert, event)`; index on `status`. `sending` = claimed by a dispatch run (R-006). `__str__` without the destination |
| `DeliveryAttempt` | `notification` (FK, `PROTECT`), `attempt_no`, `at`, `ok`, `error` (masked text) | Append-only log, admin read-only. `PROTECT` everywhere on the delivery chain: history is never cascaded away (R-013) |

Message (not a model): `Message(subject, text, url)` built from an event: subject `"[World Alert] SEVERE · disasters: <title>"`, text = title, severity label, category, occurred time (UTC), summary, URL (A10).

## 5. Severity scale and mappings (D-021)

One 4-level scale for all categories; names follow CAP severity (inspiration only, nothing depends on it). Mapping lives in each adapter.

| Source key | Category | Native signal | 1 minor | 2 moderate | 3 severe | 4 extreme |
|---|---|---|---|---|---|---|
| `usgs` | disasters | `properties.mag` | < 5.0 or null | 5.0–5.9 | 6.0–6.9 | ≥ 7.0 |
| `fixture_disasters` | disasters | `alert_level` | green | yellow | orange | red |
| `fixture_markets` | markets | `abs(change_pct)` | < 2 | 2–4.9 | 5–9.9 | ≥ 10 |
| `fixture_news` | news | `priority` | routine | notable | major | breaking |

Boundaries are half-open (`5.0 ≤ mag < 6.0` → 2). Unknown enum values in fixtures map to 1 (minor) and are logged, so bad data never over-alerts.

USGS field mapping (verified against the recorded payload, C-011): `id` → `external_id`; `properties.title` → `title`; `properties.place` → `summary`; `properties.url` → `url`; `properties.time` (epoch ms) → `occurred_at`; whole feature → `raw`. USGS also has `properties.alert` (PAGER colour), but it is null or green for most events in the sample, so magnitude is the signal; PAGER could be a later refinement.

Fixture formats (JSON list per file, `alerts/fixtures/`):

| File | Item fields |
|---|---|
| `news.json` | `id`, `title`, `summary`, `url`, `published_at` (ISO 8601), `priority` |
| `markets.json` | `id`, `symbol`, `title`, `change_pct`, `url`, `at` |
| `disasters.json` | `id`, `kind` (flood/storm/wildfire), `title`, `summary`, `url`, `at`, `alert_level` |
| `usgs-4.5_day.geojson` | copy of `documents/planning/evidence/usgs-4.5_day-2026-11-29.geojson` |
| `usgs-revised.geojson` | one feature: `us6000ue4w` (M5.5, severity 2) revised to M6.1 with a later `updated` |

Each fixture file contains at least one item per severity level, so the demo shows both alerting and non-alerting events. Seeded rules (min 3) make the recorded M6.7 Yelizovo quake the only USGS event that alerts.

## 6. Plugin interfaces and registries

```python
@dataclass(frozen=True)
class NormalisedEvent:
    external_id: str; category: Category; title: str; summary: str
    url: str; occurred_at: datetime; severity: Severity; raw: dict

class Source(Protocol):
    key: str
    category: Category
    def fetch(self) -> Iterable[NormalisedEvent]: ...      # maps severity (§5)

class Channel(Protocol):
    key: str
    label: str
    def validate_destination(self, value: str) -> str: ...  # normalised value or ValidationError
    def mask(self, value: str) -> str: ...
    def send(self, destination: str, message: Message) -> None: ...  # raises DeliveryError
```

- `alerts/sources/registry.py` and `alerts/channels/registry.py`: module-level dicts with `register_source(obj)` / `register_channel(obj)` / `get_*` / `all_*`; duplicate keys raise. Built-ins registered in `AlertsConfig.ready()`.
- Tests register/unregister via a fixture that restores the registry afterwards.

| Channel | `validate_destination` | `mask` | `send` |
|---|---|---|---|
| `email` | Django `validate_email`, then domain (lower-cased part after the last `@`) `== WORLD_ALERT_EMAIL_DOMAIN`; subdomains rejected | `a***@example.com` | `django.core.mail.send_mail` (console in dev, locmem in tests, SMTP via env) |
| `slack` | §8 | `host + "/…" + last 4 chars` | `urllib.request` POST `{"text": ...}`, `Content-Type: application/json`, timeout `WORLD_ALERT_HTTP_TIMEOUT` (5 s), opener without redirect handling; non-2xx → `DeliveryError` |

### How to add a channel (e.g. Microsoft Teams, L3)

1. Create `alerts/channels/teams.py` with a class that has `key = "teams"`, `label`, `validate_destination`, `mask`, `send` (raise `DeliveryError` on failure).
2. Register it in `AlertsConfig.ready()` with `register_channel(TeamsChannel())`.
3. Add any settings it needs (e.g. an allowed-host list) to `worldalert/settings.py`, read from env.
4. Add tests: validation accept/reject cases, masking, a send test against a local mock.
5. Nothing else changes: the user form's channel choices, dispatch and the admin read the registry. No migration (the `channel` field has no DB-level choices).

The `dummy` channel test (spec: notification-delivery) proves step 5.

## 7. Pipeline

```
ingest(sources=None) -> IngestReport
  sync SourceSetting rows for registered keys
  for source in (sources or all registered sources):
      if not setting(source).enabled: report.skipped += source.key; continue   # also for an explicit list, e.g. "ingest now" (R-007)
      try:
          for item in source.fetch():          # the try covers fetch() AND iteration: generator sources raise here (R-007)
              if item is a BadItem: report.bad_items[source.key] += 1; continue  # adapter could not normalise it (D-025)
              try: event, created = upsert on (source.key, item.external_id)   # atomic per event
              except DatabaseError: report.bad_items[source.key] += 1; continue # one bad item never stops the source (D-025)
              if created or severity changed: report.notifications += evaluate(event)
              (otherwise: update stored fields, no evaluation)
          setting.last_error = ""
      except Exception as e:
          setting.last_error = masked str(e); report.errors[source.key] = ...  # events already stored stay stored
      finally:
          setting.last_run_at = now; save                                       # always updated (spec "One source raises")
evaluate(event) -> int
  if not IMPORTANCE(event): return 0                          # IMPORTANCE = rule_based_importance (swappable, L7; R-014)
  alerts = Alert.objects.all()                                # no filtering outside the stages (R-014, D-009 addendum)
  for stage in RELEVANCE_STAGES: alerts = stage(event, alerts)
      # MVP: [same_category, active_alerts_of_active_users]
  for alert in alerts: Notification.get_or_create(alert, event, defaults=pending)
  return number created
rule_based_importance(event) -> bool
  rule = ImportanceRule.get(category=event.category)          # missing → False (fail closed)
  return rule.enabled and event.severity >= rule.min_severity
dispatch(max_attempts=settings.WORLD_ALERT_MAX_ATTEMPTS) -> DispatchReport
  for n in pending notifications, oldest first:
      claimed = Notification.filter(pk=n.pk, status=pending).update(status=sending)   # R-006
      if claimed == 0: continue                                  # another run took it
      if alert or user inactive: n.status = skipped; continue   # terminal, no attempt
      channel = registry.get(n.alert.channel)            # unknown → failed attempt "unknown channel"
      try: channel.send(n.alert.destination, build_message(n.event)); ok
      except Exception as e: error = mask_in_text(str(e), destination)
      DeliveryAttempt(n, attempt_no=n.attempts+1, ok, error)
      n.attempts += 1
      ok → sent, sent_at=now ; fail and attempts >= max → failed ; else back to pending
```

- **Per-item isolation** (D-025): adapters normalise each item inside their own `try` and yield `BadItem(ref, error)` instead of raising, because a generator that raises can't be resumed. The pipeline also wraps each item's storage. `last_error` = `"<n> bad item(s) skipped; first: <masked error>"`, or the source exception. A source that raises is still isolated per source.
- **Stages** are plain functions `(event, queryset) -> queryset` in `RELEVANCE_STAGES`, starting from all alerts; even the category filter is a stage (R-014). L2 filters append stages; L7 replaces `IMPORTANCE`. Neither touches the other.
- **Revisions** (D-019): evaluation runs on create and on severity change only. Upgrade past the threshold → one notification; repeat upgrade → `get_or_create` finds the existing row; downgrade → importance fails, nothing sent, nothing retracted.
- **No backfill**: a new alert gets only events evaluated after it exists; unchanged events are never re-evaluated.
- **Retry semantics** (D-022): retries happen across runs (every poll). No sleeps. With `--loop 60` a transient failure is retried after ~60 s, up to 3 attempts in total.
- **Transactions and concurrency** (R-006): each event's upsert + evaluate runs in `transaction.atomic()`. Dispatch claims each row with a conditional `UPDATE … WHERE status='pending'` before sending, so two concurrent dispatch runs (`ingest --loop` + admin "ingest now") can't both send it. SQLite has no `SELECT … FOR UPDATE` (`has_select_for_update = False` in Django 6.1.3, C-016), so the claim relies on a single-statement update. `DATABASES['default']['OPTIONS'] = {'transaction_mode': 'IMMEDIATE', 'timeout': 20}` avoids lock-upgrade errors between processes (verified in the Django 6.1.3 source, C-016). The send result is saved right after the send. If the process crashes mid-send, the row stays `sending` and is **not** retried automatically (at-most-once); it shows in the admin's status filter. Reclaiming stale `sending` rows is a level-up (L6).
- **Inactive at dispatch time**: notifications of inactive alerts/users become `skipped` (terminal, no attempt), so reactivating an alert never sends stale notifications. (Changed by the main session from "stay pending", C-015.)

## 8. Destination security (D-019)

| Check | Rule | Test case (rejected unless noted) |
|---|---|---|
| Slack scheme | `https` only; `http` only if the host is `127.0.0.1`/`localhost` **and that host is in the allowlist**. The default allowlist has no loopback host; the demo and tests add `127.0.0.1` (C-015; the separate local-insecure flag was redundant and was dropped, S2, C-017) | `http://hooks.slack.com/...`; with default settings `http://127.0.0.1:8000/admin/`, `http://localhost:6379/` |
| Slack host | `urlparse(url).hostname` (lower-cased) must be in `WORLD_ALERT_SLACK_ALLOWED_HOSTS` (default `hooks.slack.com`), exact match | `https://evil.example/`, `https://hooks.slack.com.evil.example/x` |
| Userinfo trick | `hostname` parsing ignores userinfo; also reject any URL with `@` in netloc | `https://hooks.slack.com@evil.example/x` |
| SSRF metadata/IP | not in allowlist, so rejected | `http://169.254.169.254/latest/meta-data/` |
| Redirects | `build_opener(NoRedirect)`, where `class NoRedirect(urllib.request.HTTPRedirectHandler)` returns `None` from `redirect_request`. Plain `build_opener()` **does** install the default redirect handler (R-010, verified C-016); 3xx → `HTTPError` → failed attempt | mock answering 302 |
| Email domain | exact domain match, case-insensitive | `ana@other.example`, `ana@example.com.evil.example`, `ana@sub.example.com` |
| Masking | admin columns/details, user list, `DeliveryAttempt.error`, `SourceSetting.last_error`, logs; and **`__str__` of `Alert`/`Notification` never contains the destination**, because the admin shows related objects (FK displays, delete confirmations, `LogEntry`) by `str()` (R-009) | full URL never in stored error or any admin page |

Validation runs in the user form (`clean()` calls the chosen channel). Admins cannot edit destinations. Re-validating before every send was dropped as unnecessary for the MVP (S5, C-017): it only matters if an operator narrows the allowlist after alerts exist, which is a level-up concern. Allowed hosts are checked by name, not by resolved IP: a DNS-rebinding attack would need control of an allowlisted name, which `hooks.slack.com` does not give.

## 9. Admin design (D-011)

| Model | Shown | Editable | Filters / actions |
|---|---|---|---|
| `Event` | source, category, severity, title, occurred, first seen | none (no add/change/delete) | category, source, severity; search title |
| `Notification` | event, alert owner, channel, masked destination, status, attempts, sent | none | status, channel |
| `DeliveryAttempt` | notification, attempt no, at, ok, masked error | none | ok |
| `Alert` | user, category, channel, masked destination, active | `active` via `list_editable`; destination never shown raw | filters: category, channel, active; no add/delete permission (history, R-013) |
| `User` (built-in admin) | as Django default | Django default (incl. `is_active` on the form) | none added (S3, C-017) |
| `SourceSetting` | key, enabled, last run, last error | `enabled` via `list_editable` | one custom action: **ingest now** (shows report via `messages`; disabled sources are skipped and reported, R-007) |
| `ImportanceRule` | category, min severity, enabled, updated by/at | `min_severity` (1–4 choices), `enabled`; `updated_by` set in `save_model`; **no add/delete** (exactly 3 seeded rows, S7, C-017) | changelist warning (`messages.warning`) listing categories with no enabled rule |

Access: Django admin requires `is_staff` and `is_active`; non-staff are redirected to the admin login. **The admin role is a superuser** (`is_staff` + `is_superuser`): a staff-only user without model permissions gets 403 on every list (R-008, verified C-016). Covered by tests (spec: admin-console).

## 10. User UI

| URL | View | Behaviour |
|---|---|---|
| `/accounts/login/`, `/accounts/logout/` (POST) | Django `LoginView` / `LogoutView` | `LOGIN_REDIRECT_URL = /alerts/` |
| `/alerts/` | list + create form (`login_required`) | own alerts only; destination masked; form fields: category, channel (registry choices), destination; owner set from `request.user` |
| `/alerts/<id>/toggle/` | POST only (`require_POST`) | `get_object_or_404(Alert, id=id, user=request.user)` → 404 for others' alerts; flips `active`. No delete in the user UI (S1, C-017) |

Server-rendered templates, a base template with minimal CSS, CSRF on by default.

## 11. Settings, demo, tests

| Setting (env var) | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev-only insecure value | Required to be set outside dev (`DEBUG=False` refuses the default) |
| `DJANGO_DEBUG` | `True` | |
| `WORLD_ALERT_DB` | `db.sqlite3` | DB file path |
| `WORLD_ALERT_EMAIL_DOMAIN` | `example.com` | Company domain (D-010) |
| `EMAIL_BACKEND` / `EMAIL_HOST`... | console backend | SMTP only when set |
| `WORLD_ALERT_SLACK_ALLOWED_HOSTS` | `hooks.slack.com` | Comma-separated |
| `WORLD_ALERT_USGS_LIVE` | `False` | Live feed (cut-order 1) |
| `WORLD_ALERT_USGS_URL` | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson` | Verified C-011 |
| `WORLD_ALERT_MAX_ATTEMPTS` | `3` | D-022 |
| `WORLD_ALERT_HTTP_TIMEOUT` | `5` | seconds |

Secrets: SMTP credentials and the secret key only via env. Webhook URLs are secrets stored in plaintext in the DB, masked everywhere they are displayed.

Observability: ingest/dispatch reports printed by the command and shown in the admin; `SourceSetting.last_error`; `DeliveryAttempt` log; Python `logging` at INFO for each run.

**Demo**: the logic lives in `alerts/demo.py: run_demo(stdout)`, which assumes a freshly migrated DB. `manage.py demo` wraps it and **refuses a DB that already has users or events**; it never flushes (S4, C-017). `scripts/demo.sh` is the documented entry point: it creates a throwaway temp DB file via `WORLD_ALERT_DB`, migrates (which seeds the rules), and runs `demo`. **`run_demo()` itself** adds `127.0.0.1` to the Slack allowlist with `override_settings` for its own duration, so the E2E test that calls `run_demo()` directly gets the same behaviour as the command (R-011; C-015). Steps of `run_demo`:
1. (`scripts/demo.sh` creates and migrates the throwaway DB; nothing ever flushes)
2. start a mock Slack webhook (`http.server` on `127.0.0.1`, port 0, in a thread) recording received JSON
3. seed: `admin` (superuser, R-008), `ana` (user, `ana@example.com`), one email and one Slack alert (pointing at the mock) per category
4. `ingest()` + `dispatch()` on fixtures; print important events, emails (console backend) and Slack payloads received
5. `ingest()` again → prints 0 new events, 0 new notifications (idempotency)
6. `ingest([UsgsSource(path=usgs-revised.geojson)])` + dispatch → 2 new notifications (email + Slack) for `us6000ue4w` (upgrade)

**Tests** (pytest + pytest-django, `tests/`), written per task group:

| Area | Tests |
|---|---|
| Sources | mapping table per source incl. boundaries and null/unknown; recorded USGS payload; live flag with stubbed `urlopen` |
| Ingest | idempotency; revision update with/without severity change; disabled source; failing source isolated |
| Matching | threshold, disabled rule, missing rule; inactive user/alert; other category; extra stage; unique (alert, event); upgrade/downgrade; no backfill |
| Channels | email domain cases; Slack allowlist, SSRF, userinfo, redirect; masking; error masking; dummy third channel e2e |
| Dispatch | ok (outbox / mock), claim, fail → pending → failed after 3, recovery, inactive skip, unknown channel |
| UI | login redirect, list own only, create valid/invalid, owner forgery, toggle own/other/GET |
| Admin | staff vs non-staff; read-only events; masked destinations; actions; rule edit + validation; warning; ingest now |
| Fixtures | `seed_default_rules(ImportanceRule)` takes the model class, so the data migration passes the **historical** model (`apps.get_model`) (R-011). A `default_rules` pytest fixture re-seeds the rules, for tests using `transactional_db` (which flushes the migration-seeded rows) (R-011). The recorded USGS payload has no severity-4 event (max M6.7), so the M ≥ 7.0 boundary is covered by a synthetic feature in a unit test (R-011) |
| E2E | `run_demo()` against the (migrated, rule-seeded) test DB, asserting outbox count, mock-received payloads and step 5/6 counts; plus a test that `manage.py demo` refuses a non-empty DB. No `flush` anywhere (C-015, S4) |

Mock Slack server is a pytest fixture (thread, port 0) reused by the demo test.

## 12. Risks / Trade-offs

| Risk | Mitigation |
|---|---|
| News "importance" is just a fixture field | Accepted (D-021); real scoring is L4/L7 |
| Admins pick a level, not a raw threshold | Mapping tables documented here; revisit per D-021 |
| Synchronous dispatch delays polling if a channel is slow | 5 s timeout; L6 trigger in D-017 |
| Crash between send and save resends one notification | Save immediately after each send; accepted at-least-once for in-flight row |
| Webhook URLs plaintext in DB | Internal tool (D-010); masked in UI/logs; encryption at rest is a level-up |
| A notification for an alert deactivated between evaluate and dispatch is never sent, even if the alert is reactivated | Intended: `skipped` is terminal, stale alerts are worse than missed ones (C-015) |
| Demo run against a real DB | The command refuses a non-empty DB and never flushes; `scripts/demo.sh` uses a throwaway DB file (C-015, S4) |
| Rule edits not retroactive | Accepted in D-009 addendum |
| Registry mutated by tests leaks between tests | Fixture restores the registry |

## 13. Cut order (D-019), if the build runs over

| # | Cut | Tasks affected | Fallback |
|---|---|---|---|
| 1 | Live USGS fetch flag | 2.4 | recorded fixture only |
| 2 | Retry | 4.6 | single attempt, attempt log kept |
| 3 | Admin "ingest now" | 6.5 | CLI |
| 4 | User-UI on/off toggle | 5.3 | toggle via the admin's `active` field |
| 5 | Admin rule editing | 6.4 | read-only seeded rules (D-011) |
| 6 | Revision re-evaluation | 3.4 | level-up |
| 7 | USGS adapter | 2.3, 2.4 | fixtures only (D-012) |

Dependencies (R-012): cut 6 also changes demo step 6 and the 7.2 E2E assertions (no upgrade notification). Cut 7 also removes demo step 6, changes 6.5's "Ingest now" scenario to a fixture source, and drops 3.4's revision tests. Cut 3 removes the R-006 concurrency scenario's second entry point, but the claim stays (cheap, and `--loop` can still overlap a manual `ingest`).

Each applied cut is logged as a C-entry and its spec scenarios are marked as deferred.

## 14. Decision cross-reference

| Topic | D-### |
|---|---|
| Importance = admin global rules; importance/relevance separation | D-009 (+ addendum) |
| Internal tool, one org | D-010 |
| Admin scope incl. rule editing | D-011 |
| Baseline assumptions A5–A14 | D-013 (A9 amended by D-019) |
| Sources: fixtures + recorded USGS, live flag | D-015 (supersedes D-012) |
| Django, SQLite, pytest | D-016 |
| A2 + DB hand-off | D-017 |
| Tier 0 scope | D-018, D-019 |
| One destination, destination safety, revisions, cut order | D-019 |
| OpenSpec without tools, telemetry off | D-020 |
| 4-level severity | D-021 |
| Retries across runs | D-022 |
