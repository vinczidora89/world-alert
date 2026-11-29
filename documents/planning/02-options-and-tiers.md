# 02 · Options and feature tiers (P3)

_Phase 2 · 2026-11-29 · Status: **FINAL**, G1 passed with changes (R-001–R-005, C-013, D-019). The user decided stack S1 (D-016), architecture A2 with a database hand-off (D-017) and Tier 0 as listed with its cut order (D-018)._
_Inputs: P2 (`01-requirements-and-assumptions.md`), D-009–D-015._

## 1. Constraints the options must meet

The fixed points from earlier decisions:
- about 3h of build, including tests and review (D-006)
- runs offline, with fixture sources and fake channels (CLAUDE.md)
- importance → relevance pipeline (D-009 addendum)
- admin = observe + moderation + rule editing (D-011)
- the USGS adapter is built against a recorded payload (D-015)
- idempotent delivery (A6)
- a channel interface plus a registry (A12)
- minimal auth with roles (A13)
- one process, SQLite (A14)

Environment, checked 2026-11-29: Python 3.10.12 with `uv` 0.8.17 (it can install 3.12), Node 22.23, Docker 28.1, OpenSpec 2.2.0. No sqlite3 CLI, which doesn't matter because Python's built-in `sqlite3` module covers it.

## 2. Stack options

| | S1 · **Django** + server-rendered templates | S2 · FastAPI + Jinja2 + SQLAlchemy | S3 · TypeScript: Fastify/Express + SQLite + a small React or server-rendered UI |
|---|---|---|---|
| Admin view (D-011) | **Built-in Django admin** gives list/filter/search views and enable/disable toggles for users, alerts, events, deliveries and rules with a few lines of config. Leaves time for the core | Built by hand: tables, filters and forms, ~45–60 min | Built by hand, ~60 min+ |
| Auth and roles (A13) | Built in: real login, `is_staff` for admin, password hashing | Hand-rolled session or a user switcher | Hand-rolled |
| Data model and migrations | ORM plus migrations built in | SQLAlchemy, plus Alembic or `create_all` | Prisma or Drizzle, or raw SQL |
| Email channel | `django.core.mail` with console, SMTP and in-memory backends; the test runner captures mail in memory (*to verify in design*) | `smtplib` plus a hand-made fake | nodemailer plus a fake |
| Tests | pytest + pytest-django, test client | pytest + TestClient: very good | vitest: good |
| Boilerplate and "magic" | More framework conventions; the admin can look generic | Least magic, most explicit | Most boilerplate for this scope |
| AI coder reliability | Very high (common, stable framework) | Very high | High |
| Main risk | Admin customisation beyond the basics (e.g. a dashboard summary) costs time; reviewers may see the admin as "free" rather than designed | The admin and auth eat the build budget | Budget |

**Recommendation: S1, Django.** The brief's admin view and our role split (D-011, A13) are the parts Django gives almost free, and they are the least novel parts of the brief. That frees build time for what the brief actually asks for: importance, the pipeline, channel extensibility and delivery. The "admin looks generic" risk is acceptable for an internal tool (D-010). The admin is still *designed*: which models are shown, which fields can be edited, read-only delivery logs, filters for failures. That design goes in `design.md`.

## 3. Architecture options (process shape)

| | A1 · Web process with an in-process scheduler thread (e.g. APScheduler) | A2 · **One codebase, two entry points**: web server + `ingest` command (`--once` / `--loop N`) | A3 · Separate services + queue (Celery/Redis, worker) |
|---|---|---|---|
| Simplicity | Medium: thread lifecycle, double-start under dev autoreload | **High**: plain functions, no extra dependency | Low |
| Demo and test determinism | Timing-dependent | **Deterministic**: the demo runs `ingest --once` on fixtures | Needs broker containers |
| Polling (A5) | Built in | `--loop N`, or cron/systemd in production | Celery beat |
| Path to scale | Poor | Fine: the loop can become a worker later | Best, but premature |

