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

### C-019 · Build F1: checks re-run by the main session; `EMAIL_BACKEND` is pending deprecation in Django 6.1
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 1 (tasks 1.1–1.4) and its report. Also the design's "verified environment" (C-014), which checked that `mail.outbox` works but not Django 6.1's email settings.
- Caught by: run. The coder's test run printed `RemovedInDjango2028Warning: The EMAIL_BACKEND setting is deprecated. Migrate to MAILERS before Django 2028.` The main session confirmed this in the installed source (`django/conf/__init__.py:56`; `RemovedInDjango2028Warning` subclasses `PendingDeprecationWarning`, `django/utils/deprecation.py:27`).
- Problem: design §6/§11 assume `EMAIL_BACKEND`. It still works in 6.1, so this is not a bug, but the pre-G2 check missed it.
- Action: kept `EMAIL_BACKEND` (it is a pending deprecation, and switching to `MAILERS` would change the design for no MVP gain). Migrating to `MAILERS` goes on the level-ups list. Other coder deviations accepted as minor:
  - seed passwords come from `WORLD_ALERT_SEED_{ADMIN,USER}_PASSWORD`, with obvious dev defaults
  - `DJANGO_ALLOWED_HOSTS` was added
  - other `EMAIL_*` settings are set only when they are present in the env
  - `ImportanceRule.updated_by` uses `SET_NULL` (the design says only "FK User, null")
- Evidence: the main session re-ran the checks: `manage.py check` → `System check identified no issues (0 silenced).`; `makemigrations --check --dry-run` → `No changes detected`; `pytest -q` → `11 passed, 1 warning`. Also read `alerts/models.py` against design §4: fields, `PROTECT` FKs, unique constraints, indexes and destination-free `__str__` all match.

### C-020 · Build F2: the coder's hand-back was empty; the work was verified from the files instead
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 2 (tasks 2.1–2.4). Its final report was the single word `placeholder`: no Done/Evidence/Deviations sections (6 tool calls, 73s).
- Caught by: self (main session). A report without evidence is not evidence, so nothing in it was relied on.
- Check: the main session verified the work directly:
  - `pytest -q` → `53 passed, 1 warning` (42 new tests, 23 test functions plus parametrised boundary cases)
  - `cmp` shows `alerts/fixtures/usgs-4.5_day.geojson` is byte-identical to `documents/planning/evidence/usgs-4.5_day-2026-11-29.geojson`, so it was copied, not fabricated
  - read `alerts/sources/{base,registry,fixture,usgs}.py` against design §5/§6: all four mappings, the half-open boundaries and unknown → MINOR with a log line match
  - each fixture covers all 4 levels (news routine…breaking; markets 1.9/−2.0/5.0/−10.0; disasters green…red)
  - `usgs-revised.geojson` changes only `mag` (5.5 → 6.1), `updated` and `title` of `us6000ue4w`, and keeps `time`
  - the live-fetch tests stub `urllib.request.urlopen` (a default run fails the test if it is called)
  - `conftest.py` has the registry-restoring fixture
- Action: group 2 accepted with no changes. For later groups, the coder prompt restates that the final report must include the report sections.

### C-021 · Build F3: an explicit source list skipped the SourceSetting sync for the other registered sources
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 3 (tasks 3.1–3.5), `alerts/pipeline.py`. The report disclosed it: "`ingest` creates the `SourceSetting` row for each source it is handed, not only for registered ones."
- Caught by: self (main session, reading `pipeline.py` against design §4 "Rows created for every registered key at the start of `ingest()`" and §7 "sync SourceSetting rows for registered keys").
- Problem: with an explicit list (the admin "ingest now" path, `ingest([src])`), the other registered sources got no `SourceSetting` row, so on a fresh DB they would not appear in the admin source list.
- Action: fixed in the main session. `ingest()` now runs `get_or_create` for every registered key before the loop. Added the test `test_explicit_list_still_syncs_every_registered_setting`. Accepted as-is:
  - the new `alerts/masking.py` (`mask_url`/`mask_urls`/`mask_in_text`)
  - `IngestReport.updated` counts any stored-field change
- Noted for G3, not fixed: two concurrent ingests that create the same new event would make the second one hit `IntegrityError` inside `_upsert`. That aborts the rest of that source's run until the next poll. No duplicates and no data loss; the next poll picks it up.
- Evidence:
  - `pytest -q` → `83 passed, 1 warning`
  - real command on a throwaway DB (`WORLD_ALERT_DB=<scratch> manage.py migrate && manage.py ingest --once`): `events created=32 updated=0 notifications=0 skipped=-`; second run: `events created=0 updated=0 notifications=0 skipped=-` (idempotent)
  - 7 events at severity ≥ 3: 2 per fixture source, plus `usgs us6000ue3p` as the only USGS one, as design §5 expects

### C-022 · Build F4: subject-format drift fixed; a stale-cache concern checked and dismissed; the main session's own manual run hit real Slack
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 4 (tasks 4.1–4.7: channels, registry, `alerts/dispatch.py`, retry, dummy channel). Also the main session's own manual verification run.
- Caught by: self (reading the code against design §4/§7/§8) and run (a manual end-to-end run on a scratch DB).
- Findings:
  1. **Subject format drift.** The code built `"[World Alert] SEVERE Disasters: <title>"`; design §4 says `"[World Alert] SEVERE · disasters: <title>"`. No spec scenario pins it, so the tests didn't catch it. Fixed in `alerts/channels/base.py`. `test_message_content` now asserts the exact design format (it failed first, as expected, then passed).
  2. **Possible stale alert/user cache, dismissed.** `dispatch()` reads `n.alert.active` and `n.alert.user.is_active` after `refresh_from_db()` on a row that was fetched with `select_related`. If the cache survived, a deactivation between the query and the claim would be missed. Checked in the Django 6.1.3 source (`db/models/base.py:796–801`): `refresh_from_db()` deletes a cached FK when the fresh instance doesn't carry it, so the alert and the user are re-read. No change needed.
  3. **The main session's mistake: a real outbound request.** For the manual run, the main session created a Slack alert with the spec placeholder `https://hooks.slack.com/services/T000/B000/XXXXabcd` and ran `ingest --once` without the mock. That made 2 real POSTs to Slack (`slack returned HTTP 404`). The payload was only fixture news text, with no user data. It still breaks the "runs offline" rule (CLAUDE.md). Rule for the rest of the build: manual runs use the local mock or email only. This is also the reason for `scripts/demo.sh`, which uses the mock.
