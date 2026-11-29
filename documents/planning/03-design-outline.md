# 03 · Design outline (input for the OpenSpec change)

_Phase 3 · 2026-11-29 · Status: **AGREED** with the user (§2 → D-021, §6 → D-022). Once agreed, the `planner` turns this into `openspec/changes/<mvp>/` (proposal, design, spec deltas, tasks). `design.md` is the architecture deliverable (M1)._
_Inputs: D-009–D-019, P3 "Inputs for design", C-014 (verified: Python 3.12, Django 6.1.3, pytest-django 4.14, locmem mail in tests)._

## 1. Data model

| Model | Fields (main) | Notes |
|---|---|---|
| `User` (Django auth) | `is_staff` = admin, `is_active` | A13; relevance skips inactive users (R-004) |
| `Category` | `TextChoices`: `news`, `markets`, `disasters` | Fixed in code, because sources are code plugins |
| `SourceSetting` | `key` (unique), `enabled`, `last_run_at`, `last_error` | Synced from the source registry on ingest; the admin enable/disable target (R-004) |
| `Event` | `source`, `external_id`, `category`, `title`, `summary`, `url`, `occurred_at`, `severity` (1–4), `raw` (JSON), `first_seen_at`, `updated_at` | Unique `(source, external_id)` (A6) |
| `ImportanceRule` | `category` (unique), `min_severity`, `enabled`, `updated_by`, `updated_at` | One per category, admin-edited (D-009); a missing or disabled rule fails closed (R-003) |
| `Alert` | `user`, `category`, `channel` (registry key), `destination`, `active`, `created_at` | One destination per alert (D-019) |
| `Notification` | `alert`, `event`, `status` (`pending`/`sent`/`failed`), `attempts`, `created_at`, `sent_at` | Unique `(alert, event)` (A6); the DB hand-off between ingest and dispatch (D-017) |
| `DeliveryAttempt` | `notification`, `attempt_no`, `at`, `ok`, `error` (masked) | Delivery log for the admin (A8) |

## 2. Normalised severity (R-003). **Decision needed**

Every source maps its native signal onto **one 4-level scale**: 1 minor, 2 moderate, 3 severe, 4 extreme. The names follow the severity values of the Common Alerting Protocol (CAP), an emergency-alert standard (*from memory, cited as inspiration only; nothing depends on it*). The mapping lives in each source adapter, and `design.md` documents it:

| Source | Native signal | 1 minor | 2 moderate | 3 severe | 4 extreme |
|---|---|---|---|---|---|
| USGS (recorded/live) | magnitude | < 5.0 | 5.0–5.9 | 6.0–6.9 | ≥ 7.0 |
| Disaster fixture (non-quake: flood, storm, wildfire) | fixture `alert_level` green/yellow/orange/red | green | yellow | orange | red |
| Market fixture | abs(% move) | < 2 | 2–4.9 | 5–9.9 | ≥ 10 |
| News fixture | fixture `priority` routine/notable/major/breaking | routine | notable | major | breaking |

An admin rule = `min_severity` per category (seeded: 3 severe for all three).

Options:
- **(a) A 4-level scale, as above. Recommended.** Rules never depend on a source-specific field, every category works the same way, and a new source only needs a mapping. Cost: admins pick a level, not a raw number like "M5.5"; the thresholds behind a level are in code.
- (b) A universal 0–100 score. Finer-grained, but the numbers are arbitrary and harder to explain.
- (c) Typed rule fields per category (min magnitude, min % move, …). Precise, but couples rules to source fields, which is exactly what R-003 flagged. It also breaks for non-quake disasters.

Honest limit: for news, "importance" in the MVP is just the fixture's `priority` field. Real news importance is the hard problem (level-ups L4 and L7).

## 3. Plugin interfaces

```python
class Source(Protocol):
    key: str                     # "usgs", "fixture_news", …
    category: Category
    def fetch(self) -> Iterable[NormalisedEvent]: ...   # the adapter maps severity (§2)

class Channel(Protocol):
    key: str                     # "email", "slack"
    label: str
    def validate_destination(self, value: str) -> str: ...  # raises ValidationError (D-019)
    def mask(self, value: str) -> str: ...                  # for the admin and logs
    def send(self, destination: str, message: Message) -> None: ...  # raises DeliveryError
```

