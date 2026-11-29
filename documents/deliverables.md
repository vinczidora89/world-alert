# Deliverables

The task asks us to decide which deliverables the brief needs, in what order, and why. This list is that answer. It is also the plan of attack. Status is kept current; the scope of the product deliverables gets fixed at gate G1 (see `CLAUDE.md`).

The guiding principle comes from the task text: *"We are not evaluating the solution itself. We are evaluating how you arrived at it."* So the process deliverables come first and are kept up to date continuously, and the product is scoped so that it can actually be finished and verified.

## Order and reasoning

The deadline is 24h, but the realistic working budget is **~8 hours** (D-006). Planning phases 1–3 together get the largest share, on purpose.

| # | Phase | Why in this order | Timebox (≈8h total) | Gate |
|---|---|---|---|---|
| 0 | Harness | Logging and review must exist before the work they record, or the evidence is reconstructed | 0.5h (mostly done) | – (commit) |
| 1 | Understand | The brief is vague on purpose; scoping decisions are worthless without first naming the gaps. Done in the main session with the user | 1h | – |
| 2 | Options and scope | Explore widely, then cut deliberately to an MVP with business value. Done in the main session with the user | 1.5h | **G1** |
| 3 | Design | Fix the architecture, data model and channel abstraction before code, so the coder isn't inventing them. Written as the OpenSpec change | 1h | **G2** |
| 4 | Build | Spec-driven implementation of the OpenSpec change, with tests | 3h | **G3** (once) |
| 5 | Wrap-up | Make the process readable for the evaluator: entry point, retrospective, clean run | 0.5h | submission checklist |

0.5h is left as buffer.

What the budget means:
- **The MVP must fit in about 3h of build time**, including tests and review. Plan for one OpenSpec change (two at most). Level-ups stay as documented designs, not code.
- **Three reviewer gates (G1, G2, G3), one round each.** A second round happens only if there is a blocker. The final check is a checklist, not an agent (D-007).
- **Write the docs as you go.** Wrap-up only assembles the README and retrospective from logs that already exist.
- **If something runs over, cut product scope, not documentation.** A smaller MVP with a clear level-up path beats a half-built bigger one.

## Process deliverables (the actual submission)

| ID | Deliverable | Location | Phase | Status |
|---|---|---|---|---|
| P1 | Harness: rules, agents, gates, prompt capture, scrubbing | `CLAUDE.md`, `.claude/`, `scripts/` | 0 | done (`0aa1b63`) |
| P2 | Requirements analysis: what the brief says, what it leaves open, questions for the PM, assumptions with our answers | `documents/planning/01-requirements-and-assumptions.md` | 1 | done (D-009–D-013) |
| P3 | Options and feature tiers: MVP plus level-ups, pros, cons, cost, and how each level builds on the MVP | `documents/planning/02-options-and-tiers.md` | 2 | done, G1 passed with changes (D-016–D-019, C-013) |
| P4 | Decision logs: product and process, shared D-### numbering (D-014) | `documents/decisions-product.md`, `documents/decisions-process.md` | all | done: D-001–D-026, consistent (no gaps or duplicates; C-036) |
| P5 | AI review and correction log: hallucinations caught, outputs rejected, reviewer findings and their triage, passed checks | `documents/ai-review-log.md` | all | done: C-001–C-036, R-001–R-020, consistent (C-036) |
| P6 | Prompt history: all prompts, plus full transcripts | `prompts/` | all | done: 62 prompt-log entries, 18 transcript files (main sessions and subagents) |
| P7 | Process summary and retrospective: how the AI was directed, the key course corrections, what we would do differently | `README.md` §1 | 5 | done: `e041017`, retrospective edited by the user (C-035) |
| P8 | Milestone commits with meaningful messages | git history | all | done: harness, G1, G2, G3, two phase-5 commits, submission |

## Product deliverables (the evidence)

Scope gets detailed in P3 and fixed at G1. This is the minimum shape:

| ID | Deliverable | Location | Phase | Status |
|---|---|---|---|---|
| M1 | Architecture and data model: event sources, the "importance" / matching model, the channel abstraction (how a new channel is added), admin scope | `openspec/changes/add-world-alert-mvp/design.md` (single source, no duplicate doc) | 3 | done, G2 passed (C-015–C-017, D-021–D-023) |
| M2 | OpenSpec spec and change proposal (one change, two at most) | `openspec/changes/add-world-alert-mvp/` | 3–4 | done: task groups 1–8 ticked; spec amended for D-025 and post-G3 drift (C-030); `validate --strict` valid |
| M3 | Working MVP (Tier 0 F1–F7, D-018/D-019): users define alerts; events come in from at least one source (fixture/replay at minimum); matching; delivery via email **and** Slack through a shared channel interface; an admin view | `alerts/`, `worldalert/`, `templates/` | 4 | done: G3 passed with changes (R-015–R-020, C-026–C-027) |
| M4 | Tests and a verification loop: automated tests plus one end-to-end demo command (event in, rule matched, notification out on both channels), runnable offline | `tests/`, `scripts/demo.sh`, `scripts/verify.sh` | 4 | done: 485 tests incl. `tests/blackbox/` (from the spec alone), property-based, multi-process; branch coverage 98%; mutation score 89.5%; `verify.sh` = definition of done (D-024, C-028–C-033); 490 tests after D-026 |
| M5 | README: setup, run, demo, known limitations, "what I'd do next" (the level-up path from P3) | `README.md` §2 | 5 | done: `e041017`; setup, walkthrough and demo steps rerun from a clean clone (C-036) |

## Later / level-ups

Anything considered but cut from the MVP goes here, with a pointer to the D-entry that cut it. Filled in from P3.

Cut in phase 1 (designs get sketched in P3):

- Personal relevance filters (keywords, regions, symbols, own thresholds) as extra relevance checks after the global importance rule (D-009 addendum)
- Real news and market providers; live USGS fetch is in the MVP behind an env flag (D-015). Full cost/trigger table: P2 §5a
- LLM-based importance or relevance scoring (D-009)
- Manual override of a single event by an admin: suppress or promote (D-009)
- Digests, cooldowns, quiet hours (D-013 / A6)
- Slack app with OAuth and per-user DMs (D-013 / A7)
- Queue-based delivery with durable retries (D-013 / A8)
- Runtime channel/source configuration by admins (D-011, D-013 / A12)
- Production auth / SSO (D-013 / A13)
- Multi-tenancy, public sign-up, email compliance (D-010, D-013 / A11)
- Streaming/push ingestion instead of polling (D-013 / A5)
- Cross-source event dedup (P2 §5)

Found during the build:

- Move email config from `EMAIL_BACKEND` to Django 6.1's `MAILERS` (pending deprecation, C-019)
- Escape Slack mrkdwn (`& < >`, `<!channel>`) in event text once real feeds are added (R-020, C-026)
- Duplicate-alert check is form-level only; add a DB constraint if alerts are ever created elsewhere (R-018, C-026)

Level-up tiers L1–L10 (what each builds on, change needed, estimate): P3 §4. Highlights: L6 move to a worker + queue (A3) via the DB hand-off (D-017), L10 admin dashboard summary.
