# Tasks: add-world-alert-mvp

Groups follow Tier 0 F1–F7 (P3 §4); each group is one coder run. Tests land with the group that builds the feature. `[cut N]` = item N of the merged cut order (D-019, design.md §13); apply a cut only if the build actually runs over, and log it as a C-entry. Verify every group with `uv run pytest -q` before ticking it.

## 1. F1 · Skeleton, models, seed (≈25m)

- [ ] 1.1 Create `pyproject.toml` (uv; Python 3.12; Django 6.1.x; dev: pytest, pytest-django 4.14.x), `manage.py`, `worldalert/` settings reading the env vars in design.md §11, app `alerts/`, `tests/`, pytest config; verify `uv run python manage.py check` reports no issues and `uv run pytest -q` runs (0 tests is fine)
- [ ] 1.2 Add `Category`, `Severity` and the models `SourceSetting`, `Event`, `ImportanceRule`, `Alert`, `Notification` (incl. `sending`/`skipped`), `DeliveryAttempt` with the constraints, `PROTECT` FKs and destination-free `__str__` in design.md §4, plus migrations; set SQLite `transaction_mode` `IMMEDIATE` and `timeout`; verify with a test that a duplicate `(source, external_id)` and a duplicate `(alert, event)` raise `IntegrityError`, and that `str(alert)` doesn't contain the destination
- [ ] 1.3 Add `seed_default_rules(model)` and a data migration that calls it with the historical model (`apps.get_model`); add a `default_rules` pytest fixture for `transactional_db` tests; verify the "Seeded default rules / Fresh database" scenario as a test
- [ ] 1.4 Add `manage.py seed` creating `admin` (superuser) and `ana` (user, `ana@example.com`) with dev passwords, idempotently; verify a test runs it twice and finds exactly 2 users

## 2. F2 · Sources (≈30m)

- [ ] 2.1 Add `NormalisedEvent`, the `Source` protocol and the source registry (register, get, all, duplicate key error), registered in `AlertsConfig.ready()`; add a registry-restoring pytest fixture; verify registry unit tests
- [ ] 2.2 Add fixture files `news.json`, `markets.json`, `disasters.json` (each level present, formats per design.md §5) and the three fixture sources with their severity mappings; verify the news, market and disaster mapping scenarios in `specs/event-ingestion` incl. boundaries and unknown values → 1
- [ ] 2.3 [cut 7] Copy the recorded payload to `alerts/fixtures/usgs-4.5_day.geojson`, add `usgs-revised.geojson` (`us6000ue4w` at M6.1, later `updated`) and `UsgsSource(path=...)` with the magnitude mapping; verify the "USGS magnitude" (the M ≥ 7.0 boundary via a synthetic feature, since the recording peaks at M6.7), "no magnitude" and "Recorded payload ingests fully" scenarios
- [ ] 2.4 [cut 1] Add the `WORLD_ALERT_USGS_LIVE` path using `urllib.request` with timeout; verify both "Live USGS fetch is opt-in" scenarios with `urlopen` stubbed (no real network in tests)

## 3. F3 · Pipeline: ingest and matching (≈45m)

- [ ] 3.1 Implement `ingest(sources=None) -> IngestReport`: SourceSetting sync, skip disabled (also for an explicit list), upsert on `(source, external_id)` in `transaction.atomic()`, per-source error isolation **around fetch and iteration**, masked `last_error`, `last_run_at` always set (`finally`); verify the idempotency, source enablement (incl. the explicit list) and both source-failure scenarios
- [ ] 3.2 Implement `evaluate(event)` with a replaceable `IMPORTANCE` function (`rule_based_importance`: missing/disabled rule fails closed, `severity >= min_severity`); verify every scenario of "Importance by category rule" and "Missing or disabled rule fails closed"
- [ ] 3.3 Implement `RELEVANCE_STAGES = [same_category, active_alerts_of_active_users]`, starting from all alerts, plus `Notification.get_or_create`; verify the relevance scenarios incl. the extra-stage test, "At most one notification" and "No backfill"
- [ ] 3.4 [cut 6] Re-evaluate on severity change only; verify "Revision detection" and all three "Revision upgrade/downgrade" scenarios using `usgs-revised.geojson`
- [ ] 3.5 Add `manage.py ingest [--once | --loop N]` (dispatch call wired in 4.5) printing the report; verify via `call_command` that it ingests and prints counts

## 4. F4 · Channels and dispatch (≈45m)

