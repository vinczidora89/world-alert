# AI review and correction log

Append-only. It records where AI output was wrong or doubtful, how that was caught, and what was done, plus checks that confirmed something non-obvious.

- `C-###`: correction or check, written by the main session (including the triage of reviewer findings)
- `R-###`: review finding, written by the `reviewer` agent at a gate

Templates:

```
### C-### · <short title>
- Date: YYYY-MM-DD · Phase: <0–5>
- AI output: <what was proposed/produced; quote or file ref>
- Caught by: human | self | test | docs | run | reviewer (R-###)
- Problem: <why it was wrong or doubtful>, or "confirmed" for a passed check
- Action: fixed | rejected | accepted as-is | rewritten (<how>)
- Evidence: <command/output, commit, file>
```

```
### R-### · <gate> · <short title>
- Date: YYYY-MM-DD
- Severity: blocker | major | minor | later
- Where: <file:line or doc section>
- Finding: <what is wrong>
- Evidence: <command + output, brief quote, decision ref>
- Suggested fix: <one or two lines>
- Triage: _pending (main session)_  → later: accepted/rejected, see C-###
```

---

### C-001 · Scrubber re-flagged its own redaction placeholder
- Date: 2026-11-29 · Phase: 0
- AI output: First version of `scripts/scrub.py`. Its `assigned-secret` pattern matched `password: [REDACTED]` after `--fix`, so `--check` could never pass on a scrubbed file, and the pre-commit hook would have blocked every commit containing a redacted secret.
- Caught by: test (planted-secrets fixture: `--fix` then `--check`)
- Problem: The value pattern `[^\s"']{8,}` also matches the 10-character placeholder.
- Action: fixed. Added a negative lookahead `(?!\[REDACTED)`. The re-check now reports 0 findings.
- Evidence: test run on 2026-11-29: `recheck exit=1` before the fix, `recheck exit=0` after.

### C-002 · Backfilled prompts were stamped with the wrong time
- Date: 2026-11-29 · Phase: 0
- AI output: The backfill of the two prompts sent before the hook existed went through the hook script, which stamps the current time (11:55:09) on both entries.
- Caught by: self (reading the generated log)
- Problem: The prompt log would misstate when the prompts were sent.
- Action: fixed. Replaced the stamps with the original transcript timestamps (11:49:50, 11:53:24) and labelled the entries "(backfilled)".
- Evidence: `prompts/prompt-log.md` headings.

### C-003 · Checks that passed on the prompt-capture setup
- Date: 2026-11-29 · Phase: 0
- AI output: The hooks and the scrubber (D-002).
- Caught by: run
- Problem: confirmed:
  - planted email, Anthropic key, Slack webhook, password and home path were all redacted, and `"input_tokens": 12345678` was left untouched
  - the scrubbed JSONL is still valid (`jq`)
  - a copy of the real session transcript had 0 occurrences of the user's email after the scrub
  - the `UserPromptSubmit` hook prints nothing to stdout
- Action: accepted as-is.
- Live check: the `UserPromptSubmit` hook fired on the next real prompt (entry at 12:04:21 UTC) with no `/hooks` reload needed. The `SessionEnd` hook can only be confirmed after a session ends; check `prompts/transcripts/`.
- Evidence: scratch test run on 2026-11-29 (session f8c64565 transcript).

### C-004 · Transcript hook died silently on large transcripts (SIGPIPE)
- Date: 2026-11-29 · Phase: 0
- AI output: `scripts/hooks/save-transcript.sh` used `jq … | head -n1` and `ls … | head -n1` under `set -euo pipefail`.
- Caught by: run. The user asked for this session's transcript in the harness commit, so the hook was run by hand on the real transcript (1.2 MB). It exited 141 and copied nothing.
- Problem: `head` closes the pipe after one line, so `jq` gets SIGPIPE, `pipefail` fails the pipeline, and `set -e` aborts the script. The earlier test (C-003) passed only because the transcript was still small (about 0.5 MB) and jq finished before `head` closed the pipe. In production the hook command ends in `2>/dev/null || true`, so it would have failed with no visible error and no transcripts would ever have been saved.
- Action: fixed. No `| head` pipes in the script any more: `jq -n 'first(inputs | …)'` and a glob loop instead.
- Evidence: before the fix, `exit=141` and an empty `prompts/transcripts/`. After the fix, run 1 and run 2 (the resumed-session path) both returned `exit=0`, and the output is valid JSONL.
- Lesson: a test that passes on small input proves less than it seems. Silencing hook errors (`|| true`) hid this failure.

### C-005 · Checked the transcript scrub for over-redaction
- Date: 2026-11-29 · Phase: 0
- AI output: The scrubbed copy of the session transcript.
- Caught by: run. There were fewer `REDACTED_*` markers after scrubbing than in the source, which looked like a pattern eating a larger span than intended.
- Problem: confirmed fine. A string-level diff of every JSON string, original against scrubbed, showed only the home path, the email and account IDs, and the fake secrets planted during testing. The count gap came from the live transcript growing between the copy and the count.
- Action: accepted as-is.
- Evidence: diff output on 2026-11-29; the user's email local part occurs 0 times; home path 0 times; `scrub.py --check prompts` returns 0.

### C-006 · SessionEnd hook confirmed live on `/clear`
- Date: 2026-11-29 · Phase: 1
- AI output: The `SessionEnd` transcript hook (D-002), left unconfirmed in C-003.
- Caught by: run
- Problem: confirmed. After the user's `/clear`, `prompts/transcripts/2026-11-29_f8c64565-….jsonl` had mtime 12:22:07 UTC, which matches the `/clear` (the new session's first prompt is at 12:22:19 UTC). Its last user entries are the final prompts of the old session. `scrub.py --check prompts` printed `0 item(s) found`.
- Action: accepted as-is. The open item from C-003 is closed.
- Evidence: `stat` mtime `2026-11-29 13:22:07 +0100`; `scrub exit=0`.