- Also observed: the empty-looking `Subject:` in console output is RFC 5322 header folding (the subject continues on the next line), not a bug.
- Accepted coder deviations:
  - the test-only `dispatch(notifications=...)` argument
  - the `DispatchReport` field names
  - the second output line, `delivery sent=… failed=… retry=… skipped=…`
  - the 4.7 form scenario deferred to 5.2
- Evidence:
  - `pytest -q` → `141 passed, 1 warning`
  - manual run (scratch DB, seed, 1 email alert on disasters, 1 Slack alert on news): `events created=32 updated=0 notifications=5 skipped=-` / `delivery sent=3 failed=0 retry=2 skipped=0`
  - 3 console emails to `ana@example.com`: the M6.7 Yelizovo quake and the disasters fixtures `dis-003` and `dis-004`
  - both Slack rows are back to `pending` with the attempt error `slack returned HTTP 404`, which contains no destination

### C-023 · Build F5: second empty coder hand-back; the user UI was verified from files and a real render
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 5 (tasks 5.1–5.3). Its final report was again the single word `placeholder`, even though the prompt said explicitly "Don't end on a placeholder" (after C-020). Pattern: 2 of 5 coder runs so far (groups 2 and 5) returned no report, and both were the short runs (4–6 tool calls). The prompt fix from C-020 did not work. For the remaining groups the main session treats every coder report as unverified anyway and checks from the files.
- Caught by: self.
- Check (main session):
  - `pytest -q` → `156 passed, 1 warning` (15 new tests in `tests/test_ui.py`)
  - read `alerts/views.py`, `alerts/forms.py`, `worldalert/urls.py` and the templates against design §10 and `specs/alert-management`:
    - the owner is set from `request.user` (the forged-owner test exists)
    - channel choices are built from the registry in `__init__` (the dummy-channel form test completes the second 4.7 scenario)
    - the channel validates the destination in `clean()`
    - the toggle is `@require_POST` + `login_required`, `get_object_or_404(..., user=request.user)`, and has a CSRF test
    - logout is a POST form in `base.html`
  - a real render of `/alerts/` on the scratch DB from C-022 (as `ana`) → 200. Rows: `News · Slack · hooks.slack.com/…abcd · On` and `Disasters · Email · a***@example.com · On`. The raw webhook path is not in the HTML.
- Action: group 5 accepted with no changes.

### C-024 · Build F6 verified; redundant mail setting removed from a test; coder definition hardened against empty hand-backs
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 6 (tasks 6.1–6.6, `alerts/admin.py`, 19 tests in `tests/test_admin.py`). Its report was complete this time.
- Caught by: self (code read and a real render); human (the agent-definition change).
- Findings and actions:
  1. `test_ingest_now_dispatches_notifications` set `settings.EMAIL_BACKEND` to locmem by hand. pytest-django already does that, and the extra setting raised 2 more `RemovedInDjango2028Warning`s (C-019). Replaced it with the `mailoutbox` fixture and added an assertion that the outbox count equals the number of `sent` notifications. The suite now shows 1 warning again.
  2. `admin.py` checked against design §9: destinations appear only through `channel.mask()`, there is no raw `destination` column, form field or search field, and the read-only models deny add/change/delete. No change needed.
  3. **Empty coder hand-backs (C-020, C-023).** After the second one, the user asked for the agent definition to be updated. Most likely cause (not verified): only the subagent's last message is handed back, and the coder ended on a stub after doing its work. Added to `.claude/agents/coder.md` → "Report format":
     - only the last message reaches the main session
     - the report must be the final message, with no tool calls after it
     - no stubs or pointers in place of the report
     - a full report even when the work is unfinished
  
  The main session still verifies every group from the files, whatever the report says.
  At the user's request (2026-11-29), the same rule was added to `.claude/agents/reviewer.md` (Output: the verdict reply is the final message, and the R-### log entries don't replace it) and to `.claude/agents/planner.md` (Output).
- Evidence:
  - `pytest -q` → `175 passed, 1 warning`
  - real render on the C-022 scratch DB as the superuser: `/admin/`, the alert list and change page, the notification list and change page, the delivery attempts list and its failed filter, sources, rules, and the events list filtered to severity 3 all return `200`
  - the raw webhook path `services/T000` appears on none of these pages
  - the alert and notification pages show `hooks.slack.com/…abcd`

### C-025 · Build F7: a false claim in the coder's report; demo alerts now validated; test suite 16× faster
- Date: 2026-11-29 · Phase: 4
- AI output: coder group 7 (tasks 7.1–7.4: `alerts/demo.py`, `alerts/mock_webhook.py`, the `demo` command, `scripts/demo.sh`, the README stub, `tests/test_demo.py`). It was the first run after the coder definition fix (C-024), and its report came back in full.
- Caught by: self (reading the code against the report), run (`--durations`).
- Findings and actions:
  1. **A plausible but wrong claim.** The report said the demo's alerts "skip form validation … The send-time allowlist check does still apply". There is no send-time check: `grep validate` finds `validate_destination` only where it is defined in `channels/slack.py`, and not in `dispatch.py`. Re-validation before send was removed on purpose (D-023 S5). The risk was real: the demo created its alerts with `Alert.objects.create` and never ran the destination rules. Fixed: `run_demo()` now passes each destination through `get_channel(key).validate_destination()`, the same path as the user form, inside the loopback `override_settings`.
  2. **Slow suite.** It took 135–140s, and the G3 reviewer has to run it too. `pytest --durations=8` showed that the slowest tests create users and log in. That fits Django's deliberately slow PBKDF2 hasher. Added an autouse fixture in `tests/conftest.py` that uses `MD5PasswordHasher` in tests only, as the Django testing docs advise. `settings.py` is unchanged. Result: `179 passed, 1 warning in 8.69s` (was 140.90s).
- Accepted as-is:
  - `MockWebhook` moved into the app (`alerts/mock_webhook.py`): the demo needs it outside the tests, and it binds to 127.0.0.1 only
  - `django.test.override_settings` is used in non-test code: the documented way to scope the loopback allowlist to one run
  - the demo prints steps 1–5 (migrate is in `demo.sh`), where design §11 numbers them 1–6