**The real competition is A2 vs A3** (the user's framing, confirmed). A1 trades A2's determinism for running as one process, with the fiddliest lifecycle of the three, so it isn't a real competitor.

| A3 buys | When it matters | Cost now |
|---|---|---|
| Delivery doesn't block ingestion | Many notifications per run; slow or unreliable channel APIs | A broker (Redis in Docker) + a worker + queue config: a 3–4 process demo, a harder clean-checkout run |
| Durable retries with backoff (minutes or hours, survive restarts) | Delivery SLAs | New failure modes (lost or duplicated tasks, serialization) needing their own tests |
| Horizontal worker scaling, failure isolation | Real volume | Tests usually run the queue in "eager" mode, so the async path wouldn't be tested anyway |

At our scale (tens of users, hundreds of events a day, A14), a synchronous run delivers in seconds, so none of A3's benefits show up yet.

**Decision: A2, built as a stepping stone to A3 (D-017).** The **database is the hand-off between stages**: ingest only creates `Notification` rows with status `pending`; a separate **dispatch** step picks up pending rows, sends them and records `DeliveryAttempt`s. In the MVP the `ingest` command runs ingest then dispatch, one after the other. Moving to A3 (L6) means running dispatch as a worker task, with no change to the pipeline or the data model. Retries are natural (a failed row goes back to pending, within the retry limit), and the admin's delivery log *is* the queue's state. Move to A3 when dispatch time delays polling, delivery needs long backoff, or volume needs more than one worker.

The ingest run executes the whole pipeline synchronously: sources → normalise and store → importance → relevance → notifications → dispatch → delivery attempts. The same functions are called from the web UI's admin action "ingest now", from tests and from the demo.

### Pipeline sketch (detailed in design.md, G2)

```
Source (plugin)          FixtureSource(news|markets|disasters), UsgsSource(recorded | live)
   │  fetch() -> RawItems
   ▼
Normaliser               -> Event(source, external_id, category, title, severity fields, url, occurred_at, raw)
   │  upsert on (source, external_id)       ← revision handling: open question from D-015
   ▼
Importance stage         one admin-edited ImportanceRule per category (global, D-009) → important? yes/no
   ▼
Relevance stage(s)       MVP: users subscribed to the category with an active alert
   │                     later: personal filters as extra stages (D-009 addendum)
   ▼
Notification             unique (alert, event), status=pending  ← idempotency, A6; DB hand-off (D-017)
   ▼  (separate dispatch step, run right after ingest in the MVP)
Dispatcher → ChannelRegistry["email" | "slack" | …] → Channel.send(destination, notification)
   ▼
DeliveryAttempt          status, error, attempt number (small retry, A8) → shown in the admin
```

The two extension points have the same plugin shape: a `Source` interface plus registry, and a `Channel` interface plus registry. Adding a channel = one class + one registration + its destination-config validation. The MVP tests prove this by registering a dummy third channel in a test.

## 4. Feature tiers

### Tier 0: the MVP (to be built)

_Updated after G1 (D-019): single destination, destination safety, revision re-evaluation, G3 line, merged cut order. Tests are written with each feature._

| # | Feature | Brief / decision | Est. |
|---|---|---|---|
| F1 | Project skeleton, models, migrations, seed (users with roles, categories, default importance rules, source settings) | A13, A14, R-004 | 25m |
| F2 | Source plugins: fixture sources for news, markets and disasters (JSON); USGS adapter on the recorded payload; live fetch behind an env flag | B2, B3, D-015 | 30m |
| F3 | Pipeline: normalise and upsert on (source, external_id); **re-run importance when severity changes** (USGS revisions); importance (global rule per category, fail closed if there's no rule); relevance (active subscriptions of active users); notifications unique per (alert, event), status `pending` | B2, D-009, A6, D-017, D-019 | 45m |
| F4 | Channels: interface + registry; email (Django mail backend); Slack (incoming webhook, JSON POST); **destination validation (Slack host allowlist, email domain) and webhook masking**; dispatch step with delivery attempts + small retry | B4, B5, A7, A8, A12, D-019 | 45m |
| F5 | User UI: log in, list, create and delete my alerts (category + channel + **one** destination) | B1, A9 (D-019) | 20m |
| F6 | Admin (Django admin): users, alerts, events, deliveries (read-only, failure filter, masked URLs), enable/disable toggles (users, alerts, sources), importance-rule editing, missing-rule warning, "ingest now" action | B6, D-011, R-003, R-004 | 20m |
| F7 | Verification: end-to-end offline demo command (fixture events in → rules matched → email captured and Slack POST received by a local mock webhook); test suite completed (unit tests come with F1–F6) | M4 | 25m |
| G3 | Reviewer run, triage, fixes | D-007 | 25m |
| | **Total** | | **≈3h55m** against 3h build + 0.5h buffer + ~20m saved in phases 0–2 |

**Merged cut order (D-019)**, applied only if the build actually runs over, each cut logged:
1. live USGS fetch flag
2. retry (keep the attempt log, a single attempt)
3. admin "ingest now" action (the CLI covers it)
4. user-UI delete (deleting through the admin)
5. admin rule editing → read-only seeded config (D-011)
6. revision re-evaluation (back to a level-up)
7. the USGS adapter (back to D-012 fixtures)

### Inputs for design (phase 3, checked at G2)

- **Normalised severity per category** (R-003): every source maps to one scale per category, so an importance rule never depends on a source-specific field. Example: disasters use a level scale that both earthquake magnitude and non-quake fixture events map onto.
- **A missing rule fails closed** (R-003): nothing is sent, and the admin shows a warning.
- **Source settings model** (R-004), kept in sync with the code registry: enabled/disabled, last run, last error.
- **Relevance skips inactive users and alerts** (R-004).
- Verify that Django's test runner uses the in-memory mail backend (D-016).

### Level-ups (designed, not built), each building on a Tier-0 seam

| Tier | Level-up | Builds on | Change needed | Est. |
|---|---|---|---|---|
| ~~L1~~ | ~~Re-evaluate revised events~~ moved into Tier 0 F3 (D-019, R-005) | | | |
| L2 | Personal relevance filters (keywords, region, symbol, own threshold) | relevance stage | extra stages + filter fields on Alert | 45m |
| L3 | More channels (Teams, generic webhook, SMS) | channel registry | one class + config validation each | 15–30m each |
| L4 | Real news and market providers | source registry | adapter + key handling; market % move needs price state | 45m+ each |
| L5 | Noise control: digests, cooldowns, quiet hours | notification records | a scheduler step that batches pending notifications | 45m |
| L6 | Durable delivery: A3 architecture, queue + backoff | the DB hand-off between ingest and dispatch (D-017) | run the dispatch step as a worker task (Celery/RQ); pending notifications and the attempts table already exist | 1h |
| L7 | LLM importance or relevance scoring | importance stage | an alternative `ImportanceEvaluator` implementation behind the same stage interface | 1h |
| L8 | Slack app with OAuth, per-user DMs | Slack channel | new channel type `slack_dm`; OAuth install flow | 1h |
| L9 | Multi-tenancy + SSO | data-access layer, auth | Organisation model + scoping; Django SSO plugin | 1.5h+ |
| L10 | Admin dashboard summary (counts, failure rate) | delivery attempts | one custom admin view | 30m |

## 5. Decisions needed from the user

1. Stack: S1 Django (recommended) / S2 FastAPI / S3 TypeScript
2. Architecture: A2, two entry points (recommended) / A1 / A3
3. Tier-0 scope and the cut order above: accept, or move items between Tier 0 and the level-ups

## Decisions recorded

- D-016 · Stack: Django (S1)
- D-017 · Architecture: A2, two entry points, with a DB hand-off between ingest and dispatch; A3 = L6
- D-018 · Tier 0 = F1–F7, build all of it; apply the cut order only if the build actually runs over
- D-019 · G1 changes: one destination per alert, destination safety, revision re-evaluation in Tier 0, merged cut order, G3 in the estimate