### C-007 · User overrode the AI's recommendation on "importance"
- Date: 2026-11-29 · Phase: 1
- AI output: Proposed A1 in the draft P2, as the recommended option: "Importance comes from user-defined rules on structured events … Users set thresholds and filters per category."
- Caught by: human (answer to the phase-1 question set)
- Problem: Not an error but a product call. The user chose admin-curated global importance: one organisation-wide definition, with users only picking categories.
- Action: rewritten. A1 rejected (struck through in P2) and replaced, A9 reworked (an alert = a category subscription plus destinations), D-009 recorded.
- Evidence: `documents/planning/01-requirements-and-assumptions.md` §3 A1/A9; D-009.

### C-008 · User cut the real data source from the MVP
- Date: 2026-11-29 · Phase: 1
- AI output: Recommended "fixtures + 1 real keyless feed (likely the USGS earthquake feed), env-gated".
- Caught by: human
- Problem: Product and time call. The user chose fixtures only.
- Action: rewritten. A2 replaced, D-012 recorded with the accepted risk (nothing proves the interface fits a real provider) and a mitigation (check the fixture shape against a real feed format during design).
- Evidence: P2 §3 A2; D-012.

### C-009 · Self-check: the D-009 choice contradicted assumption A4
- Date: 2026-11-29 · Phase: 1
- AI output: Draft A4: "No runtime channel or source configuration", meaning admins configure nothing. The user accepted A4 in the same answer set where they chose admin-curated importance (D-009).
- Caught by: self (cross-checking the four answers against each other before recording them)
- Problem: If admins curate importance but can't edit importance rules, "curation" exists only in a config file. Taken together, the two answers were inconsistent.
- Action: fixed. Admin scope extended with editing the importance rule for each category (D-011), with a fallback (read-only seeded config) if the build runs over. Flagged to the user rather than settled silently.
- Evidence: P2 §3 A4; D-011.

### C-010 · "Out of scope" mixed real MVP cuts with things that don't apply
- Date: 2026-11-29 · Phase: 1
- AI output: P2 §5 "Explicitly out of scope" put real data providers, multi-tenancy and public sign-up in one list with things that genuinely don't apply to the product.
- Caught by: human (user review of P2)
- Problem: Real providers and multi-tenancy/sign-up are things the product will probably need. They were cut to fit the MVP timebox, which is different from being outside the product. One label hid that difference, and the reason for each cut (time cost vs. benefit) wasn't argued in the doc.
- Action: rewritten. The main session analysed the trade-offs per item. The user accepted the middle option for disasters (D-015, supersedes D-012) and keeping multi-tenancy and sign-up deferred. P2 §5 split into 5a "deferred from the MVP" (with reason, cost, trigger) and 5b "out of scope" (none so far).
- Evidence: P2 §5; user prompt 2026-11-29.

### C-011 · Verified the USGS feed before relying on it, and found the revision edge case
- Date: 2026-11-29 · Phase: 1
- AI output: The trade-off analysis for C-010 said, from memory: "USGS publishes keyless GeoJSON earthquake feeds", with magnitude as the severity signal. D-015 rests on this.
- Caught by: run (checked before recording D-015, per the "verify, don't trust" rule)
- Problem: confirmed. `curl https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson` → `http=200 type=application/json`, no key, `FeatureCollection` with 20 features; fields `id`, `mag`, `place`, `time` (epoch ms), `updated`, `url`, `alert`, `tsunami`, `sig` are present. **New finding:** the `updated` field shows USGS revises events after first publishing them, which the AI hadn't considered. With dedup on `(source, external_id)` (A6), an upward revision across the threshold would never alert.
- Action: accepted (format), and the revision case recorded as an open design question in D-015 and P2 §6 for phase 3.
- Evidence: `documents/planning/evidence/usgs-4.5_day-2026-11-29.geojson`; jq summary in this session's transcript.

### R-001 · G1 · Tier 0 estimate leaves out the G3 review, and the cut order recovers too little
- Date: 2026-11-29
- Severity: major
- Where: `documents/planning/02-options-and-tiers.md` §4 (Tier 0 table, cut order); D-018; `documents/deliverables.md` "What the budget means"
- Finding: `deliverables.md` says "The MVP must fit in about 3h of build time, **including tests and review**". The Tier 0 table adds up F1–F7 to "≈3h15m" and has no line for the G3 reviewer run, triage (C-entries) or fixes, and no time for orchestrating the coder. Tests seem to be budgeted only inside F7 ("pytest suite plus one offline demo command … local mock webhook", 30m). Realistically that puts the build at about 3h45m+. The cut order then saves very little: the live USGS flag, retry, the "ingest now" action and user-UI delete are each about 5–10 min, roughly 20–30 min in total. That doesn't cover even the stated 15-minute overrun plus the review time. There are also three separate cut lists that were never merged: D-015 ("first the live-fetch flag …, then the adapter"), D-011 (importance rules fall back to read-only seeded config), and D-018. Only D-018's list appears in P3. Related drift: A9 says an alert has "one or more destinations", but F5 says "category + channel + destination" (one).
- Evidence: P3 §4 table rows F1–F7 and "Total ≈3h15m"; D-018 "15 minutes over is small next to the 0.5h buffer"; D-015 "Cut order if the build runs over"; D-011 "Revisit if"; P2 §3 A9 vs P3 F5.
- Suggested fix: Add an explicit G3 line (review, triage and fixes, ~25–30 min) and say that tests are written with each feature, not in F7 alone. Merge all cut lists into D-018 and add at least one cut that saves real time, e.g. exactly one destination per alert (fix A9/F5 to match; a user who wants both channels creates two alerts), then the USGS adapter as in D-015.
- Triage: accepted → C-013, D-019

