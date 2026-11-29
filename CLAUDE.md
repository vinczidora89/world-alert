# World Alert: working rules

## What this project is

A take-home task. We turn a vague product brief (`documents/originalBrief.md`) into a plan and a working MVP, using AI agents.
The full task is in `documents/fullTask.md` (local only, gitignored on purpose).

**The evaluators grade the process, not the product.** Their criteria:
- how the problem was framed
- what was decided and why
- where the AI was wrong and how that was caught
- how output was validated

So a decision or correction that isn't written down doesn't count. Code is evidence; the docs are the submission.

## Start and end of every session

- **Start:** read `documents/state.md`, then the latest entries in `documents/decisions-product.md`, `documents/decisions-process.md` and `documents/ai-review-log.md`. Don't re-derive or re-argue what is already decided there.
- **End** (or before `/clear` / compaction): update `documents/state.md` with the current phase, what was done, open questions, and the next step.

## Sources of truth (highest first)

1. `documents/originalBrief.md`: the PM's words. Never edit it.
2. `documents/decisions-product.md` (what is built) and `documents/decisions-process.md` (how we work): accepted decisions and assumptions.
3. Plans and specs (`documents/planning/`, `openspec/`).
4. Code.

If a lower level contradicts a higher one, stop and flag it. Don't quietly pick one.

## Documents and their jobs

| File | Kind | Content |
|---|---|---|
| `documents/state.md` | Overwritten | Current phase, progress, next steps, open questions |
| `documents/decisions-product.md` | Append-only | Product `D-###` decisions and assumptions (scope, data, architecture, stack), each with the options considered and why |
| `documents/decisions-process.md` | Append-only | Process `D-###` decisions (tooling, agents, gates, budget, workflow). Numbering is shared with the product file (D-014) |
| `documents/ai-review-log.md` | Append-only | `C-###` corrections and `R-###` review findings: where AI output was wrong, how it was caught, what was done |
| `documents/deliverables.md` | Living | What we will hand in, with status per item |
| `documents/planning/` | Working docs | Analysis, option comparisons, drafts. Rejected drafts stay, marked `REJECTED`, not deleted |
| `prompts/` | Automatic | Prompt log and transcripts (hooks). Prompts used in other tools go to `prompts/external/` by hand |

## Correction logging (mandatory)

Append a `C-###` entry to `documents/ai-review-log.md` **at the moment it happens** whenever:
- the user rejects, corrects or redirects AI output (caught by: human)
- the main session finds an error in its own or a subagent's output: hallucinated API/library/CLI flag, a failing test, a wrong assumption, scope creep, a plausible-but-wrong claim (caught by: self, test, docs, run)
- a reviewer finding is **accepted or rejected** (link the `R-###` entry, note the triage outcome)
- a check is run that *confirms* something non-obvious (e.g. "verified Slack webhook payload format against docs"). Passed checks are evidence too.

Format: see the template at the top of `documents/ai-review-log.md`. Be concrete: quote the wrong output, name the check, link the commit or file. Don't batch these up for later; reconstructed logs are worthless.

## Decision logging

Add a `D-###` entry to `documents/decisions-product.md` (what is built) or `documents/decisions-process.md` (how we work) for:
- any choice between real alternatives (stack, data source, scope cut, architecture)
- any assumption filling a gap in the brief

List the options considered, the choice, the reason, and what would make us revisit it. Take the next free number across *both* files. Superseded decisions get `Status: superseded by D-###` and are not deleted.

## Working rules

- **Verify, don't trust.** Library APIs, CLI flags, external API formats and versions are checked against docs, `--help` or an actual run before being relied on. If unverified, say so explicitly in the doc or code comment.
- **Scope discipline.** Build the agreed MVP from `documents/deliverables.md`. Ideas beyond it go to the "Later / level-ups" list, not into code.
- **Runs without secrets.** The demo and tests must work offline with fixture event sources and fake/local channels (console/Mailpit for email, mock webhook for Slack). Real integrations are optional and env-gated.
- **Show the evidence.** When claiming something works, include the command and its real output. Never claim tests pass without running them.
- **Dates** are absolute (YYYY-MM-DD), never "yesterday" or "tomorrow".

## Definition of done

