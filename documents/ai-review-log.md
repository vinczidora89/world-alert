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