### R-002 · G1 · User-entered destinations are unvalidated outbound targets and secrets, which contradicts P2 §4
- Date: 2026-11-29
- Severity: major
- Where: P2 §3 A7, A9; P2 §4 "Secrets stay out of the repo"; P3 F4/F5
- Finding: A7/A9 have each user type in a Slack incoming-webhook URL and an email address, which are stored in the DB. That raises three scope-level concerns, and none is addressed: (1) **SSRF**: the server will POST to whatever URL a user enters, including internal hosts. (2) **Secret handling**: an incoming-webhook URL is a bearer credential. P2 §4 says "webhook URLs and SMTP credentials come from env or config", which contradicts storing them as user data that the Django admin will show in plain text (and that delivery error messages may echo). (3) **Mail relay**: any user can make the system send mail to any external address. For an internal tool (D-010), these are the "security basics" G3 will check, and they are cheaper to decide now than to retrofit.
- Evidence: P2:51 "Slack via incoming webhook URL set on the user's Slack destination"; P2:53 "(email address and/or Slack webhook)"; P2:67 "webhook URLs and SMTP credentials come from env or config". P3 only mentions "its destination-config validation" generically (P3:80).
- Suggested fix: Record one assumption: the Slack URL is validated against a configurable host allowlist (default `hooks.slack.com` over https; demo/test settings add the local mock). Email is limited to the user's own address or a configured org domain. Webhook URLs are masked in the admin and in stored errors. Correct the P2 §4 wording. The validation fits the per-channel destination-config hook from A12.
- Triage: accepted, with a nuance (the "contradicts P2 §4" claim is overstated) → C-013, D-019

### R-003 · G1 · Importance-rule semantics are ambiguous for a category with more than one source
- Date: 2026-11-29
- Severity: minor
- Where: D-009; P2 §3 A1; P3 F2/F3
- Finding: D-009 says every event gets "a normalised severity from source-native signals", and that admins keep "one importance rule per category (thresholds, keywords)". A1's examples are raw, source-specific fields ("min magnitude, min % move, news keywords or min priority"). P3 F2 plans **two** disaster sources: a disasters fixture **and** the USGS adapter. If the rule thresholds raw fields, a "min magnitude" rule doesn't apply to non-earthquake fixture disasters, so "one rule per category" breaks. If the rule thresholds the normalised severity, admins edit an abstract number, and the mapping from magnitude to severity becomes a hidden, non-admin-editable importance decision. Also unstated: what happens when a category has no rule or its rule is disabled (fail open or fail closed).
- Evidence: D-009 "Decision" text; P2:45 A1 examples; P3:90 F2 "fixture sources for news, markets and disasters (JSON); USGS adapter".
- Suggested fix: Settle this in `design.md` (G2). For example: rule = min normalised severity + optional keywords; each source documents its native→severity mapping; the admin shows the mapping; a missing or disabled rule fails closed (nothing is important). Alternatively, make the disaster fixture earthquake-only.
- Triage: accepted as design input for G2 → C-013

### R-004 · G1 · "Disable a source" and "disable a user" have no backing in Tier 0
- Date: 2026-11-29
- Severity: minor
- Where: D-011; P3 F1, F3, F6
- Finding: D-011 promises "enable or disable a user, an alert or a source". But sources are code plugins in a registry, with "No runtime channel or source configuration", and the F1 seed lists only "users with roles, categories, default importance rules", with no Source rows to toggle. F6 just says "enable/disable toggles". Django's `is_active` only blocks login, so disabling a user stops their alerts only if the relevance stage filters on it, and F3 says only "relevance (subscriptions)".
- Evidence: D-011 Decision; P3:89 F1; P3:91 F3; P3:94 F6.
- Suggested fix: Either add a small `Source` model synced from the registry (with an `enabled` flag that the ingest run checks), or drop source toggling and log it. Specify that relevance excludes inactive users, inactive alerts and disabled sources, with a test for each.
- Triage: accepted as design input for G2 → C-013

### R-005 · G1 · The USGS revision question is quietly pre-decided as a level-up, though revisions are routine
- Date: 2026-11-29
- Severity: minor
- Where: D-015 "Open for design (phase 3)"; P3 §4 L1; P3 pipeline sketch
- Finding: D-015 leaves the decision to phase 3, but P3 already lists it as L1 "designed, not built". The recorded sample shows that revisions are normal, not an edge case: all 20 features have `updated != time`. If an event is first ingested below the threshold and later revised above it, it never alerts. That silently misses an "important" event, which is the core promise of the brief. The single recorded snapshot also can't exercise this path.
- Evidence: `python3 -c` over `documents/planning/evidence/usgs-4.5_day-2026-11-29.geojson` → `20` features, `20` with `updated != time`, mag range 4.5–6.7.
- Suggested fix: Decide this explicitly at G2. Either build L1 (~20m, re-run importance on upsert when `updated` changes; the (alert, event) uniqueness still prevents duplicates, with a two-snapshot fixture test), or keep it deferred and list it as a known limitation in the README.
- Triage: accepted; moved into Tier 0 → C-013, D-019

**G1 verdict: APPROVE WITH CHANGES.** The scope maps to the brief and the decisions agree with each other. Before phase 3, re-baseline the time budget (R-001) and decide the destination security stance (R-002). R-003 to R-005 can be settled in `design.md` and checked at G2.