- Evidence:
  - `env -i HOME=$HOME PATH=$PATH scripts/demo.sh` → `exit=0`. Output:
    - `alerts created: 6`
    - step 3: `events created=32 notifications=14 sent=14 failed=0`, with 7 important events (3 disasters incl. the M6.7 Yelizovo quake, 2 markets, 2 news) and `slack payloads received at mock: 7`
    - step 4: `events created=0 new notifications=0 sent=0`
    - step 5: `severity 2 -> 3; new notifications=2 sent=2` (email and slack), `slack payloads received at mock (total): 8`
  - `manage.py check` → `System check identified no issues (0 silenced).`
  - no real network: the mock is on 127.0.0.1 and email uses the console backend
- Build total: 15:08–15:45, ≈37m against the ≈3h15m estimate (D-023), no cuts applied. The estimate was very conservative. Most of the time went to verification, not to writing code.

### R-015 · G3 · `seed` creates a superuser with a publicly known password, even with `DEBUG=False`
- Date: 2026-11-29
- Severity: minor
- Where: `alerts/management/commands/seed.py:10-21`; `worldalert/settings.py` (`WORLD_ALERT_SEED_ADMIN_PASSWORD` default `dev-admin-change-me`); README stub "Setup" runs `seed` on the default DB
- Finding: the secret-key guard refuses production mode without `DJANGO_SECRET_KEY`, but nothing similar protects the seeded `admin` superuser. Its default password is committed in `settings.py` and `.env.example`, and `seed` runs fine with `DEBUG=False`.
- Evidence: on a scratch DB with `DJANGO_DEBUG=False DJANGO_SECRET_KEY=<long value>`: `manage.py migrate && manage.py seed` → `created admin`, then `authenticate(...)` for `admin` with the dev-default admin password → `True` _(value reworded by the main session so the scrubber passes, C-027)_. (With `DJANGO_DEBUG=False` and no key, `manage.py check` correctly raises `ImproperlyConfigured: Set DJANGO_SECRET_KEY when DJANGO_DEBUG is off.`)
- Suggested fix: in `seed`, raise `CommandError` when `not settings.DEBUG` and a seed password is still the default (same pattern as the secret-key guard). Two lines and one test.
- Triage: accepted → C-026 (seed refuses dev passwords when DEBUG is off)

### R-016 · G3 · The pre-commit scrubber will block the G3 commit on `.env.example`
- Date: 2026-11-29
- Severity: minor
- Where: `.env.example:25-26` (`WORLD_ALERT_SEED_ADMIN_PASSWORD=…`, `WORLD_ALERT_SEED_USER_PASSWORD=…`)
- Finding: `.env.example` is untracked and new. Once it is staged, `scripts/git-pre-commit.sh` → `scrub.py --check` flags both seed-password lines. The build commit will fail (same pattern as C-018). `--no-verify` needs the user's consent (CLAUDE.md).
- Evidence: `uv run python scripts/scrub.py --check alerts tests worldalert templates scripts .env.example` → `.env.example:25: assigned-secret x1` / `.env.example:26: assigned-secret x1`. Every other build path is clean.
- Suggested fix: leave the values empty in `.env.example` (settings already fall back to the dev defaults), or teach the scrubber about obvious `change-me` placeholders. Log the choice the way C-018 did.
- Triage: accepted → C-026 (values emptied; settings treat an empty value as unset). The wider scrubber problem the fix exposed is in C-026.

### R-017 · G3 · Slack sends follow `http(s)_proxy` env vars, so the "offline, loopback only" guarantee depends on the environment
- Date: 2026-11-29
- Severity: minor
- Where: `alerts/channels/slack.py:24` `_OPENER = urllib.request.build_opener(NoRedirect)`
- Finding: `build_opener()` always adds a `ProxyHandler()`, which reads proxy env vars. If `http_proxy` is set and `no_proxy` does not cover 127.0.0.1, the demo's and the tests' mock-webhook POSTs (fixture text plus the mock URL) go to the proxy instead of the loopback mock, so they leave the machine. The demo and tests then fail, or worse, succeed through a proxy. CLAUDE.md requires that demo and tests run offline. The design's SSRF analysis (§8) also assumes a direct connection to the allowlisted host.
- Evidence: `http_proxy=http://127.0.0.1:9 uv run pytest -q tests/test_channels.py -k posts_json` → fails with `ConnectionRefusedError: [Errno 111] Connection refused`: the request went to the (dead, local) proxy port, not to the mock. No proxy is set in this environment (`env | grep -i _proxy` is empty), which is why the suite passes here.
- Suggested fix: `build_opener(NoRedirect, urllib.request.ProxyHandler({}))`, at least for loopback destinations, or bypass the proxy always and document that a proxy is a level-up. Add a test that sets `http_proxy` and still reaches the mock.
- Triage: accepted, modified → C-026 (proxy bypass for loopback only; real Slack hosts keep proxy support)

### R-018 · G3 · Duplicate alerts are allowed, so one destination gets the same event several times
- Date: 2026-11-29
- Severity: minor
- Where: `alerts/models.py:64-75` (no constraint on `Alert`); `alerts/forms.py` `AlertForm.clean()`; `alerts/views.py:28-37`
- Finding: A6 aims for "at most one notification per (alert, event)" so that users don't get duplicate sends. But a double-submitted create form (or two identical entries) creates two identical alerts (same user, category, channel, destination). Each gets its own `Notification`, so the same inbox or Slack channel gets the event twice. No spec scenario covers this; the dedup guarantee only holds per alert row.
- Evidence: there is no `UniqueConstraint` on `Alert` and no duplicate check in `AlertForm.clean()`/`alert_list` (code read). The POST-redirect pattern lowers the risk but does not prevent it.
- Suggested fix: in `AlertForm.clean()`, reject an existing (user, category, channel, normalised destination) alert (the form needs the user passed in), plus one UI test. A DB constraint would need a migration; the form check is enough at MVP scale. Or explicitly accept it as a known limitation in the README.
- Triage: accepted → C-026 (duplicate check in the form)

