# Proposal: add-world-alert-mvp

## Why

The brief asks for: "users to be able to set up alerts so they get notified when something important happens in the world — like breaking news, market movements, natural disasters", delivered by "both email and Slack", "flexible enough that we can add more channels later", with "an admin view too". Nothing exists yet. This change builds the Tier-0 MVP (F1–F7, D-018/D-019): a small, offline-demonstrable system that covers every sentence of the brief within a ~3h build (D-006).

## What Changes

- New Django project (D-016) with one app, SQLite, two entry points: the web server and an `ingest` management command (D-017).
- **Event ingestion**: pluggable sources behind a registry. Fixture sources for news, markets and non-quake disasters; a USGS earthquake adapter run against a recorded real payload, with live fetch behind an env flag (D-015). Events are upserted on `(source, external_id)`; every source maps its native signal onto one 4-level severity scale (D-021).
- **Alert matching**: a two-stage pipeline. Importance = one admin-edited rule per category (`min_severity`), failing closed when the rule is missing or disabled (D-009, R-003). Importance is a single replaceable function. Relevance = a list of stages starting from all alerts; the MVP stages are "same category" and "active alerts of active users" (D-009 addendum, R-004, R-014). Revised events are re-evaluated when their severity changes (D-019).
- **Notification delivery**: a channel interface plus registry; email and Slack (incoming webhook) channels; destination validation (Slack host allowlist, company email domain) and masking (D-019); a dispatch step that claims and sends `pending` notifications (at most once even with concurrent runs, R-006), records every attempt and retries across runs up to 3 attempts (D-017, D-022).
- **Alert management (user UI)**: log in, list, create and switch my alerts on/off; alerts are never deleted, so delivery history is kept (R-013); one alert = category + channel + one destination (D-019).
- **Admin console**: Django admin designed for observe + light moderation + importance-rule editing (D-011): read-only events, notifications and delivery attempts with failure filters and masked destinations; enable/disable users, alerts and sources with the admin's built-in editing; edit the 3 fixed rules; a disabled-rule warning; an "ingest now" action.
- **Offline demo and tests**: `manage.py demo` runs the full flow on fixtures with console email and a local mock Slack webhook; pytest suite written alongside each feature.

## Capabilities

### New Capabilities
- `event-ingestion`: fetching events from registered sources, normalising them (category, 4-level severity), idempotent storage and revision detection.
- `alert-matching`: deciding which events are important (global per-category rules) and which alerts they are relevant to, producing at most one notification per (alert, event).
- `notification-delivery`: the channel contract, the email and Slack channels, destination validation and masking, and dispatch with attempt logging and retries.
- `alert-management`: authenticated users managing their own alerts in the web UI.
- `admin-console`: staff-only observation, moderation and importance-rule editing.

### Modified Capabilities
- None (no existing specs).

## Impact

- New code: `manage.py`, `worldalert/` (settings), `alerts/` app (models, `sources/`, `channels/`, `pipeline.py`, `fixtures/`, `templates/`, management commands `ingest`, `seed`, `demo`), `tests/`, `pyproject.toml`.
- Dependencies: Python 3.12, Django 6.1.x, pytest, pytest-django 4.14.x (verified in C-014). No other runtime dependency; Slack uses stdlib `urllib.request`.
- External systems: none required. Optional, env-gated: live USGS feed (verified C-011), SMTP, real Slack webhooks.

## Out of scope

Deferred, with designed level-ups (P2 §5a, P3 §4 "Level-ups"): personal relevance filters (L2), more channels (L3), real news/market providers (L4), digests/cooldowns/quiet hours (L5), queue-based durable delivery (L6), LLM scoring (L7), Slack app/OAuth DMs (L8), multi-tenancy and SSO (L9), admin dashboard (L10), retraction notices on downgrade, admin override of single events, self sign-up, email compliance, runtime channel/source configuration, cross-source dedup, streaming ingestion.
