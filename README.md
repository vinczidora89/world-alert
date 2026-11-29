# world-alert

An internal service where users subscribe to alerts on important world events (news, market moves, natural disasters) and get them by **email** and **Slack**. Channels are plugins, and there is an **admin console**. It was built as a take-home task from a deliberately vague four-sentence brief ([`documents/originalBrief.md`](documents/originalBrief.md)), using Claude Code agents.

**The task grades the process, not the product.** So this README starts with how the work was framed, decided, checked and corrected. The product part (setup, run, demo, limitations, next steps) follows from [§ 2](#2-the-product).

---

## 1. Process

### 1.1 How to read this repo

| Read | For |
|---|---|
| this § 1 | the summary: plan, how the AI was directed, the main corrections, the retrospective |
| [`documents/deliverables.md`](documents/deliverables.md) | the plan of attack: deliverables, their order and reasons, timeboxes, status |
| [`documents/planning/01-requirements-and-assumptions.md`](documents/planning/01-requirements-and-assumptions.md) | what the brief says, what it leaves open, the questions for the PM, and the assumptions we used to answer them |
| [`documents/planning/02-options-and-tiers.md`](documents/planning/02-options-and-tiers.md) | stack and architecture options, the MVP tier, level-ups L2–L10 |
| [`openspec/changes/add-world-alert-mvp/`](openspec/changes/add-world-alert-mvp/) | the design (`design.md` is the architecture doc), spec scenarios, the task list |
| [`documents/decisions-product.md`](documents/decisions-product.md), [`documents/decisions-process.md`](documents/decisions-process.md) | every real choice (`D-001`–`D-026`): the options, the choice, why, and what would make us revisit it |
| [`documents/ai-review-log.md`](documents/ai-review-log.md) | where the AI was wrong and how it was caught (`C-###`), and the reviewer findings (`R-001`–`R-020`) with their triage |
| [`prompts/`](prompts/) | every prompt (`prompt-log.md`, captured by a hook) and full transcripts, including subagents. `prompts/external/` is empty because no other AI tool was used |
| `git log` | one commit per milestone, with the D-, R- and C- references in the message |

### 1.2 Plan of attack

The deadline was 24h. We planned for a realistic **~8h working budget** (D-006) and gave planning the largest share on purpose:

| Phase | What | Gate | Commit |
|---|---|---|---|
| 0 Harness | `CLAUDE.md` rules, 3 agents, review gates, prompt capture with a secret scrubber, a pre-commit hook | – | `0aa1b63` |
| 1 Understand | Named the gaps in the brief and asked the user (as the PM's proxy) the questions only they could answer | – | |
| 2 Options and scope | Stack and architecture options, feature tiers, a cut-down MVP with a pre-agreed cut order | **G1** scope review | `7ea0254` |
| 3 Design | One OpenSpec change: design, spec scenarios, tasks | **G2** design review | `c092895` |
| 4 Build | Coder agent per task group; the main session re-verified each group; then test hardening | **G3** build review | `dd360be` |
| 5 Wrap-up | Manual UI walkthrough (found C-034), this README, the submission check | submission checklist | `390611d`, … |

What the brief left open, and how we answered it (details in P2 §3 and the D-entries):

- **"Something important"**: admin-curated global importance rules, one per category, on a 4-level severity scale (D-009, D-021). Users choose categories and destinations, not thresholds. The AI had recommended per-user thresholds; the user overrode that (C-007).
- **Where the data comes from**: replayable fixtures, plus a USGS earthquake adapter built from a recorded real payload, with live fetch behind an env flag (D-012, D-015).
- **Who the users are**: one organisation's internal staff, using Django auth (D-010).
- **"Admin view"**: watch events and deliveries, light moderation, edit the importance rules, "ingest now" (D-011).
- **"Add more channels later"**: a channel registry with a three-method interface (D-017, design §6). See [§ 2.6](#26-adding-a-channel).

### 1.3 How the AI was directed

- **Planning stayed in the main session, in dialogue with the user** (D-007). The user's answers and redirections are visible in `prompts/prompt-log.md` instead of being hidden inside a subagent's transcript.
- **Three agents with narrow roles** (D-004, D-005, [`.claude/agents/`](.claude/agents/)):
  - `planner` drafts bounded documents once a direction is agreed
  - `coder` implements one OpenSpec task group at a time
  - `reviewer` works from a fresh context and is read-only except for the review log
- **Reviews only at three gates**, one round each (G1 scope, G2 design, G3 build). The main session triaged every finding, because the reviewer is an AI too and was wrong at least once (C-026).
- **Verify, don't trust.** Library behaviour, external formats and agent reports were checked against docs, source code or a real run before being relied on. Examples: the USGS feed was fetched before D-015 was recorded (C-011); `refresh_from_db()` cache behaviour was read in Django's source (C-022); an agent's "most are killed" claim was checked with a clean full mutmut rerun (C-033).
- **Logged at the moment.** Every correction got a `C-###` entry when it happened, including the main session's own mistakes. Passed checks were logged as well, as evidence.
- **One definition of done**: `scripts/verify.sh` exits 0 with `VERIFY: PASSED` (D-024). It is enforced in `CLAUDE.md`, the coder definition and G3, and weakening verify needs a D-entry.

### 1.4 Main course corrections

Every correction is in the review log. These are the ones that changed the outcome:

| Ref | What happened | Caught by |
|---|---|---|
| C-007 | The AI recommended per-user importance thresholds. The user chose admin-curated global rules | human |
| C-009 | Two of the user's answers contradicted each other ("admins curate importance" and "admins configure nothing"). The AI flagged it instead of picking one silently | self |
| C-011 | A from-memory claim about the USGS feed was checked with a real fetch. That revealed **event revisions**, which the AI hadn't considered: an upward revision across the threshold would never have alerted. Revisions moved into the MVP (R-005, D-019) | run |
| R-002, R-006 | G1/G2: user-entered destinations are outbound targets and secrets (now an allowlist plus masking everywhere). Concurrent dispatch runs could double-send (now an atomic claim, proven later by a multi-process test) | reviewer |
| C-017 | The user asked for a simplification pass after G2. It removed 7 complications that review fixes had piled up, including the main session's own | human |
| C-020, C-023, C-025 | Coder hand-backs were empty twice, then contained a **false claim** ("the send-time allowlist check still applies"; no such check exists). Work was verified from files and runs; the agent definitions were hardened | self |
| C-022 | The main session's own manual run POSTed twice to **real Slack** with a placeholder URL. Rule from then on: mock or email only, and `scripts/demo.sh` exists for this | self |
| C-026 | The G3 reviewer said "scrubber clean". Rerunning it showed it would block the commit | self (reproducing reviewer claims) |
| C-028–C-033 | Test hardening after G3 (user request). After G3 and 184 green tests, these still found **4 real bugs**, e.g. view-only staff could run "ingest now", and an address leaked in mail errors. Black-box tests written from the spec alone found **2 spec violations** plus spec drift. Mutation testing found a **vacuous security test** | test |
| C-034 | The manual UI walkthrough found the admin source list empty on a fresh install. 485 tests had missed it because they call `ingest()` directly. Fixed with a `post_migrate` sync (D-026) | human (walkthrough) |

### 1.5 How output was validated

- **Gate reviews** G1–G3: 20 findings. All triaged; most accepted, some modified (R-017) or deferred (R-020), each with a stated reason.
- **Main-session re-verification of every coder group**: rerunning the tests, reading the code against the design, and real runs on throwaway databases.
- **Tests (490)**:
  - white-box unit and integration tests
  - **black-box** tests written by an isolated agent from the spec alone (isolation audited from its transcript, C-030)
  - **property-based** tests (Hypothesis) for masking, validation and mappings
  - a **multi-process** dispatch test for the double-send guard
  - branch coverage 98%, with a floor of 95% in verify
- **Mutation testing** (mutmut) on the core logic: 89.5% killed. All 88 survivors were triaged as equivalent (list in `documents/planning/evidence/`). It is rerun by hand because it is too slow for verify.
- **`scripts/verify.sh`**: lockfile, ruff, bandit, tests and coverage, Django checks, migrations, the deploy-settings audit with DEBUG off, `openspec validate --strict`, the secret scrubber over every committable file, and the offline demo.
- **A manual walkthrough of the UI** before phase 5 (C-034).

### 1.6 Retrospective

**What worked**
- **Asking before building.** The phase-1 questions settled the two biggest ambiguities, "important" and the data source, in the first hour. Everything after built on that.
- **Fresh-context review plus main-session triage.** The reviewer found real design flaws: double-sends (R-006), and a generator error boundary that didn't hold (R-007). Triage caught the reviewer's own mistakes.
- **Logging corrections when they happened.** The review log is a record kept at the time, not a story written afterwards.
- **Different kinds of tests found different bugs.** Each layer (white-box, black-box, property-based, mutation, a manual walkthrough) found something the earlier layers had missed.
- **Starting with a small feature set that can be levelled up.** The MVP (Tier 0) was cut to what one build session could finish and verify, and every level-up (L2–L10) was designed to build on a seam that already exists. The build fit easily into its budget, which left time for review and test hardening, and the level-up path is a plan rather than a wish list.

**What I'd do differently**
- **Plan the testing ahead, before G3.** G3 approved a build that still had 4 real bugs and a vacuous security test. The review checked that tests existed and passed, not that they could fail. Black-box tests, mutation testing and a manual UI walkthrough all came after G3, and each found something. The walkthrough found C-034, which was cheap to spot by hand and invisible to function-level tests. All three belong in the test plan from the design phase on.
- **Keep the spec in step with every fix.** Review fixes changed behaviour without updating the spec, and it took the black-box tests to expose the drift (C-030). A rule like "a behaviour change updates its spec scenario in the same step" would have prevented it.
- **Fix the agent report contract at the start.** Two empty hand-backs and one false claim cost re-verification time. The "report is your final message, with evidence" rule came only after C-024.
- **Guard the network from the start.** The real Slack POST (C-022) happened before the offline guarantee was enforced in code (loopback-only mock, proxy bypass for loopback, R-017).

---

## 2. The product

### 2.1 What the MVP does (Tier 0, F1–F7, D-018/D-019)

- **Users** log in, create alerts (category + channel + destination), and switch them on and off. Destinations are validated: an email domain allowlist, and a Slack webhook host allowlist with https only. They are masked everywhere they are shown.
- **Ingest** pulls events from registered sources: fixture news/markets/disasters and USGS earthquakes. It normalises them to one 4-level severity scale and upserts by `(source, external_id)`. A malformed item is skipped without blocking its feed (D-025). A **revised** event that crosses the threshold alerts once (D-019).
- **Importance**: one admin-editable rule per category ("alert at severity ≥ N"). An event that passes creates one `Notification` per matching active alert.
- **Dispatch** delivers pending notifications through the channel registry: email and a Slack incoming webhook. Each run claims its rows atomically, so concurrent runs never double-send. Failed deliveries are retried across runs, up to `WORLD_ALERT_MAX_ATTEMPTS`. Every attempt is logged.
- **Admin** (`/admin/`):
  - read-only events, notifications and delivery attempts
  - moderation toggles for users, alerts and sources
  - importance-rule editing (records who edited it)
  - "Ingest now (and dispatch)"

### 2.2 Architecture

One Django codebase and one SQLite database, with two entry points (web and `manage.py ingest`). Ingest and dispatch hand off through the database (D-017):

```
 /alerts/ (user UI)     /admin/ (staff, incl. "ingest now")
                │                │
 manage.py ingest ──► ingest(sources) ──► evaluate(event) ──► Notification(pending)
   --once | --loop N   source registry     importance →            │
                       upsert Event        relevance stages      dispatch()
                                                                 channel registry → send
                                                                 DeliveryAttempt rows
```

Dispatch only reads `pending` rows. So moving it to a queue worker later (level-up L6) changes how it is scheduled, not the pipeline or the schema. Full design: [`design.md`](openspec/changes/add-world-alert-mvp/design.md). It covers the data model (§4), the severity mappings per source (§5), channels (§6), the pipeline (§7), security and masking (§8–§9) and the demo (§11).

Stack (D-016): Python 3.12, Django 6.1, server-rendered templates, SQLite, pytest; managed with `uv`.

### 2.3 Setup

Needs Python 3.12 and [`uv`](https://docs.astral.sh/uv/).

```
uv sync
uv run python manage.py migrate    # also creates the 3 importance rules and one row per source (D-026)
uv run python manage.py seed       # dev users: admin (superuser) and ana (ana@example.com)
ln -sf ../../scripts/git-pre-commit.sh .git/hooks/pre-commit   # optional: secret scrubber on commit
```

`seed` uses the dev passwords `dev-admin-change-me` and `dev-user-change-me`. Set `WORLD_ALERT_SEED_ADMIN_PASSWORD` and `WORLD_ALERT_SEED_USER_PASSWORD` to override them. `seed` refuses the defaults when `DJANGO_DEBUG` is off (R-015).

Configuration is env-only; [`.env.example`](.env.example) lists every variable. Everything is optional in dev.

### 2.4 Run

```
uv run python manage.py runserver          # http://127.0.0.1:8000/alerts/  and  /admin/
uv run python manage.py ingest --once      # one ingest + dispatch run (the default)
uv run python manage.py ingest --loop 60   # repeat every 60 s; in production use cron/systemd or this
```

Offline by default:
- email goes to the console backend
- USGS reads the recorded fixture unless `WORLD_ALERT_USGS_LIVE=True`
- the fixture sources are always local

**Don't create a Slack alert with a real `hooks.slack.com` URL unless you mean to post to Slack** (C-022).

A walkthrough to click through: log in as `ana` at `/alerts/` and create an *Email → ana@example.com* alert for *Disasters*. Then log in as `admin` at `/admin/` → *Source settings* → select all → **Ingest now**. The notifications and delivery attempts show up in the admin, and the email is printed in the runserver console.

### 2.5 Demo and verification

```
scripts/demo.sh     # offline end-to-end demo on a throwaway DB, with a local mock Slack webhook
scripts/verify.sh   # the definition of done: every check below, then "VERIFY: PASSED"
```

The demo runs these steps: seed → alerts on email and Slack for every category → ingest + dispatch fixtures (important events listed, Slack payloads received by the mock) → ingest again (idempotent: 0 new) → a revised USGS feed upgrades an earthquake across the threshold (severity 2 → 3), creating exactly one new notification per matching alert. It never touches `db.sqlite3` and never leaves loopback.

`scripts/verify.sh` runs every step even after a failure, then prints a summary:

```
== summary
PASS  lockfile in sync (uv sync --locked)
PASS  lint (ruff)
PASS  security lint (bandit)
PASS  tests + branch coverage >= 95%
PASS  django system check
PASS  migrations match models
PASS  deploy settings (DEBUG off)
PASS  openspec validate --strict
PASS  secret scrubber (all committable files)
PASS  offline demo (scripts/demo.sh)
VERIFY: PASSED
```

`VERIFY_SKIP_DEMO=1 scripts/verify.sh` exists for quick loops only; such a run never counts as done. Mutation testing isn't part of verify because it is too slow. Rerun it by hand after changes to the core logic: `uv run mutmut run`, then `uv run mutmut results`.

### 2.6 Adding a channel

A channel is a class with `key`, `label` and three methods, registered in `AlertsConfig.ready()` (`alerts/apps.py`):

```python
class TeamsChannel:
    key, label = "teams", "Microsoft Teams"
    def validate_destination(self, value: str) -> str: ...   # normalise, or raise ValidationError
    def mask(self, value: str) -> str: ...                   # what the UI, admin and logs may show
    def send(self, destination: str, message: Message) -> None: ...  # raise DeliveryError on failure

register_channel(TeamsChannel())
```

Nothing else changes. No migration (`Alert.channel` is a registry key, and the form reads its choices from the registry), no dispatch change, no admin change. The channel appears in the user form and goes through the same validation, masking, retry and attempt logging. `tests/` registers a dummy channel the same way. A source is added the same way: implement the `Source` protocol (`alerts/sources/base.py`: `key`, `category`, `fetch()` yielding normalised events) and call `register_source` (`alerts/sources/registry.py`).

### 2.7 Known limitations

These are deliberate MVP scope. Each is linked to the decision that cut it:

- **Data**: news and markets come from fixtures only; USGS live is opt-in (D-012, D-015). Severity mappings are hand-set per source (design §5). There is no cross-source dedup.
- **Importance**: global rules per category only. There are no personal filters (keywords, region, own threshold) and no per-event admin override (D-009).
- **Delivery**: retries happen across `ingest` runs with no backoff or queue (D-022). The admin's "ingest now" runs synchronously in the request (fine at the assumed scale, A14). There are no digests, cooldowns or quiet hours.
- **Slack**: incoming webhooks only, one channel per URL, no per-user DMs (A7). Event text isn't escaped for Slack markup yet; that is harmless with fixtures and must be fixed before real feeds are added (R-020).
- **Duplicates**: the duplicate-alert check lives in the form only. There is no DB constraint (R-018).
- **Auth and tenancy**: Django username/password, one organisation, no SSO, no public sign-up (D-010, A13).
- **Email config**: uses `EMAIL_BACKEND`, which Django 6.1 marks as pending deprecation in favour of `MAILERS` (C-019).
- **Deployment notes** (C-029, C-032):
  - with DEBUG off, `SECURE_SSL_REDIRECT` defaults to on. Behind a TLS-terminating proxy, either set `DJANGO_SECURE_SSL_REDIRECT=False` (if the proxy already redirects), or add `SECURE_PROXY_SSL_HEADER` for your proxy to `settings.py`. Otherwise requests redirect-loop
  - HSTS is off until you opt in: `DJANGO_SECURE_HSTS_SECONDS`, `_INCLUDE_SUBDOMAINS`, `_PRELOAD`
  - SQLite and `runserver` are for dev; production needs a real WSGI server and, at scale, Postgres

### 2.8 What I'd do next: the level-up path

Each level-up builds on a seam that already exists in the MVP. Estimates and details are in [P3 §4](documents/planning/02-options-and-tiers.md):

| | Level-up | Builds on | Est. |
|---|---|---|---|
| L2 | Personal relevance filters (keywords, region, symbol, own threshold) | the relevance-stage list in `evaluate()` | 45m |
| L3 | More channels: Teams, generic webhook, SMS | channel registry ([§ 2.6](#26-adding-a-channel)) | 15–30m each |
| L4 | Real news and market providers | source registry | 45m+ each |
| L5 | Noise control: digests, cooldowns, quiet hours | notification records | 45m |
| L6 | Durable delivery: queue worker with backoff | the DB hand-off (pending notifications + attempts table) | 1h |
| L7 | LLM-based importance or relevance scoring | the importance stage interface | 1h |
| L8 | Slack app with OAuth, per-user DMs | a new `slack_dm` channel | 1h |
| L9 | Multi-tenancy + SSO | data-access layer, auth | 1.5h+ |
| L10 | Admin dashboard summary (counts, failure rate) | delivery attempts | 30m |

Cleanups found during the build: Slack mrkdwn escaping (R-020, needed before L4), a DB constraint for duplicate alerts (R-018), `EMAIL_BACKEND` → `MAILERS` (C-019). The full list is in [`documents/deliverables.md`](documents/deliverables.md#later--level-ups).