### C-012 · Checked subagent transcript capture; hook fixed; username left in transcripts
- Date: 2026-11-29 · Phase: 2
- AI output: `scripts/hooks/save-transcript.sh` has a subagent branch (copies `<session>/subagents/*.jsonl`). It had never run, because the first session spawned no subagents.
- Caught by: run (the user asked whether the reviewer's work ends up in the session log; the hook was run by hand on this session while the G1 reviewer was active)
- Problem: (1) confirmed: the reviewer's transcript lands in `prompts/transcripts/2026-11-29_06f65b01-…_subagents/agent-….jsonl`, the JSONL is valid, `scrub --check` = 0. (2) The hook skipped `agent-*.meta.json`, which records agent type and model (`"agentType":"reviewer"`, `"model":"claude-opus-5-5"`). That is direct evidence that D-005's model pinning works. (3) A grep for the user's names found the **GitHub handle** (git remote and git user in the injected context) and the **local Unix username** (`ls -l` owner columns) still in the scrubbed transcripts, including the one committed in `0aa1b63`. The scrubber reports 0 because D-002 only targets email, account IDs, secrets and the home path. The email is confirmed absent: 0 matches in all transcripts and the prompt log.
- Action: (2) fixed: the hook now also copies `*.meta.json`; re-run gives `exit=0` with both files present. (3) raised with the user, who decided to **leave both as is** (the GitHub handle is public through the repo; the local username is low-risk). The scrubber is unchanged.
- Evidence: `ls prompts/transcripts/*_subagents/`; `grep -c` results in this session's transcript.

### C-013 · Triage of the G1 review (R-001–R-005)
- Date: 2026-11-29 · Phase: 2
- AI output: The G1 reviewer's findings R-001–R-005, verdict APPROVE WITH CHANGES.
- Caught by: reviewer (R-001–R-005). The main session checked the factual claims before triage.
- Checks run on the reviewer's claims:
  - R-001's quote is accurate: `deliverables.md:23` says "about 3h of build time, including tests and review".
  - R-005's data is accurate: `jq` on the USGS sample gives 20/20 features with `updated != time`, revised 12 min to ~19h after first publication. Overstated: a revision doesn't necessarily change the magnitude.
  - R-002's "contradicts P2 §4" is overstated: that line is about secrets kept out of the *repo*. User-entered webhooks live in the DB. The credential-exposure point (plain text in the admin) still stands.
- Triage (the main session proposed; the user approved all calls on 2026-11-29):
  - R-001 **accepted**. A G3 line was added to the estimate, tests are written with each feature, the three cut lists are merged, and a real time-saving cut is taken now: **one destination per alert** (a user who wants both channels creates two alerts, so no user-facing loss). "Drop the USGS adapter" is the last item in the cut order.
  - R-002 **accepted**. Slack webhook host allowlist (`hooks.slack.com`; localhost only in dev, for the mock), email limited to the company domain, webhook URLs masked in the admin and in stored errors. P2 §4 wording clarified.
  - R-003 **accepted as design input**. Each category gets a normalised severity scale that every source maps onto; a category with no rule sends nothing (fail closed), and the admin sees a warning.
  - R-004 **accepted as design input**. A small source-settings model kept in sync with the code registry; relevance skips inactive users and alerts.
  - R-005 **accepted, moved into Tier 0**. On upsert, if the severity fields change, the importance check runs again; unique (alert, event) still prevents duplicates. It sits in the cut order just before the adapter.
- Budget after triage: 3h15m + G3 ~25m + R-002 ~15m + R-005 ~15m − single destination ~15m ≈ **3h55m**, against 3h build + 0.5h buffer + ~20m saved in phases 0–2. Roughly even; the merged cut order recovers ~45m.
- Action: P2 (A9, §4), P3 (§4 Tier 0, cut order, design inputs), D-019 (amends D-013/A9, D-015, D-018).
- Evidence: `jq` outputs and `grep` in this session's transcript; R-001–R-005 above.

### C-014 · Checked the Django and OpenSpec facts before design; found OpenSpec telemetry
- Date: 2026-11-29 · Phase: 3
- AI output: D-016's "to verify" items (that Django's test runner captures mail in memory; current versions on Python 3.12), and the plan to run `openspec init`.
- Caught by: run, `--help`, and reading the library source
- Problem / results:
  - confirmed: `uv run --python 3.12 --with django --with pytest-django` gives Python 3.12.11, **Django 6.1.3**, pytest-django 4.14.0. `django.test.utils.setup_test_environment` sets `settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"`. pytest-django has a `mailoutbox` fixture: the first lookup in `pytest_django.fixtures` found nothing, and it turned out to be defined in `pytest_django.plugin`. That first wrong lookup would have been a false negative.
  - confirmed: `openspec init --help` has `--tools <all|none|ids>`. A dry run in a scratch repo showed that `--tools none` creates only `openspec/config.yaml` (schema `spec-driven`), `specs/` and `changes/archive/`. The schema templates are `proposal.md`, `design.md`, `spec.md`, `tasks.md` (`openspec schema which spec-driven`).
  - **new finding:** OpenSpec prints "collects anonymous usage stats. Opt out: OPENSPEC_TELEMETRY=0". The scratch dry run ran before this was known, so it may have sent anonymous usage data (no project content). All later OpenSpec runs use `OPENSPEC_TELEMETRY=0`.
- Action: accepted (versions pinned in design: Django 6.1.x, pytest-django 4.14.x, Python 3.12). `openspec init --tools none` run in the repo with telemetry off (D-020).
- Evidence: command outputs in this session's transcript.