**A task is finished only when `scripts/verify.sh` exits 0 and prints `VERIFY: PASSED`** (D-024). That applies to every code or test task, every coder group, every gate (G3) and the submission check. If verify fails, the task is not done: fix it, or report what fails and why. Don't redefine "done".

- verify runs: lockfile check, ruff, bandit, the full test suite (incl. `tests/blackbox/`) with a branch-coverage floor of 95%, Django checks, migrations, the deploy-settings audit with DEBUG off, `openspec validate --strict`, the secret scrubber over every committable file, and the offline demo
- paste the summary block (the `== summary` lines plus the final line) as evidence when claiming done
- `VERIFY_SKIP_DEMO=1` exists only for quick local loops; such a run never counts as done
- never weaken verify to make it pass (lower the coverage floor, skip a step, add `noqa`/`nosec`/`# scrub: allow` without a stated reason). A change to verify itself is a process decision: add a D-entry
- mutation testing (`uv run mutmut run`) is deliberately not part of verify (too slow). Rerun it when core logic changes (masking, validation, importance, dispatch, mappings)

## Agents and review gates

The main session is the orchestrator. It talks to the user, triages findings, keeps the logs and commits.

**Planning (phases 1–2) happens in the main session, in dialogue with the user, not in a subagent** (D-007). The user's prompts are the evidence of how the AI was directed, and a subagent would hide that steering in its own transcript.

| Agent | Role | Writes |
|---|---|---|
| `planner` | Bounded drafting jobs only, once direction is agreed in the main session: e.g. the OpenSpec proposal, or a specific option comparison | `documents/planning/`, `openspec/changes/` |
| `coder` | Implements the OpenSpec change(s), with tests | source, tests, `tasks.md` checkboxes |
| `reviewer` | Independent check against the brief and decisions. Fresh context, read-only except the review log | `R-###` entries in `documents/ai-review-log.md` |

**Review gates.** The reviewer runs only at these three points:

| Gate | When | Reviewer checks |
|---|---|---|
| G1 Scope | Assumptions + feature tiers + MVP proposal drafted | Brief coverage, unjustified assumptions, missing obvious concerns, is the MVP doable in time |
| G2 Design | OpenSpec change drafted (its `design.md` is the architecture doc), before any code | Consistency with D-entries, extensibility for channels, testability, task breakdown |
| G3 Build | Once, after the whole MVP is implemented, before the build commit | Spec vs code, tests real and passing (reviewer runs `scripts/verify.sh`), shortcuts, hardcoding, security basics |

**Submission check** (no agent): before the final commit, the main session runs `scripts/verify.sh` and the README from a clean checkout, ticks off `deliverables.md`, checks the logs against git history, and logs the result as a `C-###` entry.

**OpenSpec, kept light:** one change for the MVP (two at most), `openspec validate` once before G2, no `archive`.

Gate procedure:
1. The main session calls the `reviewer` with the gate name, the artifacts to review, and the relevant D-entries.
2. The reviewer logs `R-###` findings and a verdict: `APPROVE`, `APPROVE WITH CHANGES` or `REJECT`.
3. The main session triages every finding (accept/reject, with a reason) and logs the outcome as a `C-###` entry. The reviewer is also an AI and can be wrong.
4. Big findings or real disagreements go to the user before acting.
5. One review round per gate. A second round only for blockers. After that, the user decides. (The budget is about 8h, see D-006.)

Small fixes between gates need no review, but corrections still get logged.

## Git

- Commit at each milestone: harness, G1, G2, G3, submission. Use meaningful messages: `<phase>: <what> (<gate/decision refs>)`.
- Update `state.md` in the same commit.
- A pre-commit hook runs `scripts/scrub.py --check` on staged files. Fix findings with `--fix`; never use `--no-verify` without asking the user.
- Don't commit or push unless the user asks.

## Layout

```
documents/   brief, task, state, decisions, ai-review-log, deliverables, planning/
prompts/     prompt-log.md, transcripts/, external/   (hooks fill the first two)
scripts/     scrub.py, hooks/, git-pre-commit.sh
openspec/    specs and changes (created in phase 3 with `openspec init`)
.claude/     settings.json (hooks), agents/
```