- Registries: module-level `register_source` / `register_channel`, filled in `AppConfig.ready()`. The `Alert.channel` choices come from the registry.
- Email: Django `send_mail` (console backend in dev, locmem in tests, SMTP via env). `validate_destination` checks the address is on `WORLD_ALERT_EMAIL_DOMAIN`.
- Slack: stdlib `urllib.request` JSON POST, so no extra dependency. `validate_destination` requires `https` and a host in `WORLD_ALERT_SLACK_ALLOWED_HOSTS` (default `hooks.slack.com`); dev and demo settings allow `http://127.0.0.1`. `mask` keeps the host plus the last 4 characters.
- Extensibility proof: a test registers a dummy third channel, and its alerts get delivered with no change to the core.

## 4. Pipeline (D-017, D-009 addendum, D-019)

```
ingest(sources=None) -> IngestReport
  for each enabled source: fetch → upsert Event on (source, external_id)
    new event, or severity changed on update  → evaluate(event)
evaluate(event):
  importance: ImportanceRule(category) exists, enabled, severity >= min_severity   (else stop: fail closed)
  relevance:  [stage(event) for stage in RELEVANCE_STAGES]   # MVP: active alerts of active users for the category
  create Notification(alert, event, pending)   # get_or_create → no duplicates
dispatch(max_attempts=3) -> DispatchReport
  for each pending Notification: channel.send(...) → DeliveryAttempt
    ok → sent; error → attempts += 1, stays pending until max_attempts → failed
```

- Relevance is a **list of stage functions**, so personal filters (L2) are added as stages, never wired into the core.
- Revisions: a severity change re-runs `evaluate`. An upgrade past the threshold notifies once; a downgrade sends nothing (retraction notices are a level-up).
- Entry points: `manage.py ingest [--once | --loop N] [--no-dispatch]`; the admin action "ingest now" calls the same functions.

## 5. UI and admin

- **User UI** (server-rendered): Django `LoginView`; `/alerts/` lists my alerts, plus a create form (category, channel from the registry, destination validated by the channel) and delete (POST). Minimal CSS.
- **Admin** (Django admin, designed on purpose):
  - `Event`, `Notification`, `DeliveryAttempt`: read-only, with `list_filter` on category, source, status and ok. Destinations shown masked.
  - `User`: activate/deactivate.
  - `Alert`: active toggle action, masked destination column.
  - `SourceSetting`: enable/disable action, last run, last error, plus the "ingest now" action.
  - `ImportanceRule`: editable. The changelist warns when a category has no enabled rule.
  - Non-staff users are kept out (Django default; covered by a test).

## 6. Delivery retries. **Decision needed**

- **(a) Retry across runs. Recommended.** A failed notification stays `pending` until `max_attempts`; each dispatch run (every poll) tries again. No sleeping inside a run, it fits the DB hand-off, and the attempts are visible in the admin.
- (b) Immediate retry within a run (e.g. 3 tries with short sleeps). Faster recovery from a brief glitch, but it blocks the run and mostly hits the same outage.

## 7. Layout, tooling, verification

- Django project at the repo root: `manage.py`, `worldalert/` (settings), app `alerts/` with `sources/`, `channels/`, `pipeline.py`, `fixtures/` (JSON, including the recorded USGS payload and a revised copy of one event), `templates/`. Tests in `tests/`.
- `pyproject.toml` with `uv`; Python 3.12, Django 6.1.x, pytest + pytest-django 4.14.x. No other runtime dependencies.
- Settings come from env, with safe offline defaults (console email, the local mock Slack allowed in dev).
- **Demo** `manage.py demo`, fully offline:
  1. fresh SQLite and seed: a user, an admin, an email alert and a Slack alert per category
  2. start a mock Slack webhook server on localhost (in a thread)
  3. `ingest` + `dispatch` on fixtures
  4. print the important events, the emails (console) and the received Slack payloads
  5. run ingest again, showing 0 new notifications (idempotency)
  6. load the revised USGS event, showing one new notification (upgrade)
- **Tests** are written with each feature:
  - severity mapping per source, using the recorded USGS payload
  - rules: threshold, disabled rule, missing rule
  - idempotency and revision
  - relevance skipping inactive users and alerts
  - channel validation (allowlist, SSRF cases such as `http://169.254.169.254`, other domains, email domain) and masking
  - dispatch states (ok, fail → retry → failed)
  - the dummy third channel
  - admin access (staff vs non-staff)
  - user UI create and validation
  - the demo as an end-to-end test