### C-015 · Main-session check of the planner's OpenSpec draft: claims verified, three defects fixed
- Date: 2026-11-29 · Phase: 3
- AI output: The `planner` drafted `openspec/changes/add-world-alert-mvp/` (proposal, design, 5 spec deltas with 36 requirements and 69 scenarios, tasks), reported `validate --strict` passing, listed 17 gaps it had filled, and named two Django claims it had not verified.
- Caught by: self (main session read `design.md` and `tasks.md` in full, grepped the specs) + run
- Checks that confirmed the planner:
  - `openspec validate add-world-alert-mvp --strict` → `Change 'add-world-alert-mvp' is valid`, exit 0 (re-run by the main session); scenario counts per spec match the report (15/15/19/9/11).
  - USGS facts: `jq` on the evidence file: `us6000ue3p` M6.7 is the only feature ≥ 6.0; `us6000ue4w` is M5.5; `alert` is null ×14, green ×6.
  - Planner's unverified Django claims, run against Django 6.1.3: a logged-in non-staff user gets `GET /admin/` → `302 /admin/login/?next=/admin/`; `LogoutView` gives `GET` → 405, `POST` → 200. Both claims hold.
- Defects found and fixed in the change (validate re-run: valid):
  1. **SSRF hole in the default config** (gap 8 in the planner's report): the local-insecure flag accepted `http://127.0.0.1`/`localhost` *without* the host being on the allowlist, and defaulted to on whenever DEBUG is on, with DEBUG defaulting to on. With default settings any user could aim a "Slack" alert at local services (e.g. `http://localhost:6379/`). Fixed: the allowlist applies in every configuration; the flag only allows `http` for a loopback host that is also allowlisted; the flag defaults to off regardless of DEBUG and is enabled only by the demo and tests. Added the scenario "Default settings reject loopback".
  2. **Stale notifications on reactivation** (gap 6, which the planner flagged as a judgement call): notifications of inactive alerts stayed `pending` and would be sent late when the alert was reactivated. Fixed: a new terminal status `skipped`; scenario "Reactivation does not send stale notifications". The main session decided this as a minor call: stale alerts are worse than missed ones.
  3. **Demo flushing the configured DB, and doing it inside pytest** (gap 5 and the planner's own concern): fixed by moving the logic into `run_demo()` (never flushes), which the E2E test calls directly. `manage.py demo` refuses a non-empty DB without `--reset`, and `scripts/demo.sh` uses a throwaway DB.
- Gaps accepted as filled by the planner: 1–4, 7, 9–17. Gap 8's other hardening (no redirects, no userinfo, timeout) is kept: each is a few lines.
- Open for G2: the spec is dense (69+ scenarios against the ~3h55m estimate); the reviewer should judge whether the task breakdown is realistic.
- Evidence: commands and outputs in this session's transcript; diff of `openspec/changes/add-world-alert-mvp/` against the planner's version (G2 commit).

### R-006 · G2 · Concurrent dispatch runs can send the same notification twice
- Date: 2026-11-29
- Severity: major
- Where: `design.md` §3 entry-point table (CLI `ingest --loop N` and admin "ingest now" both call `dispatch()`), §7 dispatch pseudocode and "Transactions" bullet; §2 goal "Exactly-once notification records"
- Finding: dispatch reads every `pending` row and sends it, with no claim or lock. The design itself gives two entry points that run `dispatch()`: the `--loop` process and the synchronous admin action (or two admins clicking it). If they overlap, both read the same `pending` notification and both send it, so the user gets a duplicate email or Slack post, and there are two `DeliveryAttempt`s with the same `attempt_no` (nothing makes that unique). The unique (alert, event) constraint protects the *record*, not the *delivery*. A6 was put in scope for exactly this reason ("polling makes duplicate sends certain otherwise"). §7 only discusses the crash case. `select_for_update` is no help: the SQLite backend ignores it (`DatabaseFeatures.has_select_for_update` = `False` in Django 6.1.3). Related: with the default deferred transactions, `transaction.atomic()` blocks in two processes can fail straight away with "database is locked" when a read turns into a write.
- Evidence: `uv run --no-project --python 3.12 --with django==6.1.3` → `sqlite has_select_for_update: False`; `transaction_mode` is present in `django/db/backends/sqlite3/base.py`.
- Suggested fix: claim each row before sending with a conditional update, e.g. `Notification.objects.filter(pk=n.pk, status="pending", attempts=n.attempts).update(attempts=F("attempts")+1)`, and send only if it returns 1. Accept and document that a crash after the claim loses that attempt (at-most-once per attempt). Add a scenario: "two dispatch calls over the same pending row → one send". Set SQLite `OPTIONS={"transaction_mode": "IMMEDIATE", "timeout": 20}`.
- Triage: accepted → C-016

### R-007 · G2 · The source error-isolation boundary is wrong for generator sources, and contradicts the spec on `last_run_at`
- Date: 2026-11-29
- Severity: major
- Where: `design.md` §7 `ingest()` pseudocode lines "try: items = source.fetch() / except …: continue / for item in items: …"; `specs/event-ingestion` "Source failure isolation"; `design.md` §6 `fetch() -> Iterable[NormalisedEvent]`
- Finding: (1) `fetch()` is typed `Iterable`, so a natural adapter is a generator (`yield` per feature). A generator call raises nothing, and errors only surface during `for item in items`, which is *outside* the `try`. A malformed fixture item, a mapping `KeyError` or a live-USGS network or parse error would then abort the whole `ingest()`, other sources included, and kill the `--loop` process on a transient USGS outage. The design doesn't say whether `--loop` survives exceptions at all. (2) On failure the pseudocode `continue`s before `setting.last_run_at = now`, but the spec scenario "One source raises" requires "its last run time is updated". As written, a coder following the design fails the spec. (3) `ingest(sources=...)` with an explicit list bypasses the `enabled` check ("sources or enabled registered sources"), so the admin "ingest now" on a disabled source ingests it. That contradicts "Ingest SHALL skip disabled sources".
- Evidence: scratch run: calling a generator that raises at its first `next()` → "generator call raised nothing; error would surface during iteration". Spec `event-ingestion/spec.md:84` against `design.md` §7 line "except Exception as e: setting.last_error = …; continue".
- Suggested fix: wrap fetch plus iteration per source (or `items = list(source.fetch())` inside the `try`); set `last_run_at` in a `finally`; make `--loop` catch and log per-iteration exceptions; filter explicit sources by `enabled` too, or state that "ingest now" overrides it. Add a scenario with a source that raises mid-iteration.
- Triage: accepted → C-016

### R-008 · G2 · A plain `is_staff` admin sees an empty admin; the "Staff user allowed" scenario fails as written
- Date: 2026-11-29
- Severity: minor
- Where: `design.md` §4 (`User`: `is_staff` = admin role), §9 "Access"; `tasks.md` 1.4 ("`admin` (staff)"); `specs/admin-console` "Staff user allowed"
- Finding: `AdminSite.has_permission` only checks `is_active and is_staff`, but the index and every changelist also need model permissions (`has_module_perms`, `has_view_permission`). A staff user with no permissions gets a 200 with "You don't have permission to view or edit anything" and a 403 on the changelists. The spec expects the index to list all seven models, and the seed creates `admin` only as "staff". Either the seed makes a superuser (and the design should say "admin = superuser"), or a group with explicit permissions is needed. The design doesn't say which.
- Evidence: scratch Django 6.1.3 project: `staff 200 Users link: False | no-perm msg: True | user list: 403`; `su 200 Users link: True | … | user list: 200`.
- Suggested fix: define admin = `is_staff` + `is_superuser` in A13/design §4 (simplest for one internal role), seed accordingly, and keep the non-staff denial test.
- Triage: accepted → C-016

### R-009 · G2 · Masking coverage relies on `__str__`, which the design doesn't specify
- Date: 2026-11-29
- Severity: minor
- Where: `design.md` §8 "Masking" row, §9 admin table; `specs/admin-console` "Masked destinations in the admin" (only the alert *list* is tested)
- Finding: the Django admin renders related objects with `str(obj)`: the `alert` FK on the read-only Notification detail page, the `notification` FK on DeliveryAttempt, the delete-confirmation pages (deleting a user lists cascaded alerts), and the `LogEntry.object_repr` written on every admin change or action, shown in "Recent actions". If `Alert.__str__` (or `Notification.__str__`) includes `destination`, which is a natural default, the raw webhook URL leaks on exactly the pages the requirement says are masked, and is also persisted in `django_admin_log`. Neither the design nor the tasks pin `__str__`, and the only scenario checks the alert changelist.
- Evidence: `grep -n '__str__' openspec/changes/add-world-alert-mvp/**` → no matches; requirement text: "including alert, notification and delivery-attempt lists and detail pages".
- Suggested fix: specify `Alert.__str__` = `f"{user} · {category} · {channel} · {masked}"` (or no destination at all), keep `destination` out of `search_fields` and all admin `fields`, and extend the scenario to the Notification and DeliveryAttempt detail pages plus the admin log after a deactivate action.
- Triage: accepted → C-016

### R-010 · G2 · "Opener without redirect handling" is not what `urllib.request.build_opener()` gives
- Date: 2026-11-29
- Severity: minor
- Where: `design.md` §6 Slack row ("opener without redirect handling"), §8 "Redirects"
- Finding: `build_opener()` always installs `HTTPRedirectHandler`, unless a subclass of it is passed in. A coder who reads "opener without redirect handling" and calls `build_opener()` (or `urlopen`) gets redirects followed, which is the SSRF bypass the row is meant to close. The redirect scenario would catch it, but only if the mock really redirects to a second listener and the test checks that listener got nothing.
- Evidence: scratch run: `build_opener() handlers: [... 'HTTPRedirectHandler', ...]`.
- Suggested fix: state the mechanism: `build_opener(NoRedirect)`, where `class NoRedirect(HTTPRedirectHandler): def redirect_request(self, *a, **k): return None` (the 3xx then raises `HTTPError` → failed attempt). The redirect test uses a second mock and asserts it received 0 requests.
- Triage: accepted → C-016

### R-011 · G2 · Demo/E2E and seeded-rule testability gaps
- Date: 2026-11-29
- Severity: minor
- Where: `design.md` §11 Demo ("The command enables the local-insecure setting … for its own process only"), E2E row; `tasks.md` 1.3, 7.1, 7.2; §5 "Each fixture file contains at least one item per severity level"
- Finding: (1) The settings override lives in the `demo` *wrapper*, but the E2E test calls `run_demo()` directly. Dispatch re-validates destinations (§8), so without the override every Slack notification to the mock becomes a failed "invalid destination" attempt, and the asserted mock payload count fails. Tasks 7.2 doesn't mention the override. (2) Task 1.3 has the data migration call `seed_default_rules()`. If that helper imports `alerts.models` directly instead of taking `apps.get_model(...)`, the migration breaks as soon as the model changes. (3) Any test that uses `transactional_db` (or `TransactionTestCase`) flushes the tables afterwards, deleting the migration-seeded rules for later tests in the same session, so the matching tests turn order-dependent. (4) The recorded USGS file has no severity-4 event (max M6.7), so the "at least one item per severity level" statement is false for it, and the 7.0 case in the "USGS magnitude" scenario needs a synthetic feature.
- Evidence: `jq` over the evidence file: max mag 6.7, 1 feature ≥ 6.0; design §8 "Validation runs … again in dispatch before each send".
- Suggested fix: apply the override inside `run_demo()` (`override_settings` context, parameterised by the mock port) or as a required fixture named in 7.2; make it `seed_default_rules(ImportanceRule=None)` with the migration passing the historical model; add a rules fixture in `conftest.py` instead of relying on migration state; reword §5 to cover the three JSON fixtures only.
- Triage: accepted → C-016 (the flush/re-seed parts later made moot by S4, C-017)

### R-012 · G2 · The cut order misses downstream dependencies, and README work is in the build budget
- Date: 2026-11-29
- Severity: minor
- Where: `design.md` §13; `tasks.md` 3.4, 6.5, 7.1–7.3
- Finding: §13 maps each cut to one or two tasks, but several cuts also break other tasks. Cut 6 (revision re-evaluation) and cut 7 (USGS adapter) break demo step 6 and the E2E assertion "step 6 reports 2 new notifications" (7.1/7.2). Cut 7 also breaks the "Ingest now on fixtures" scenario (6.5, it uses `usgs`) and the `usgs-revised.geojson` revision tests in 3.4. Cut 2 (retry) changes the "Three failures" and "Recovery" scenarios but also the meaning of `pending` after a failure, which 4.4 must then set to `failed`. If a cut is applied under time pressure, these hidden edits cost the very minutes it was meant to save. Separately, task 7.3 (README, "verify each README command … from a clean checkout") is phase-5 work (M5/P7) and the submission check, now counted inside the zero-margin build estimate (≈3h55m against ~3h50m, C-013). Tasks sum: 25+30+45+45+20+20+25 = 210m + G3 25m.
- Evidence: `tasks.md` 7.2 text; `admin-console/spec.md:71`; C-013 budget line.
- Suggested fix: extend the §13 "Tasks affected" column (6 → 3.4, 7.1 step 6, 7.2; 7 → 2.3, 2.4, 3.4, 6.5, 7.1, 7.2). Make demo step 6 conditional, or re-base the revision demo on a fixture source. Move the README out of the build to phase 5 (keep only a stub in 7.3).
- Triage: accepted → C-016

### R-013 · G2 · Deleting an alert or user silently erases the admin delivery log
- Date: 2026-11-29
- Severity: minor
- Where: `design.md` §4 (`Notification.alert` FK, `DeliveryAttempt.notification` FK, no `on_delete` stated); §10 user delete; D-011 ("the delivery log with failures")
- Finding: `on_delete` isn't specified anywhere. The default choice, `CASCADE`, means a user deleting their alert (task 5.3) also deletes its notifications and every `DeliveryAttempt`, so the failure history the admin is meant to observe disappears, and users can wipe it themselves. `PROTECT` would instead make delete fail for any alert that has ever been notified.
- Evidence: `grep -n on_delete openspec/changes/add-world-alert-mvp/**` → no matches.
- Suggested fix: decide explicitly. The cheapest consistent option: the user "delete" deactivates the alert (soft delete, hidden from the user list), and FKs use `PROTECT`. Or accept `CASCADE` and record it in §12 Risks.
- Triage: accepted → C-016 as a soft delete; then simplified to "no delete, on/off toggle" (S1, C-017), with the concern still met

### R-014 · G2 · The category subscription is hard-wired in `evaluate()`, outside the stage list; importance has no seam
- Date: 2026-11-29
- Severity: later
- Where: `design.md` §7 `alerts = Alert.objects.filter(category=event.category)  # candidate set`; §7 "L7 swaps the importance function"; proposal "the MVP stage is 'active alerts of active users for the category'"
- Finding: the D-009 addendum says "Don't wire 'category → subscribers' straight into the matching code". The design does exactly that for the candidate set, and only `active_alerts_of_active_users` is a stage. The proposal says the stage includes the category, so the two documents disagree. It works for L2 (filters narrow the set further). But a later "all categories" or multi-category alert would need a core edit, and "L7 swaps the importance function" has no named function to swap (importance is inline).
- Evidence: quoted lines above; D-009 addendum, last bullet.
- Suggested fix: start from `Alert.objects.all()` and make `category_subscription` the first stage; extract `is_important(event) -> bool` as a module-level function. A few lines, no new tests needed beyond the existing ones.
- Triage: accepted now (costs nothing) → C-016

**G2 verdict: APPROVE WITH CHANGES.** The design matches D-009–D-022, the channel and source seams are real, and the SSRF, `skipped` and demo fixes from C-015 are correct. Fix R-006 (duplicate sends under concurrent dispatch) and R-007 (error-isolation boundary, and its contradiction with the spec) in `design.md`/specs before coding. R-008 to R-013 are cheap clarifications for the design and tasks. R-014 is optional.

### C-016 · Triage of the G2 review (R-006–R-014)
- Date: 2026-11-29 · Phase: 3
- AI output: The G2 reviewer's findings R-006–R-014, verdict APPROVE WITH CHANGES.
- Caught by: reviewer. The main session reproduced the runnable claims before triage (Django 6.1.3, scratch project):
  - R-006: `connection.features.has_select_for_update` → `False` on SQLite; `transaction_mode` is accepted by the sqlite3 backend (`transaction_modes = frozenset(["DEFERRED", "EXCLUSIVE", "IMMEDIATE"])` in its source). My first check of this, via `get_connection_params()`, printed `n/a`: the wrong place to look, and a false negative, like the `mailoutbox` lookup in C-014.
  - R-007: a generator that raises after yielding is not caught by a `try` around the call; the error comes during iteration (stdlib run).
  - R-008: a staff-only user gets `GET /admin/auth/user/` → 403; a superuser gets 200.
  - R-010: `build_opener()` includes an `HTTPRedirectHandler`; `build_opener(NoRedirect)` replaces it.
  - The reviewer's count of 71 scenarios (not 69) is right: C-015 quoted the planner's count from before the main session added 2 scenarios.
- Triage (proposed by the main session; the user approved all calls on 2026-11-29): all 9 accepted.
  - R-006: claim with a conditional `UPDATE pending → sending`, plus SQLite `IMMEDIATE`. A crashed mid-send leaves `sending` (at-most-once), visible in the admin.
  - R-007: the try covers fetch and iteration, `last_run_at` is always set, disabled sources are skipped even when passed explicitly.
  - R-008: the seeded admin is a superuser.
  - R-009: `__str__` never contains the destination, plus a related-object scenario.
  - R-010: the `NoRedirect` handler is named in the design.
  - R-011: the demo function applies its own Slack override, historical model in the data migration, a `default_rules` fixture, a synthetic M ≥ 7 test.
  - R-012: cut dependencies documented, README stub only (the full README moves to phase 5).
  - R-013: a soft delete (simplified in C-017).
  - R-014: the category filter is a relevance stage; importance is a replaceable function.
- Action: `design.md`, 5 spec files, `tasks.md` and `proposal.md` updated; `openspec validate --strict` valid (76 scenarios).
- Evidence: verification outputs in this session's transcript.

### C-017 · User-requested simplification pass: seven planned complications removed
- Date: 2026-11-29 · Phase: 3
- AI output: The G2-triaged change. Several complications came from review rounds, including the main session's own fixes (C-015).
- Caught by: human. After G2 triage, the user asked for a check of "anything that adds extra complexity that is not required by the first level of functionality … or any places where a simplification wouldn't cost functionality but would make the process faster".
- Problem: Each review fix was locally sensible, but together they had grown the build. Found:
  - S1: a soft delete (`deleted_at`, filters in 4 places) where an on/off toggle does the same job
  - S2: the local-insecure flag had become redundant after C-015's own fix, since the allowlist alone decides
  - S3: custom admin activate/deactivate actions where Django's built-in editable fields suffice
  - S4: demo `--reset`/flush/re-seed logic (the main session's own C-015 fix) where a throwaway DB per run removes the need
  - S5: re-validation before every send, defending a case that only arises when an operator narrows the allowlist
  - S6: an `ingest --no-dispatch` flag with no user-facing purpose
  - S7: rule add/delete in the admin, which only creates the "missing rule" state
- Kept, with reasons stated to the user: the dispatch claim (R-006), `skipped`, Slack hardening, the email domain check, masking, revision re-evaluation, the USGS adapter, the live flag (the user's compromise, D-015), "ingest now".
- Action: applied all seven (user approved). S1 and S3 partly reverse accepted G2 fixes (R-013's soft delete, the action-based toggles); the concerns behind them are still met (nothing is ever hard-deleted, and the delivery chain uses `PROTECT`). Recorded as D-023. `openspec validate --strict` valid.
- Self-correction: the main session had claimed the pass would remove "about 8 spec scenarios"; the real count went 76 → 75, because most edits replaced scenarios rather than removing them, and S7 added one. The estimated time saving (~40m) comes from less code and fewer code paths per feature, not from fewer scenarios. Like every estimate here, it is unverified until the build.
- Evidence: the leftover grep shows only the intended explanatory notes; validate output and scenario counts in this session's transcript.

### C-018 · The pre-commit scrubber blocked the G2 commit on test placeholders; allowlist narrowed to reserved domains
- Date: 2026-11-29 · Phase: 3
- AI output: `scripts/scrub.py` (D-002), in its first contact with spec files that contain deliberate fake test values.
- Caught by: run (the pre-commit hook blocked the G2 commit: `scrub: 12 item(s) found`)
- Problem: All 12 were test values in the specs and the design's security table: look-alike emails (`ana@sub.example.com`, an `example.com` look-alike under the real TLD `.evil.io`, and an address on `gmail.com`), the userinfo trick `hooks.slack.com@evil.example`, and the placeholder `https://hooks.slack.com/services/T000/B000/XXXXabcd`. `--fix` would have redacted them and broken the scenarios. The user chose to teach the scrubber about placeholders rather than rewrite the specs.
- Action: fixed.
  - The email allowlist now covers the domains reserved for documentation and tests (RFC 2606 / RFC 6761): `example.com/.net/.org` with subdomains, and the TLDs `.example`, `.test`, `.invalid`.
  - Slack webhooks with all-zero ids (`T0…/B0…`) are treated as placeholders.
  - **Deliberately not allowlisted:** `gmail.com` and other real provider domains. The user's own address is on a real provider domain, so allowing it would defeat the guard. The two test values on real domains were changed to reserved look-alikes with the same test meaning: the `gmail.com` address → `ana@other.example`, the `.evil.io` look-alike → `ana@example.com.evil.example`. (Even this entry first quoted the old addresses verbatim, and the pre-commit hook blocked the G2 commit a second time. Reworded instead of allowlisted: the guard worked as intended.) This is a small deviation from "only teach the scrubber", reported to the user.
- Evidence: a scratch fixture with 4 must-flag lines (a real-domain email, a look-alike on a real TLD, a real-format Slack webhook, a near-placeholder `T000X`) and 3 allowed lines → `scrub: 4 item(s) found`, exactly the 4 must-flag lines. `scrub.py --check openspec documents prompts` → 0; `openspec validate --strict` → valid.