### R-019 · G3 · Design §11 "Python logging at INFO for each run" is not implemented
- Date: 2026-11-29
- Severity: minor
- Where: design.md §11 "Observability"; `alerts/pipeline.py`, `alerts/dispatch.py`; no `LOGGING` in `worldalert/settings.py`
- Finding: the only log calls are `log.warning` for failures (4 sites). No run-level INFO line exists, and no `LOGGING` config would show INFO anyway. The admin "ingest now" path therefore leaves no run trace outside the request. This is small spec-vs-code drift. Masking is fine: both warning sites log already-masked text.
- Evidence: `grep -rn "log\.\(info\|warning\|error\)\|LOGGING" alerts worldalert` → only the 4 `log.warning` lines (`dispatch.py:81`, `pipeline.py:120`, `fixture.py:27,109`).
- Suggested fix: `log.info` the `IngestReport`/`DispatchReport` at the end of `ingest()`/`dispatch()`, plus a minimal `LOGGING` console handler for `alerts` at INFO. Or amend the design line to "warnings only".
- Triage: accepted → C-026 (INFO line per ingest and dispatch run, plus `LOGGING`)

### R-020 · G3 · Event text goes into Slack unescaped (mention/markup injection once real feeds are used)
- Date: 2026-11-29
- Severity: later
- Where: `alerts/channels/slack.py:62` `json.dumps({"text": f"{message.subject}\n{message.body}"})`
- Finding: Slack parses `<!channel>`, `<!here>`, `<@U…>` and `<url|label>` in `text`. A title or summary from an external feed could ping a whole channel or disguise links. With fixtures only (D-015) the risk is nil today. It matters when the live USGS flag or the L4 real news providers arrive.
- Evidence: code read; Slack's message-formatting docs require `&`, `<`, `>` to be escaped as `&amp;`, `&lt;`, `&gt;` (from memory, not re-checked in this review).
- Suggested fix: escape `& < >` in the Slack text when real providers land. Add it to the level-ups list next to L4.
- Triage: deferred → C-026, level-ups list in `deliverables.md`

**G3 verdict: APPROVE WITH CHANGES.** No blockers or majors. The reviewer re-ran the suite (`179 passed, 1 warning in 7.92s`), `manage.py check` (no issues), `makemigrations --check` (no changes) and `scripts/demo.sh` (exit 0, 14 + 2 sends, 8 mock payloads), and the results match C-025. Every one of the 75 spec scenarios maps to a named, non-trivial test. Fix R-016 before the commit (it will block it otherwise). R-015, R-017 and R-018 are cheap hardening. R-019 is a design-line choice. R-020 is a level-up.

### C-026 · Triage of the G3 review (R-015–R-020); the reviewer's "scrubber clean" claim was wrong
- Date: 2026-11-29 · Phase: 4
- AI output: the G3 reviewer's findings R-015–R-020, verdict APPROVE WITH CHANGES.
- Caught by: reviewer. The main session reproduced each runnable claim before triage:
  - R-016: `scrub.py --check .env.example` → `.env.example:25/26: assigned-secret x1`
  - R-015: the `seed` code has no DEBUG guard
  - R-017: `http_proxy=http://127.0.0.1:9 pytest -k posts_json` → `1 failed`
- Triage:
  - R-015 accepted: `seed` raises `CommandError` when DEBUG is off and a seed password is still a dev default.
  - R-016 accepted: `.env.example` values emptied. Settings now use `os.environ.get(...) or default`, so an empty line in `.env` can never produce an empty password.
  - R-017 accepted, but modified: the reviewer suggested `ProxyHandler({})` for every send. That would break real deployments behind a corporate proxy, so only loopback destinations bypass the proxy (`_LOOPBACK_OPENER`).
  - R-018 accepted: `AlertForm` gets `owner=`, and `clean()` rejects an identical category + channel + destination for that owner. The view still sets `alert.user` itself.
  - R-019 accepted: one `log.info` per `ingest()` and `dispatch()`, plus `LOGGING` for the `alerts` logger (level via `WORLD_ALERT_LOG_LEVEL`). The code was changed rather than the design line.
  - R-020 deferred: Slack text escaping goes on the level-ups list. With fixtures only there is no risk.
- Self-correction during the fixes: R-015's guard broke 4 tests (seed ×2, demo ×2), because Django's test runner forces `DEBUG=False`. Added a `dev_mode` fixture (`settings.DEBUG = True`) to exactly those 4 tests. They test dev tools, so that is the honest setup. The guard itself is tested both ways.
- New tests:
  - `test_slack_loopback_ignores_proxy_env`
  - `test_seed_refuses_dev_passwords_when_debug_off`
  - `test_seed_allowed_with_own_passwords_when_debug_off`
  - `test_duplicate_alert_rejected`
  - `test_ingest_and_dispatch_log_one_info_line_each`
- **Reviewer error, caught by run:** R-016 says "every other build path is clean". After the fix, `scrub.py --check .env.example alerts tests worldalert templates scripts` → `scrub: 20 item(s) found`. All of them are deliberate test placeholders: fixed test-user passwords, the all-zero placeholder webhook path held in a test constant, a second fake webhook path used to test masking, and the userinfo SSRF case (a fake user part in front of the Slack host). Two are the two settings lines that read the seed passwords from env. These would block the G3 commit, just as in C-018. How to resolve it is the user's decision (C-018 precedent) → C-027.
- Evidence:
  - `pytest -q` → `184 passed, 1 warning in 8.84s`
  - `http_proxy=http://127.0.0.1:9 pytest -q tests/test_channels.py` → `40 passed`
  - `env -i … scripts/demo.sh` → exit 0, with an INFO line per run (e.g. `ingest: IngestReport(created=32, updated=0, notifications=14, …)`)
  - R-015 repro (`DJANGO_DEBUG=False`, own secret key, `migrate && seed`) → `CommandError: Set WORLD_ALERT_SEED_*_PASSWORD when DJANGO_DEBUG is off (R-015).`, exit 1

### C-027 · Scrubber: inline allow marker for deliberate test placeholders (user decision)
- Date: 2026-11-29 · Phase: 4
- AI output: `scripts/scrub.py` (D-002, C-018) against the build's test files. The G3 reviewer's claim (R-016) that the build paths were clean was wrong (C-026).
- Caught by: run (`scrub.py --check` → 20 items). Decided by: human. The user picked "inline allow marker" from three options:
  - an inline marker (recommended)
  - rewriting the test values
  - skipping `tests/` entirely
- Action:
  - `scrub.py` skips a line that ends in `# scrub: allow`, **only in `.py` files**, so transcripts and docs (where real secrets get pasted) stay fully scrubbed
  - 19 deliberate placeholder lines carry the marker (test passwords, fake webhook paths, the userinfo SSRF case, the two settings lines that read seed passwords from env)
  - one test email on a real-looking domain (`test_ui.py:92`) was changed to the reserved `x@evil.example`, as in C-018
  - two lines in this log that quoted placeholders verbatim were reworded rather than allowlisted (R-015 evidence, C-026), as in C-018
