# Decision log: product

Append-only. Superseded entries stay, with their status changed.

**Scope:** what is built: users, scope, requirements and assumptions, data sources, architecture, stack, data model, channels, admin.

**Numbering is shared** with `decisions-process.md`: one `D-###` sequence across both files, so references elsewhere stay valid. Before adding an entry, take the next free number across *both* files.

Template:

```
## D-### · <title>
- Date: YYYY-MM-DD · Phase: <0–5> · Status: accepted | superseded by D-### | revisit
- Context: <what forced the decision; brief quote if relevant>
- Options: <A / B / C, one line each with the main trade-off>
- Decision: <chosen option>
- Why: <reasoning>
- Revisit if: <what would change it>
- Decided by: user | AI proposal accepted by user | AI (minor)
```

---

## D-009 · "Important" = admin-curated global rules per category
- Date: 2026-11-29 · Phase: 1 · Status: accepted
- Context: The brief never defines "something important" (gap G1 in `planning/01-requirements-and-assumptions.md`).
- Options: (A) user-defined thresholds per alert, on top of source-native severity: the AI's recommendation / (B) admin-curated global importance: users only pick categories / (C) LLM-scored importance
- Decision: B. Each event gets a category and a normalised severity from source-native signals. Admins maintain one importance rule per category (thresholds, keywords). An event that passes the rule is important, and it goes to every user subscribed to that category.
- Why: The user chose one organisation-wide definition of "important" over per-user tuning. The user side stays trivial (pick a category and a destination), and it fits the internal-tool framing (D-010). It is still deterministic and testable offline, unlike C.
- Consequences: admin scope must include editing importance rules (D-011, C-009). Personal per-user filters become a level-up.
- Interpretation: rules per category, not admins approving individual events by hand (that would delay every alert until an admin acts). Confirmed by the user on 2026-11-29.
- Revisit if: users need personalised thresholds. Add personal filters as a second stage after the global rule (level-up).
- Decided by: user (overrode the AI's recommendation, C-007)
- Addendum (2026-11-29, follow-up discussion with the user): **why this is simpler for the MVP, and how it stays open to more user options later.**
  - The user's framing: long term, more user-defined options are the way to go; for the MVP, defining as much as possible globally cuts complexity, at the cost of somewhat more admin functionality.
  - Complexity check (AI analysis, agreed by the user): the per-category rule schema is the same work whoever edits it. With global rules there are 3 rule rows instead of one per alert, matching runs once per event instead of once per (event × alert), and the test matrix goes from users × rule variations to about 3 rules × pass/fail. The rule form moves from the user UI to the admin UI rather than being added. Net: lower.
  - Accepted costs: coarser alerts (admins have to set tight thresholds to keep noise down); rule edits apply only to new events, with no retroactive re-check.
  - **Design constraint for phase 3 (checked at G2):** keep *importance* (global, admin: "is this event important at all?") separate from *relevance* (per user: "does this user care?"). Matching is a pipeline: event → importance check → relevance check → deliver. In the MVP, relevance is only the category subscription. Personal filters (keywords, regions, symbols, own thresholds) later become extra relevance checks, not a rewrite. Don't wire "category → subscribers" straight into the matching code.


## D-010 · Users: internal tool for a single organisation
- Date: 2026-11-29 · Phase: 1 · Status: accepted
- Context: Gap G3: the brief doesn't say who the users are. Slack points to a workplace.
- Options: internal, one org / multi-tenant B2B SaaS / public consumers
- Decision: Internal tool for one organisation: one Slack workspace, company email, no multi-tenancy, no public sign-up. Minimal auth with a user/admin role.
- Why: It matches the Slack hint and removes tenancy, sign-up and most email-compliance work from a 3h build.
- Revisit if: the PM says it is a customer-facing product. That would need tenancy in the data model and admin scoping.
- Decided by: AI proposal accepted by user


## D-011 · Admin view: observe, light moderation, importance rules
- Date: 2026-11-29 · Phase: 1 · Status: accepted
- Context: Gap G4: the admin view has no stated purpose.
- Options: observe only / observe + light moderation / full runtime configuration
- Decision: Observe + light moderation, as the user chose: users, alerts, recent events, and the delivery log with failures; enable or disable a user, an alert or a source. **Plus editing the importance rule for each category**, which D-009 requires (C-009). No runtime channel or source configuration.
- Why: The most useful admin functions within budget. Without rule editing, admin-curated importance would exist only in config files.
- Revisit if: the build runs over time. Rule editing could then fall back to a seeded config file shown read-only in the admin view, and that fallback would be logged.
- Decided by: user (scope); AI (adding rule editing as a consequence of D-009, flagged to the user)


## D-012 · Event sources: fixture/replay only in the MVP
- Date: 2026-11-29 · Phase: 1 · Status: superseded by D-015
- Context: Gap G2: no data source is named. The demo must run offline (CLAUDE.md).
- Options: fixtures plus one real keyless feed, env-gated (the AI's recommendation) / fixtures only / real feeds for all three categories
- Decision: Fixtures only. A pluggable source interface, with fixture/replay sources for news, markets and disasters. Real providers are designed in P3 as level-ups, not built.
- Why: The user chose the fastest, fully offline path. Extensibility is shown by the interface itself. A real adapter is a contained follow-up.
- Risk accepted: nothing proves the source interface fits a real provider. Mitigation: the fixture event shape is checked against at least one real feed format (e.g. USGS GeoJSON) during design, and that check is logged.
- Revisit if: time is left after G3. Build one real keyless adapter as the first level-up.
- Decided by: user (overrode the AI's recommendation, C-008)


## D-013 · Baseline assumptions A5–A14 for the MVP
- Date: 2026-11-29 · Phase: 1 · Status: accepted (A9 amended by D-019: one destination per alert)
- Context: The remaining gaps G5–G12 in `planning/01-requirements-and-assumptions.md`, plus auth and scale, which the brief doesn't mention.
- Options: each assumption lists its own options and reasoning in P2 §3. Taken as a bundle because none of them is a hard trade-off at MVP scale.
- Decision:
  - A5: poll sources on an interval, plus a manual ingest/replay command for the demo
  - A6: at most one notification per (alert, event) (unique constraint); events deduplicated by `(source, external_id)`; no digests or quiet hours
  - A7: Slack via incoming webhook URL, not a Slack app
  - A8: every delivery attempt recorded with status and error, failures visible to admins, a small fixed retry, no queue infrastructure
  - A9: an alert = a user's subscription to one category plus one or more destinations
  - A10: short plain-text templates per channel
  - A11: no email-compliance work (internal tool, D-010)
  - A12: developers add channels in code: one `send(destination, notification)` interface plus a registry, each channel defining its own destination config
  - A13: minimal auth: seeded users with a user/admin role
  - A14: single process, SQLite, small scale
- Why: Each one is the smallest option that still meets the brief and keeps the demo offline and testable. A6 is in scope because polling makes duplicate sends certain otherwise.
- Revisit if: a level-up needs one of them lifted. Each is listed in "Later / level-ups" in `deliverables.md`.
- Decided by: AI proposal accepted by user

## D-015 · Event sources: fixtures plus a USGS earthquake adapter built on a recorded real payload
- Date: 2026-11-29 · Phase: 1 · Status: accepted (supersedes D-012); revision question settled by D-019
- Context: Reviewing P2, the user questioned whether real providers should be cut from the MVP outright (C-010). D-012 had accepted the risk that nothing proves the source interface fits a real provider.
- Options:
  - (A) fixtures only (D-012)
  - (B) fixtures plus live real feeds for all three categories: news and markets mostly need keys, NewsAPI's free tier is for development only, market severity needs price-history state; ~2h+
  - (C) fixtures plus one live keyless feed: the demo would depend on live data, and if no event passes the threshold, nothing happens
  - (D) a USGS earthquake adapter written against a **recorded real USGS response used as the fixture**, with live fetch behind an env flag; news and markets stay as fixtures
- Decision: D.
- Why:
  - It removes D-012's accepted risk at the lowest cost (~20–30 min, about 10–15% of the build budget).
  - The demo and tests stay offline and deterministic.
  - USGS is the only one of the three categories with a free, keyless feed that has a built-in severity signal (magnitude).
- Verified 2026-11-29 (C-011): `GET https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson` → HTTP 200, no key, GeoJSON `FeatureCollection` of 20 features with `id`, `properties.mag/place/time/updated/url/alert/tsunami/sig`; `time` is epoch ms. Sample kept in `documents/planning/evidence/usgs-4.5_day-2026-11-29.geojson`.
- Cut order if the build runs over: first the live-fetch flag (the recorded-format adapter stays), then the adapter (back to D-012).
- Open for design (phase 3): USGS revises events after first publishing them (`updated`). With dedup on `(source, external_id)` (A6), an event first ingested below the threshold and later revised above it would never alert. Decide whether to re-evaluate on update.
- Revisit if: the build runs over (follow the cut order above), or a keyless news or market source with a usable severity signal turns up.
- Decided by: AI proposal accepted by user

## D-016 · Stack: Django, server-rendered templates, SQLite, pytest
- Date: 2026-11-29 · Phase: 2 · Status: accepted
- Context: Choosing a stack for an MVP with a ~3h build that has to include an admin view (D-011) and a user/admin role split (A13). Comparison in `planning/02-options-and-tiers.md` §2.
- Options: S1 Django + templates / S2 FastAPI + Jinja2 + SQLAlchemy / S3 TypeScript (Fastify/Express + SQLite)
- Decision: S1. Django with server-rendered templates, SQLite, pytest + pytest-django. Python 3.12 via `uv` (system Python is 3.10.12).
- Why: The built-in admin (list/filter/search views, toggles, editing) and auth (`is_staff`) cover the admin view and roles, the least novel parts of the brief, in minutes. That leaves the build budget for the core: importance, the pipeline, channel extensibility and delivery. Django also has mail backends for console, SMTP and tests.
- Accepted risk: the admin looks generic (fine for an internal tool, D-010), and reviewers may see it as "free". The admin's *design* (which models are shown, read-only logs, failure filters, editable fields) is written into `design.md` so it is reviewable at G2.
- To verify in design (not assumed): Django's test runner swaps in the in-memory mail backend (`mail.outbox`); current Django and pytest-django versions on Python 3.12.
- Revisit if: the admin needs heavy customisation beyond the built-in admin.
- Decided by: AI proposal accepted by user

## D-017 · Architecture: one codebase, two entry points, DB hand-off between ingest and dispatch
- Date: 2026-11-29 · Phase: 2 · Status: accepted
- Context: How polling (A5) runs, and how the process is shaped. Comparison in P3 §3.
- Options: A1 a scheduler thread inside the web process / A2 web server + an `ingest` command (`--once`/`--loop N`) / A3 separate services + queue (Celery/Redis)
- Decision: A2, built as a stepping stone to A3. Ingest creates `Notification` rows with status `pending`. A separate dispatch step sends them and records `DeliveryAttempt`s. In the MVP the command runs both, one after the other.
- Why: The user framed the real choice as A2 vs A3, with A3 fitting a later stage but overkill now. At our scale (A14) synchronous delivery takes seconds. A3's costs (broker, worker, more processes, new failure modes, async path untested in eager mode) buy nothing yet. The DB hand-off makes the A3 move (L6) a change in how dispatch runs, with no change to the pipeline or the data model. It also gives retries a natural home, and the delivery log becomes the queue's state.
- Revisit if: dispatch time delays polling, delivery needs long backoff, or volume needs more than one worker → L6.
- Decided by: user (framing: A2 vs A3); AI proposal accepted (the DB hand-off)

## D-018 · MVP scope: Tier 0 = F1–F7, with a pre-agreed cut order
- Date: 2026-11-29 · Phase: 2 · Status: accepted (estimate and cut order amended by D-019)
- Context: Tier 0 (P3 §4) is estimated at ≈3h15m against the 3h build budget (D-006).
- Options: build all of it, cutting only if the build actually runs over / pre-cut the live USGS flag and retry now / move items between tiers
- Decision: Build F1–F7 as listed. If the build runs over, cut in this order: (1) the live USGS fetch flag, (2) retry (keep the attempt log), (3) the admin "ingest now" action, (4) user-UI delete. Log every cut as a C-entry.
- Why: 15 minutes over is small next to the 0.5h buffer. Fixing the cut order now means cuts aren't improvised under time pressure.
- Revisit if: the build is over about 3h with F1–F7 unfinished. Apply the cut order; anything beyond it goes to the user.
- Decided by: AI proposal accepted by user

## D-019 · Scope changes from the G1 review
- Date: 2026-11-29 · Phase: 2 · Status: accepted (amends D-013/A9, D-015, D-018)
- Context: The G1 review (R-001–R-005, triage C-013) found the build estimate missing the G3 review, user-entered destinations unvalidated, and the USGS revision case routine in real data.
- Options: per finding, accept / reject / defer to design. Triage reasoning in C-013.
- Decision:
  1. **One destination per alert** (amends A9). An alert = category + channel + one destination. Both channels = two alerts.
  2. **Destination safety in Tier 0 (F4/F5):** Slack webhook URL must be `https://` on an allowlisted host (`hooks.slack.com` by default; settings-driven so dev/demo can allow the local mock); email must be on the configured company domain; webhook URLs masked in the admin and in stored delivery errors.
  3. **Re-evaluate revised events in Tier 0 (F3):** when an upsert changes an event's severity fields, run the importance check again; unique (alert, event) prevents duplicates. Settles the open question in D-015.
  4. **Merged cut order** (replaces the lists in D-011, D-015, D-018): (1) live USGS fetch flag → (2) retry (keep the attempt log) → (3) admin "ingest now" action → (4) user-UI delete → (5) admin rule editing falls back to a read-only seeded config (D-011) → (6) revision re-evaluation → (7) the USGS adapter (back to D-012 fixtures).
  5. Estimate gets a G3 line (review + triage + fixes); tests are written with each feature, not batched in F7.
- Why: (1) saves real time with no user-facing loss; (2) SSRF and credential exposure are basic security issues that G3 would rightly flag, and cheap now; (3) the only real source would otherwise have a known correctness bug; (4)(5) one honest budget and one cut list.
- Revisit if: the build runs over. Follow the cut order; anything beyond it goes to the user.
- Decided by: reviewer findings, triaged by AI, approved by user

## D-021 · Importance rules measure severity on a 4-level scale
- Date: 2026-11-29 · Phase: 3 · Status: accepted
- Context: R-003: a rule mustn't depend on a source-specific field when a category has more than one source. Options in `planning/03-design-outline.md` §2.
- Options: (a) 4-level scale (minor/moderate/severe/extreme, names after CAP severity) that each source adapter maps onto / (b) a universal 0–100 score / (c) typed rule fields per category (min magnitude, min % move, …)
- Decision: (a). An `ImportanceRule` per category = `min_severity` (1–4), seeded at 3 (severe). The mappings (USGS magnitude, disaster-fixture alert level, market % move, news-fixture priority) are in the adapters and documented in `design.md`. A missing or disabled rule fails closed.
- Why: every category works the same way, a new source only needs a mapping, and it is easy for admins to understand. (b) is arbitrary; (c) couples rules to source fields and breaks for non-quake disasters.
- Accepted limits: admins pick a level, not a raw threshold; MVP news importance is only the fixture's `priority` field (real news importance: L4/L7).
- Revisit if: admins need finer control. Then make the level thresholds admin-editable per source, or add typed personal filters (L2).
- Decided by: AI proposal accepted by user

## D-022 · Delivery retries happen across dispatch runs
- Date: 2026-11-29 · Phase: 3 · Status: accepted
- Context: A8 calls for a small retry. Outline §6.
- Options: (a) a failed notification stays `pending` and the next dispatch run retries, up to `max_attempts` = 3, then `failed` / (b) immediate retries with sleeps inside one run
- Decision: (a).
- Why: no blocking sleeps; it fits the DB hand-off (D-017); each attempt is a `DeliveryAttempt` row the admin can see. Immediate retries mostly hit the same outage.
- Revisit if: delivery latency after a transient failure matters (then backoff in a worker, L6).
- Decided by: AI proposal accepted by user

## D-023 · MVP simplifications S1–S7 after G2
- Date: 2026-11-29 · Phase: 3 · Status: accepted (amends D-019 cut 4; refines the G2 triage, C-016)
- Context: The user asked for a pass over the triaged OpenSpec change for complexity not needed by the first level of functionality (C-017).
- Options: keep the change as triaged / apply each simplification that costs no functionality
- Decision:
  - S1: no alert deletion anywhere; users switch alerts on/off (cut 4 becomes "user-UI on/off toggle")
  - S2: no local-insecure flag; `http` only for an allowlisted loopback host
  - S3: built-in admin editing (`list_editable`, the user form's `is_active`) instead of custom toggle actions
  - S4: the demo runs on a throwaway DB via `scripts/demo.sh`; the command refuses a non-empty DB and never flushes
  - S5: no re-validation before each send
  - S6: no `--no-dispatch` flag
  - S7: exactly 3 fixed importance rules; no add/delete in the admin
- Why: same user-visible functionality, fewer fields, settings and code paths. The estimate drops from ≈3h55m to ≈3h15m (unverified), which leaves a margin against ~3h50m available.
- Revisit if: users need real deletion (privacy) → add a soft delete; operators change the allowlist on a live system → add re-validation before send (S5 as a level-up).
- Decided by: user (asked for the pass, approved all seven); AI (identified the items)

## D-025 · Per-item error isolation in ingest (amends design §7)
- Date: 2026-11-29 · Phase: 4 · Status: accepted (amends D-017's pipeline; design §7 "per-source isolation")
- Context: the post-G3 test gap analysis (C-028) found that one malformed item aborts its whole source on every poll. For example, a USGS feature missing `title` raises `KeyError` inside the adapter's generator, so one bad record blocks that feed permanently. A generator that raises can't be resumed, so a `try` in the pipeline alone can't skip just that item.
- Options:
  - (a) keep per-source isolation and document the limit
  - (b) adapters catch per-item normalisation errors and yield a `BadItem(ref, error)` marker; the pipeline counts them and also wraps each item's storage in its own `try`
  - (c) split the Source protocol into `fetch_raw()` + `normalise(raw)` so the pipeline owns per-item handling
- Decision: (b).
  - A bad item is skipped and counted (`IngestReport.bad_items`), and the other items of the same source are still ingested.
  - The source's `last_error` records the count and the first error, masked.
  - A source that raises (when called, or mid-iteration for a third-party generator) is still isolated per source, as before.
- Why: (b) fixes the real-data failure mode with a small change and leaves the Source protocol's shape (one `fetch()`) unchanged. (c) is cleaner but changes every adapter and the plugin contract. (a) leaves a known way for a feed to stop updating silently. The per-item storage `try` also covers the C-021 concern (a concurrent insert of the same new event aborting the rest of that source's run).
- Revisit if: third-party sources become common. Then move to (c), so that per-item isolation doesn't depend on each adapter's discipline.
- Decided by: user (chose per-item isolation); AI (the mechanism)

## D-026 · SourceSetting rows are created on every `migrate` (post_migrate registry sync)
- Date: 2026-11-29 · Phase: 5 · Status: accepted (implements design §3 "registry sync"; C-034)
- Context: on a fresh install the admin "Source settings" list stayed empty until a CLI ingest had run, because rows were only created inside `ingest()`. So staff couldn't run "ingest now" or disable a source before its first run. Found in the manual UI walkthrough (C-034).
- Options:
  - (a) README note: "run `manage.py ingest` once first"
  - (b) create the rows in `manage.py seed`: dev-only, and refused with DEBUG off unless passwords are set, so a production install would still be empty
  - (c) a data migration like the importance rules: freezes the key list at migration time, so every new source would need a migration, against the registry design (sources are code, D-015)
  - (d) a `post_migrate` handler that syncs a row for each registered source (`get_or_create`), the way Django creates permissions and content types
- Decision: (d). Idempotent; never changes an existing row's `enabled`; skipped when the table is absent (`migrate alerts zero`). `ingest()` keeps its own sync, for sources registered after the last migrate.
- Why: it works on every install path (dev, prod, tests), needs no extra step, and picks up new sources without a migration. (a) leaves a sharp edge; (b) and (c) are covered above.
- Revisit if: sources become runtime-configurable (DB-defined rather than code). Then rows would be created when a source is added.
- Decided by: user (asked for the fix); AI (the mechanism)