- [ ] 4.1 Add `Message`, `build_message(event)`, `DeliveryError`, the `Channel` protocol and channel registry; verify registry tests and a message-content test (title, severity label, category, URL)
- [ ] 4.2 Add the email channel (domain validation, mask, `send_mail`); verify the email validation and masking scenarios and delivery into `mail.outbox`
- [ ] 4.3 Add the Slack channel: allowlist/HTTPS/userinfo validation (http only for an allowlisted loopback host), mask, JSON POST with timeout via `build_opener(NoRedirect)` (a `HTTPRedirectHandler` subclass whose `redirect_request` returns `None`); add the mock-webhook pytest fixture (thread, port 0, configurable status); verify every Slack validation scenario incl. SSRF, "Default settings reject loopback", the redirect scenario and the Slack masking scenario
- [ ] 4.4 Implement `dispatch() -> DispatchReport`: pending oldest first, **claim each row with a conditional update `pending → sending`** (skip if 0 rows), inactive alert / inactive user → `skipped` (terminal, no attempt), unknown channel, one `DeliveryAttempt` per send, masked errors; verify "Two dispatch runs over the same pending row", "Dispatch records every attempt", "Dispatch skips…", "Unknown channel…" and "Error text never contains the raw destination"
- [ ] 4.5 Wire dispatch into `manage.py ingest`; verify the "Ingest command runs the pipeline" scenario
- [ ] 4.6 [cut 2] Retry across runs up to `WORLD_ALERT_MAX_ATTEMPTS`; verify "Three failures lead to failed" and "Recovery on a later run"
- [ ] 4.7 Add the dummy third channel test (registered only in the test); verify both "Channel contract and registry" scenarios (the form one may be completed in 5.2)

## 5. F5 · User UI (≈20m)

- [ ] 5.1 Add login/logout URLs, base template with minimal CSS, `/alerts/` list (own alerts, masked destinations); verify the authentication and "List my alerts" scenarios with the Django test client
- [ ] 5.2 Add the create form (category, registry channel choices, destination validated by the channel, owner from `request.user`); verify the three "Create an alert" scenarios and the dummy-channel form scenario
- [ ] 5.3 [cut 4] Add the POST-only on/off toggle scoped to the owner; verify the three "Turn my alert on or off" scenarios

## 6. F6 · Admin (≈20m)

- [ ] 6.1 Register `Event`, `Notification`, `DeliveryAttempt` read-only with the filters in design.md §9 and masked destination/error columns; verify the read-only, filter and masking scenarios in `specs/admin-console`, incl. "Destination absent from related-object displays"
- [ ] 6.2 Register `Alert` (masked destination, `active` via `list_editable`, no add/delete permission); the User admin stays Django's default (`is_active` on the form); verify "Deactivate an alert" and the Slack-URL-hidden scenario
- [ ] 6.3 Register `SourceSetting` with `enabled` via `list_editable`; verify "Disable a source"
- [ ] 6.4 [cut 5] Register `ImportanceRule` editable (`updated_by` set on save), no add/delete, with the disabled-rule changelist warning; verify "Lower a threshold", "Out-of-range severity rejected", "Rules cannot be added or deleted" and "Disabled rule warned"
- [ ] 6.5 [cut 3] Add the "ingest now" action on `SourceSetting` (disabled sources are skipped and reported); verify "Ingest now on fixtures"
- [ ] 6.6 Verify "Non-staff user denied" and "Staff user allowed" as tests

## 7. F7 · Demo and integration (≈25m)

- [ ] 7.1 Add `alerts/demo.py: run_demo()` (adds `127.0.0.1` to the Slack allowlist itself via `override_settings`, mock Slack thread, seed users/alerts, ingest+dispatch, re-ingest, revised USGS), the `manage.py demo` wrapper (refuses a non-empty DB, never flushes) and `scripts/demo.sh` (throwaway DB, migrate, demo) per design.md §11; verify by running `scripts/demo.sh` and pasting its output into the build log
- [ ] 7.2 Add the end-to-end test calling `run_demo()` (no flush anywhere) that asserts: the step-4 email count in `mail.outbox` and Slack payloads at the mock match the important fixture events × 1 per category alert, step 5 reports 0 new notifications, step 6 reports 2 new notifications for `us6000ue4w`; plus a test that `demo` refuses a non-empty DB
- [ ] 7.3 Add a minimal `README.md` stub with only the setup, test and demo commands (the full README is phase-5 work, R-012); verify each command runs as written
- [ ] 7.4 Run the full suite and `uv run python manage.py check`; verify both pass and record the real output for G3

## Workflow follow-up

- G3 build review by the `reviewer` after group 7 (D-007); no `openspec archive` (CLAUDE.md).