- Evidence:
  - scratch fixture: a marked `.py` line and an unmarked real-format line in the same file, plus a marked `.md` line → `scrub: 2 item(s) found`, exactly the unmarked `.py` line and the `.md` line; the marker hides only what it should
  - `scrub.py --check .env.example alerts tests worldalert templates scripts openspec documents` → clean after the rewording
  - `pytest -q` → `184 passed, 1 warning`

### C-028 · Post-G3 test gap analysis: 12 gaps, one a real permission bug (confirmed in Django source), one a design gap
- Date: 2026-11-29 · Phase: 4
- AI output: the build's test suite (184 tests, written by the same coder that wrote the code), G3-approved.
- Caught by: human asked ("check if there are any failure paths or boundaries or possible security gaps that are not covered by tests"); found by self via coverage, source reading and Django's own checks.
- Method:
  - `pytest --cov=alerts --cov=worldalert --cov-branch` → `TOTAL 918 stmts, 148 branches, 96%`. The uncovered lines are mostly defensive fallbacks (mask fallbacks, email send failure, `--loop`, settings branches).
  - Coverage can't judge assertion strength or paths that were never written, so the failure and security paths were also checked by hand.
  - `check --deploy` was run with DEBUG off.
- Gaps found:
  - (a) **Real bug:** a view-only staff user can run the admin "ingest now" action, which ingests and dispatches, so it sends notifications. Confirmed in Django 6.1.3 `contrib/admin/options.py:1121`: an action without `allowed_permissions` is kept for anyone who can view the changelist.
  - (b) an SMTP error that echoes the address: masking in `DeliveryAttempt.error` untested
  - (c) login `next=` open redirect: untested
  - (d) event title `<script>` in the admin: escaping untested
  - (e) the DEBUG-off/no-secret-key guard: manual check only (G3)
  - (f) `check --deploy` → 4 warnings (W004 HSTS, W008 SSL redirect, W012 session cookie, W016 CSRF cookie)
  - (g) Slack timeout path: untested
  - (h) Slack host boundaries (trailing dot, case, IDN): untested
  - (i) `ingest --loop` / Ctrl-C: untested
  - (j) masking when a channel is unregistered: untested
  - (k) newline/header injection in an email destination: untested
  - (l) **design gap:** one malformed item aborts its whole source on every poll, because a generator that raises can't resume
- Mistake caught along the way: the main session's first grep used `\|` inside `grep -E` (a literal pipe in ERE), so 5 of the "untested" results were false. Re-ran with `|` before drawing conclusions. The `loop` hit then turned out to match "loopback", so `--loop` really was untested.
- Action: the user approved fixing all 12, with per-item isolation for (l) (D-025; spec and design amended, `openspec validate --strict` valid), plus the extra test types in D-024. Implementation in task group 8.
- Tooling added (versions as resolved by uv): `pytest-cov 7.1.0`, `coverage 7.17.5`, `hypothesis 6.170.24`, `ruff 0.17.6`, `bandit 1.9.4`, `mutmut 3.9.0`.

