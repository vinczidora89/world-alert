# Decision log: process

Append-only. Superseded entries stay, with their status changed.

**Scope:** how the work is done: tooling, harness, agents, review gates, budget, workflow, documentation structure.

**Numbering is shared** with `decisions-product.md`: one `D-###` sequence across both files, so references elsewhere stay valid. Before adding an entry, take the next free number across *both* files.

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

## D-001 · Claude Code as the primary AI tool, with a project harness
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: The task allows any AI tooling and grades how the AI was directed.
- Options: chat-only (ChatGPT/claude.ai) / IDE assistant / Claude Code with repo-level rules, agents and hooks
- Decision: Claude Code with `CLAUDE.md`, a state file carried across sessions, project subagents and review gates.
- Why: The process is captured in the repo itself (rules, transcripts, logs). Subagents allow an independent review. Session state survives `/clear`.
- Revisit if: the harness overhead goes past the ≤2h timebox.
- Decided by: user


## D-002 · Prompt history captured automatically by hooks and scrubbed
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: The submission must contain all prompts used. Manual `/export` is easy to forget. Raw transcripts contain personal data (email, account IDs, home path).
- Options: manual `/export` / third-party exporter (SpecStory, claude-code-log) / Claude Code hooks
- Decision:
  - a `UserPromptSubmit` hook writes `prompts/prompt-log.md`
  - a `SessionEnd` hook copies the transcripts to `prompts/transcripts/`
  - `scripts/scrub.py` redacts both, and a git pre-commit hook blocks unscrubbed commits
- Why: Automatic, no extra dependency, and it keeps both a readable list of prompts and the full record.
- Revisit if: the hooks fail to fire (check after each session), or the evaluators would prefer a rendered format. A JSONL → Markdown renderer could be added then.
- Decided by: AI proposal accepted by user


## D-003 · OpenSpec for the implementation phase
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: The implementation needs to be planned in reviewable units, with a written spec the code can be checked against.
- Options: ad-hoc task list / OpenSpec (proposal → tasks → implement → archive) / other spec tool
- Decision: OpenSpec (CLI v2.2.0 installed). `openspec init` runs at the start of phase 3.
- Why: Each change is a reviewable unit for gates G2 and G3, and the spec deltas give the reviewer something concrete to check code against.
- Revisit if: the ceremony costs more time than it saves at this scale.
- Amended by D-007: one change for the MVP, `validate` once, no `archive`; `design.md` is the architecture doc.
- Decided by: user


## D-004 · Three agents, with review at gates rather than every step
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: An independent review produces the validation evidence the evaluators want, but reviewing every step would eat the 24h budget.
- Options: no subagents / review every step / review at milestone gates G1–G4
- Decision: `planner`, `coder` and `reviewer` agents. The main session orchestrates and triages. The reviewer runs at G1 scope, G2 design, G3 after each change and G4 submission, with at most two rounds per gate (later reduced to one, D-006).
- Why: Review effort goes where errors are expensive (scope, design, merged code). The reviewer's own findings get triaged, because it is an AI too.
- Revisit if: gates turn into rubber stamps (no findings), or they block progress.
- Amended by D-006: one review round per gate (second only for blockers).
- Amended by D-007: three gates (G3 once for the whole MVP; the submission check is a checklist, not an agent); planning runs in the main session.
- Decided by: user (structure); AI proposal accepted by user (gate details)


## D-005 · Fixed models per agent: coder on Sonnet, planner and reviewer on Opus
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: All agents inherited the main session's model. The coder implements specs that have already passed G2 review, so the hard reasoning is upstream.
- Options: all inherit (Opus) / coder Sonnet / coder Haiku
- Decision: `coder` is pinned to `sonnet`. `planner` and `reviewer` are pinned to `opus`, so they stay on Opus even if the main session's model changes.
- Why:
  - Implementing a reviewed spec is well-bounded work.
  - Sonnet is faster and cheaper over the longest, most iterative phase.
  - An Opus reviewer checking Sonnet code adds model diversity, so errors are less likely to be shared between author and checker.
  - Haiku was rejected: the risk to test quality and edge-case handling would cost more in triage than it saves.
- Revisit if: G3 reviews keep finding Sonnet-quality problems (shallow tests, spec drift). A single hard change can be run on Opus through a per-call override, without changing this default.
- Decided by: user (direction); AI proposal accepted (Sonnet over Haiku, pinning the other two)


## D-006 · Working budget ~8h, not 24h
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: The deadline is 24h, but only about 8 hours of real working time are available. The original timeboxes assumed about 22h.
- Options: keep the 24h plan and cut later / re-plan now for 8h
- Decision: Re-plan now:

  | Phase | Time |
  |---|---|
  | Harness | 0.5h |
  | Understand | 1h |
  | Options and scope (G1) | 1.5h |
  | Design (G2) | 1h |
  | Build (G3) | 3h |
  | Wrap-up (G4) | 0.5h |
  | Buffer | 0.5h |

  What follows:
  - MVP sized for about 3h of build (2–3 OpenSpec changes at most)
  - one review round per gate, a second only for blockers (amends D-004)
  - docs written as we go
- Why: Planning stays the largest share (3.5h vs 3h build), matching the user's preference for well-reasoned over polished. Cutting now avoids a half-built MVP later.
- Revisit if: more time becomes available. Spend it on the level-ups designed in P3, not on polishing.
- Decided by: user (budget, harness and wrap-up cuts); AI proposal accepted (split of the remaining hours, review rounds)


