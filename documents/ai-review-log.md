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