### C-029 · Test hardening 8.1/8.2 verified: 4 of the 12 gaps were real bugs; masking over-matched; lint and security-lint findings fixed
- Date: 2026-11-29 · Phase: 4
- AI output: coder run for tasks 8.1 (per-item isolation, D-025) and 8.2 (gap tests a–k, C-028), `tests/test_isolation.py` (7) and `tests/test_gaps.py` (~45).
- Caught by: test (gap tests that failed first), self (re-checking the main session's own findings), run (ruff, bandit).
- Gaps that were **real bugs** (each test failed before its fix):
  - **(a)** a view-only staff user could run "ingest now", i.e. send notifications. The coder applied the fix first, then removed it and re-ran to show the two view-only tests fail without it, then restored it. Fix: `@admin.action(..., permissions=["change"])`, with the signature checked in Django 6.1.3 `contrib/admin/decorators.py`.
  - **(b)** an SMTP error echoing the address in **another case**, or only its **local part**, leaked into `DeliveryAttempt.error`. Fix: `mask_in_text` is now case-insensitive, also masks the URL-encoded forms, and masks the local part (≥ 3 chars) of an address.
  - **(f)** `check --deploy` with DEBUG off gave W008/W012/W016. Fix:
    - secure session and CSRF cookies when DEBUG is off
    - `DJANGO_SECURE_SSL_REDIRECT` (default on when DEBUG is off) and `DJANGO_SECURE_HSTS_SECONDS` (default 0, left to the deployment) read from env
    - `scripts/demo.sh` fails on any deploy warning except W004
  - **(h)** `https://hooks.slack.com:8443/` was accepted. Decision (coder's, accepted by the main session): reject a non-443 port on non-loopback hosts. Real Slack webhooks use 443 only, and loopback mock ports are exempt.
- Gaps that passed first time, now pinned by tests: (c) open redirect, (d) XSS escaping, (e) DEBUG/secret-key guard, (g) Slack timeout → retry, the rest of (h), (i) `--loop`, (j) unregistered-channel masking, (k) header injection. (l) is fixed by 8.1, with all 4 new spec scenarios passing first time; they were written after `BadItem` existed, as the coder disclosed.
- **Main-session corrections to the coder's fixes:**
  1. The new local-part masking **over-matched**: `mask_in_text("… banana stand", "ana@example.com")` → `b[masked]na stand`. That's harmless for safety but makes errors unreadable. Fix: a bare local part is matched only as a whole word. New test `test_local_part_masked_as_whole_word_only`.
  2. ruff findings depended on a ruff config **outside the repo** (no `[tool.ruff]` in `pyproject.toml`; rules like RUF012 that misfire on Django `Meta`). Pinned a project config (E4/E7/E9, F, W, I, B, UP, PLW1510; migrations excluded) so verify gives the same result everywhere. Fixed the rest:
     - autofixable imports and noqa markers
     - B017: the frozen-dataclass test asserted a bare `Exception`; it now asserts `FrozenInstanceError`, a stronger test
     - PLW1510: an explicit `check=False` where the return code is inspected
  3. bandit B310 (`usgs.py`): `urlopen` on `WORLD_ALERT_USGS_URL` accepted any scheme, so `file:///…` from the env would be read. Fix: `https` only, with a test over `file://`, `http://` and `ftp://`. B105 (the dev secret key) is a known false positive, because startup refuses it when DEBUG is off. Marked `# nosec B105`, with the reason on its own line (bandit parses words after `nosec` as test IDs).
- Noted for the README (phase 5): `SECURE_SSL_REDIRECT` defaults to on when DEBUG is off. Behind a TLS-terminating proxy without `SECURE_PROXY_SSL_HEADER`, that redirect-loops, so the deployment has to set it.
- Evidence:
  - `pytest -q` → `243 passed, 7 warnings`. All 7 warnings are the known `EMAIL_BACKEND` pending deprecation (C-019), raised once per `settings`-fixture override.
  - `ruff check .` → `All checks passed!`
  - `bandit -c pyproject.toml -r alerts worldalert` → exit 0
  - `scripts/demo.sh` → exit 0; its deploy check leaves only W004
  - the scrubber reports 0

### C-030 · Black-box tests from the spec alone found 2 real spec violations and 2 spec gaps that every earlier check missed
- Date: 2026-11-29 · Phase: 4
- AI output: the implementation, which had passed G3 and 243 white-box tests. Black-box tests by an isolated general-purpose agent (D-024): 138 test functions (162 cases) across 5 files, written from `proposal.md`, `design.md`, `specs/` and the brief only, copied into an empty scratch workspace.
- Caught by: test (black-box), triaged by self.
- **Isolation audit:**
  - `jq` over the agent's own transcript (`…/subagents/agent-af1115…jsonl`): 0 tool calls mention the repo path, and every Bash command `cd`s into the workspace or uses absolute paths inside it.
  - The one read outside the workspace is the harness file holding its own oversized `cat` of the spec copy. Its content starts with `# Proposal…` / `# Design…`, so it was spec only, and the agent disclosed it.
- **First run, unchanged:** `20 failed, 142 passed` (saved in `documents/planning/evidence/blackbox-first-run-2026-11-29.txt`). Three root causes:
  1. 17× `alerts.pipeline has no attribute 'dispatch'`. **Spec gap:** design §7 lists `dispatch()` under "Pipeline" and no section named its module. Fix: design §3 now names the modules.
  2. 2× `seed` refusing with DEBUG off. **Spec drift:** the R-015 guard (G3) changed behaviour, but the spec was never updated. The same was true for R-018 (duplicate alerts), the Slack port rule and the ingest-now permission (C-029). Fix: spec amended with a new "Dev seed users" requirement and new scenarios for the others; `openspec validate --strict` valid.
  3. 1× the live USGS test got nothing from its loopback `http` feed. **The main session's own over-strict change:** the https-only rule for bandit B310 (C-029) also blocked a loopback test feed. Fix: the same rule as Slack (https, or http only for loopback; `file://` still refused), plus a new spec scenario.
- **The main session's own mistake while aligning the tests:** the first alignment wrapped `alerts.pipeline` in a proxy object, which made things worse: `38 failed`. Bisecting showed `test_importance_is_replaceable` leaking. Cause, read in pytest's `monkeypatch.py:259–270`: monkeypatch records the old value from the target's **instance `__dict__`**. On the proxy that was empty, so undo called `delattr`, and the proxy's `__delattr__` **deleted `IMPORTANCE` from the real module**. The proxy was removed. The tests now import `dispatch` from its documented module (21 call sites, one import line per file), and the two seed tests set DEBUG on, per the amended spec. No assertion was changed.
- **After alignment, 3 failures were real spec violations in the code:**
  - `Message` was `Message(subject, body)`; design §4 specifies `Message(subject, text, url)`. Fixed, with the white-box message test extended to assert `url`.
  - The spec "Error text never contains the raw destination" requires the stored error to contain **the masked form**. The code wrote `[masked]`, and the white-box test asserted only that the URL was absent, so it never noticed. Fix: `mask_in_text(..., replacement=channel.mask(dest))`, so the error now reads e.g. `could not POST to hooks.slack.com/…abcd`. The white-box test that asserted the literal `[masked]` was corrected to the spec.
  - Robustness found along the way: two white-box stub channels lack `mask()`. An exception while masking would escape `dispatch()` and leave the row in `sending` forever. Masking in dispatch now falls back to `[masked]` on any error.
- Lint and scrubber on the black-box files:
  - ruff autofixes
  - one unused name removed (the call is kept for its side effect)
  - `pytest.raises(Exception)` kept with `noqa: B017`, because the spec names no exception type
  - 11 deliberate placeholders marked `# scrub: allow` (C-027)
- Evidence: `pytest -q` → `441 passed, 7 warnings` (162 black-box cases, all passing); `ruff check .` clean; `scrub.py --check` over all paths, including prompts → 0.
- Takeaway: G3, the white-box suite and the main session all missed both spec violations. They share the implementer's reading of the contract. The black-box suite didn't, and it also surfaced spec drift after G3, which no other check looks for.

### C-031 · Property-based (8.3) and multi-process concurrency (8.4) tests: no code bugs; the coder showed both can fail
- Date: 2026-11-29 · Phase: 4
- AI output: coder run for 8.3 (`tests/test_properties.py`, 34 tests) and 8.4 (`tests/test_concurrency.py` plus `tests/concurrency_worker.py`, 2 and 4 processes over 30 notifications on a real SQLite file).
- Caught by: test (mutation checks done by the coder, reverted afterwards; `git diff` of `slack.py` and `dispatch.py` empty, per its report).
- Outcome:
  - **Concurrency:** R-006's claim holds under real contention. In the 4-process run, each child reported `lost_claim` 21–26, so the claims really did contend, and there were 0 duplicates and 0 lock errors across 3 runs. Removing the conditional claim makes the test fail with `60 == 30` and `120 == 30`.
  - **Properties:** no code bug found.
    - Removing the Slack `@` check was caught (`https://@hooks.slack.com`).
    - Allowing port 8443 slipped past the first generic property: only ~10% of generated URLs were accepted, and ports were rarely paired with a good host. A whole-port-range property was then added and caught it. This is a useful note on the limits of random generation.
    - One failing property was the coder's own wrong assertion, which it removed.
  - **Email edge newlines:** `validate_destination` strips the value first, so a leading or trailing `\n` is normalised rather than rejected. Accepted as normalisation, not a gap: the stored value never contains a separator, and that's asserted.
- Accepted as-is: a small worker script instead of `manage.py shell -c`; NaN → MINOR and −inf → MINOR (USGS) / EXTREME (markets, which use |move|), documented in the test.
- Evidence: the full suite, which includes these tests, → `441 passed` (C-030).

### C-032 · Mutation testing: 177 of 835 mutants survived; triage found a vacuous security test and 5 real assertion gaps; verify script built and caught its own first failure
- Date: 2026-11-29 · Phase: 4
- AI output: the test suite after 8.1–8.4 and the black-box run (441 tests, 97% branch coverage), and the main session's mutmut setup.
- Caught by: run (mutmut, verify.sh), triaged by self.
- **Setup mistakes caught by running it:**
  - The first `mutmut run` died in its baseline ("failed to collect stats") because `test_fixture_copy_identical_to_evidence` reads `documents/planning/evidence/`, which mutmut doesn't copy into `mutants/`. Fixed by adding it to `also_copy`.
  - The main session used `--max-children` before checking that it exists; it did (`mutmut run --help`).
  - `test_concurrency.py` is excluded from mutation runs, because its child processes import code from the repo root, not from `mutants/`.
- **Result:** 835 mutants, 177 survived (≈79% killed), in 9m54s with 4 workers. All diffs are in `documents/planning/evidence/mutmut-survivors-2026-11-29.txt`.
- **Triage of the survivors:**
  - **Vacuous test (R-017):** `slack._OPENER` is built at import, and `ProxyHandler()` reads proxy env vars at that moment. So `test_slack_loopback_ignores_proxy_env`, which sets the env later, passes with or without the loopback opener (the `... and False` mutant survives). Nothing tests that real hosts honour a proxy either (`or True` survives).
  - **Real assertion gaps:**
    - `continue` → `break` in dispatch (after a skip or a lost claim): one inactive alert could stop a run
    - email `fail_silently=True`: failed SMTP sends would count as delivered
    - the event lookup without `source=`: two sources with the same `external_id` would collide
    - report counters and `errors`/`bad_items` values never asserted with more than one item
    - fixture `summary`/`url`/symbol mapping, naive-timestamp → UTC, `BadItem.ref/error`, and the `localhost` loopback feed never asserted
  - **Latent defects:** `mask_in_text(text, "")` substitutes at every position (an empty pattern matches everywhere); `EmailChannel.mask("@example.com")` relies on a fragile condition.
  - **Equivalent or harmless, left alone with this reason:**
    - log and validation message wording (one test for the user-visible form message is added instead)
    - `utf-8`/`UTF-8`, `select_related` (performance), `order_by("pk")` vs `created_at` (same order)
    - `quote(safe="")` vs `quote` (`quote_plus` covers it), `partition`/`rpartition` on single-`@` addresses
    - `update_fields=None`, urllib's default POST with `data`, header-name case
    - unreachable branches (urllib never returns non-2xx without raising under `NoRedirect`)
    - `get_or_create` `defaults=None` (the model default is `pending`)
- Action: a coder run kills the targeted mutants with behaviour tests plus 3 code fixes (opener built at send time, empty-secret no-op, email mask edge cases), then reruns mutmut on exactly those mutants. Result → C-033.
- **verify script (8.7):** `scripts/verify.sh` runs 10 steps, keeps going after a failure, and prints a summary. CLAUDE.md now has a "Definition of done": done = `VERIFY: PASSED`, and weakening verify is forbidden without a D-entry. The coder definition, G3 and the submission check reference it.
  - The deploy check moved out of `demo.sh`, where it had also lacked `WORLD_ALERT_DB` and so fell back to the repo's `db.sqlite3`.
  - **First run → `VERIFY: FAILED`:** `check --deploy --fail-level WARNING` with HSTS on gave W005 (include subdomains) and W021 (preload). Both are deployment choices, so they became env settings (`DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS`, `DJANGO_SECURE_HSTS_PRELOAD`, default off, in `.env.example`), and verify audits the fully opted-in profile. Lowering the fail level was rejected, because that is the weakening the new rule forbids.
  - Second run → `VERIFY: PASSED`, 10/10 steps, `441 passed`, branch coverage 97% (floor 95%).

### C-033 · Mutation kills verified: 79% → 89.5% killed; the coder's "most are killed" missed one user-facing survivor; verify passes
- Date: 2026-11-29 · Phase: 4
- AI output: coder run for the C-032 kill list: 43 tests in `tests/test_mutation_kills.py` and 2 code fixes. Fix 3, `EmailChannel.mask`, turned out to be correct already, so it got tests only.
- Caught by: run (a clean full mutmut rerun by the main session), self.
- Checks:
  - The coder showed its fixes fail without them: removing the loopback branch from `_opener_for` fails 4 tests, **including the formerly vacuous R-017 test**, and reverting the empty-secret guard fails its test.
  - The main session reviewed both code changes: the opener is built at send time, only loopback bypasses the proxy, and an empty or whitespace secret is a no-op.
- **The coder's mutmut evidence wasn't enough.** Its partial reruns regenerated `mutants/`, so afterwards `mutmut results` showed `809 not checked`, and an overall score couldn't be read from it. The coder said so itself ("not recomputed over the whole 835"). The main session made sure no mutmut process was still running, then did a **clean full rerun**: 841 mutants (6 new from the changed code), 752 killed, 89 survived.
- **Triage of all 89:**
  - an automatic categoriser put 75 in the equivalent categories from C-032: message wording 26, log text/args 16, `split`/`partition` 6, encodings 5, `type(None)` fallbacks 4, `quote` safe 4, `select_related`/`order_by` 4, method/header 4, `update_fields` 2, unreachable 3xx 2, `defaults` 1, `fail_silently` 1
  - the main session read the other 14 by hand: all equivalent (reasons in this session's transcript; e.g. the `_enum_severity` source/field arguments only feed the log line, and `mask_url` with `host or True` still leaks nothing)
  - one check inside the "message wording" bucket found a **real survivor the coder had missed**: `EmailChannel.validate_destination__mutmut_5`, `ValidationError(None)` for the *format* error, so a user typing `not-an-email` would see "None". The coder had killed the domain and Slack variants only. Added `("email", "not-an-email", "Enter a valid email address.")` to the form-message test. Rerun of that mutant: exit code 1, killed, read from `mutants/alerts/channels/email.py.meta`.
- **Final:** 753 / 841 killed = **89.5%** (first run: 658 / 835 = 78.8%). The 88 survivors are listed in `documents/planning/evidence/mutmut-survivors-final-2026-11-29.txt`, all equivalent or harmless.
- **Final verify** (`scripts/verify.sh`, 2026-11-29 17:48): all 10 steps PASS, `VERIFY: PASSED`. Tests: `485 passed, 13 warnings` (all of them `EMAIL_*` pending deprecations, C-019). Branch coverage: `TOTAL 988 stmts, 170 branches, 98%`.
- Test hardening totals (C-028–C-033), 184 → 485 tests:
  - **real bugs fixed:** 4 from the gap tests, 2 spec violations from the black-box tests, 1 vacuous security test, 5 assertion gaps and 2 latent defects from mutation testing, 1 user-facing message, 1 over-strict main-session change
  - **spec drift fixed:** 5 post-G3 behaviours were added to the spec

### C-034 · Fresh install: the admin "Ingest now" action has no rows to act on until a CLI ingest has run
- Date: 2026-11-29 · Phase: 5
- AI output: the phase-4 build. `SourceSetting` rows are only created inside `ingest()` (`alerts/pipeline.py:106–108`), and neither `migrate` nor `seed` creates them.
- Caught by: run (the main session set up the app for a manual UI walkthrough on a throwaway DB: after `migrate` + `seed`, `SourceSetting.objects` was `[]` while the 3 importance rules were present)
- Problem: on a fresh install the admin "Source settings" page is empty, so an admin can't trigger the first ingest from the UI or disable a source before it first runs. Tests and `demo.sh` call `ingest()` directly, so neither saw it.
- Action: fixed (user: "pls fix the empty source settings"). It was also a deviation from the design: `design.md` §3 (component table) already said source settings "come from a data migration / registry sync", but the build only synced inside `ingest()`. The mechanism is a `post_migrate` sync (D-026): `alerts/apps.py` `_sync_source_settings` → `pipeline.sync_source_settings()`, which `ingest()` now also uses.
  - spec scenario "Sources listed on a fresh install" added (admin-console); design §4 row updated
  - 5 tests had created rows themselves with `create(key=…)` and would now hit the unique key: switched to `filter().update()` / `get_or_create`. `test_new_source_gets_setting` now deletes the row first, to model a source registered after migrate
  - new `tests/test_source_settings_sync.py` (5 tests): rows after migrate, migrate keeps an admin's `enabled=False`, a late-registered source gets a row, a missing table is skipped, the admin changelist lists the sources
  - negative check: with the `post_migrate.connect` line disabled, 3 of the 5 new tests fail (the 2 that call the handler directly pass, as expected); restored afterwards
  - real run on a throwaway DB: `migrate` → 4 rows; `migrate alerts zero` → exit 0 (the table-absent guard); `migrate` again → 4 rows
  - `scripts/verify.sh` (2026-11-29): all 10 steps PASS, `VERIFY: PASSED`; `490 passed` (485 → 490), branch coverage 98%. Mutmut not rerun: source-row sync isn't one of the core-logic areas CLAUDE.md lists
- Evidence: `manage.py shell -c "…SourceSetting.objects.values_list('key','enabled')…"` → `[]` on `WORLD_ALERT_DB=<scratchpad>/ui.sqlite3` after `migrate` + `seed`.

### C-035 · README retrospective: the user's edits to the AI's draft
- Date: 2026-11-29 · Phase: 5
- AI output: the README §1.6 draft. "What worked" had 4 points. "What I'd do differently" had 5, among them "plan black-box and mutation testing before G3" and "walk through the UI as part of G3" as two separate points. The section ended with a "Time" paragraph (11:46–17:51 from commit times, a 37m build against a 3h15m estimate).
- Caught by: human (review of the draft)
- Problem: the draft missed one thing that worked, and it split one lesson in two. The user: "for what worked: I'd add starting with a manageable functionality set that can be levelled up; pls also remove the 'time' block, and you can combine the 'plan black-box...' and the 'UI walkthrough' as both are 'planning the testing ahead'"
- Action: rewritten.
  - added to "what worked": starting from a small, finishable MVP whose level-ups build on existing seams (D-018, P3 §4)
  - merged the two testing points into one, "Plan the testing ahead, before G3": black-box, mutation and walkthrough tests all came after G3 and each found something
  - the "Time" paragraph is removed
- Evidence: `README.md` §1.6

### C-036 · Submission check: verify and the README steps pass from a clean clone; logs consistent with git history
- Date: 2026-11-29 · Phase: 5
- AI output: the submission state at `e041017`, plus the main session's own check script
- Caught by: run, self
- Problem: confirmed, with two notes below
- Checks:
  - **Clean clone** of `e041017` into the scratchpad. `documents/fullTask.md`, `db.sqlite3` and `.env` are absent there, as the gitignore intends.
  - **`scripts/verify.sh` in the clone:** exit 0, all 10 steps PASS, `VERIFY: PASSED`. Tests: `490 passed, 13 warnings` (the known `EMAIL_*` deprecations, C-019). Branch coverage: `TOTAL 999 stmts, 172 branches, 98%`.
  - **README §2.3/§2.4 steps in the clone:**
    - `uv sync`, `migrate`, `seed` → `created admin`, `created ana`; `4 sources 3 rules` straight after migrate (D-026 holds from a clean install)
    - ana creates an email alert through the form → 302 to `/alerts/`, and the list shows the masked address
    - admin runs "ingest now" on all sources → `created=32 … notifications=3`; notifications `['sent','sent','sent']`, 3 OK attempts
    - the 5 admin list pages → 200, and none contains the raw address
    - a second `ingest --once` → `events created=0 … notifications=0` (idempotent)
  - **Logs against git history:** D-001–026, C-001–036 and R-001–020 have no gaps or duplicates. Every D/C/R reference in a commit message exists in the logs.
- Notes:
  - C-001–C-005 were committed in the harness commit (`0aa1b63`), but its message names only D-001–D-008. History was left as it is (no rewrite); this entry records it.
  - The main session's first check script read `response.context` outside the test runner and raised `TypeError`. That was a script bug, not an app bug: Django only instruments template context under the test runner. The check was redone by reading the page and the DB.
- Action: accepted as-is. `deliverables.md`: all P and M items are done.
- Evidence: this session's transcript (commands and output); the clone was deleted after the check