## D-007 · Leaner workflow for the 8h budget
- Date: 2026-11-29 · Phase: 0 · Status: accepted (amends D-003, D-004)
- Context: The harness was designed before the cut to an 8h budget (D-006). An AI review of it (requested by the user) flagged several parts as heavier than the task needs.
- Options: keep as designed / trim the specific overhead
- Decision:
  1. **Planning (phases 1–2) runs in the main session**, in dialogue with the user. `planner` is only used for bounded drafting jobs, such as the OpenSpec proposal.
  2. **Three reviewer gates:** G1 scope, G2 design, and G3 once for the whole MVP (no longer per change). The final submission check becomes a checklist the main session runs and logs, with no agent.
  3. **Light OpenSpec:** one change for the MVP (two at most), `validate` once before G2, no `archive`. The change's `design.md` is the architecture deliverable (M1); there is no separate architecture doc.
- Why:
  - (1) The user's prompts are the evidence of how the AI was directed, and a subagent would hide that steering in its own transcript. Option exploration also needs back-and-forth, which a background agent can't provide.
  - (2) With one or two small changes, reviewing each change costs more than it catches.
  - (3) It avoids writing the same design twice.
- Revisit if: the build grows past one change, then consider a G3 review per change. Or if the main-session context gets too long during planning, then delegate a bounded part to `planner`.
- Decided by: AI proposal accepted by user


## D-008 · No extra skills installed
- Date: 2026-11-29 · Phase: 0 · Status: accepted
- Context: The original plan included finding and adding useful skills.
- Options: search and vet community skills / use only the built-ins
- Decision: Skip the search. Use the built-ins where useful: `/code-review` and `/simplify` as extra checks next to the reviewer, and `run` to drive the app.
- Why:
  - No known skill would speed up a small alerting app enough to pay for 15–30 min of searching and vetting within the 0.5h harness timebox.
  - Third-party skills run with full permissions, so they would need a careful read first.
- Revisit if: a specific need shows up during the build (e.g. frontend design help for the admin view).
- Decided by: AI proposal accepted by user


## D-014 · Decision log split into process and product files
- Date: 2026-11-29 · Phase: 1 · Status: accepted
- Context: The single `decisions.md` mixed harness and workflow choices (D-001–D-008) with product choices (D-009–D-013). The user found it noisy and asked for a process/product split, mirroring `deliverables.md`.
- Options: keep one file, adding an index with a type column / split with separate prefixes (e.g. `PD-`/`D-`) / split with one shared `D-###` sequence
- Decision: split into `decisions-process.md` and `decisions-product.md` with **one shared numbering sequence**. Entries were moved verbatim; none were renumbered or rewritten.
- Why: Each file reads at one level. Separate prefixes would have broken every existing reference in CLAUDE.md, the review log, P2 and `deliverables.md`. The cost of shared numbering is checking both files for the next free number, which is noted in both headers.
- Revisit if: a decision clearly belongs to both levels. Put it where it is mainly applied and cross-link it from the other file.
- Decided by: user (split); AI (shared numbering, to keep references valid)

## D-020 · OpenSpec initialised without tool integrations, telemetry off
- Date: 2026-11-29 · Phase: 3 · Status: accepted
- Context: `openspec init` can install slash commands and skills for coding agents (`--tools`), and the CLI collects anonymous usage stats by default (C-014).
- Options: `--tools claude` (OpenSpec skills/commands in `.claude/`) / `--tools none` (CLI and files only)
- Decision: `--tools none`, with `OPENSPEC_TELEMETRY=0` on every OpenSpec command.
- Why: consistent with D-008 (no extra skills). The agents only need the files and `openspec validate`, and CLAUDE.md already defines the workflow. Telemetry is off because the project rules say no project details go to outside services without the user asking.
- Revisit if: the coder struggles with the OpenSpec file format. Then add `--tools claude` for its templates.
- Decided by: AI (minor), consistent with D-008

## D-024 · Test hardening after G3, and a verify gate for "done"
- Date: 2026-11-29 · Phase: 4 · Status: accepted
- Context: after G3, the user asked for more time on testing: uncovered failure paths, boundaries and security gaps; other test types; independent black-box tests; then a verify script that defines "done". Branch coverage was already 96% (C-028), but every test was written by the agent that wrote the code.
- Options and choices (all approved by the user):
  - Gap tests for 12 found gaps (C-028): **yes**
  - Mutation testing (mutmut): **yes, bounded**. One run on the core modules (masking, Slack validation, importance, dispatch, severity mappings). Every surviving mutant gets a test or a logged reason. Not in the verify script (too slow).
  - Property-based tests (Hypothesis): **yes**, for the security boundaries (validator, masks) and the mappings
  - A real multi-process concurrency test of the dispatch claim: **yes** (it had only been reasoned about: C-022, G3)
  - ruff + bandit: **yes**, in the verify script
  - Browser E2E (Playwright): **no**. The pages are server-rendered with no JS, the Django test client covers the HTTP behaviour, and the demo E2E test covers the whole pipeline.
  - Black-box tests by an isolated agent: **yes**. The agent gets only the OpenSpec change and the brief, copied into an empty scratch directory. Its transcript is checked for reads of the repo. Its tests run unchanged against the implementation first, and each failure is triaged as spec ambiguity, code bug, or test error.
  - `scripts/verify.sh`, and a CLAUDE.md rule that a task is finished only when it passes: **yes**, once the above is in
- Why: coverage shows which lines ran, not whether their results are checked (mutation testing) or whether the tests share the implementer's blind spots (black-box). The security boundaries are where a missed case costs most (Hypothesis). The verify script turns "done" from a claim into a command.
- Revisit if: the suite gets slow enough that the verify script is skipped. Then split it into a fast and a full mode.
- Decided by: user (scope and every option); AI (proposed the options and recommendations)
