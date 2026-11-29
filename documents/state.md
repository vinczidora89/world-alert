# State

_Overwritten each session. Last updated: 2026-11-29._

## Phase

4: Build, **done, G3 passed with changes, plus test hardening (D-024)**. Build 2026-11-29 15:08–15:45; G3 and triage to 16:35; test hardening 16:40–17:50. `scripts/verify.sh` → `VERIFY: PASSED`. Committed as the "G3" milestone commit (`git log --grep "^G3:"`). **Paused at the user's request**; next: phase 5.

## Done

- Phases 0–3 committed (harness `0aa1b63`, G1 `7ea0254`, G2 `c092895`); see the D-, R- and C-entries up to C-018
- Phase 4 build, 2026-11-29 15:08–15:45 (≈37m against the ≈3h15m estimate; no cuts needed):
  - groups F1–F7 done by the coder, each re-verified by the main session from files and real runs (C-019–C-025)
  - fixes the main session made:
    - SourceSetting sync for an explicit source list (C-021)
    - email subject format aligned with design §4 (C-022)
    - redundant mail setting removed from a test (C-024)
    - demo destinations now go through channel validation (C-025)
  - the main session's own mistake: one manual run POSTed to real Slack (C-022)
  - empty coder hand-backs (C-020, C-023) → the coder, reviewer and planner definitions now require the report as the final message (C-024); group 7 then reported in full
  - `scripts/demo.sh` runs clean, offline, exit 0

- G3: reviewer R-015–R-020 (APPROVE WITH CHANGES), all triaged (C-026):
  - 5 fixed: R-017 in a modified form, proxy bypass for loopback only
  - R-020 deferred to the level-ups
  - the reviewer's "scrubber clean" claim was wrong; the user chose an inline `# scrub: allow` marker, `.py` only (C-027)
- State at G3 (before test hardening): `pytest` 184 passed; `check` and `makemigrations --check` clean; `scripts/demo.sh` exit 0; scrubber 0 findings on all paths

- Test hardening after G3 (user request, D-024/D-025, task group 8, C-028–C-033):
  - gap analysis: 12 gaps, 4 of them real bugs (admin action open to view-only staff, address leak in mail errors, missing deploy settings, Slack non-443 port), plus one design gap (a malformed item blocked its whole feed) → per-item isolation, D-025
  - property-based tests (Hypothesis) and a real multi-process dispatch test: no code bugs; R-006 holds under contention
  - black-box tests from the spec alone (isolation audited from the agent's transcript): 2 spec violations (`Message` fields, the masked form in errors), spec gaps and post-G3 spec drift, all fixed
  - mutation testing (mutmut): 79% → 89.5% killed. It found a vacuous R-017 test, 5 assertion gaps and 2 latent defects. The 88 survivors are all equivalent.
  - ruff and bandit pinned and clean; bandit B310 led to the USGS URL scheme rule
  - `scripts/verify.sh` (10 steps) + CLAUDE.md "Definition of done" (also in the coder definition, G3 and the submission check)
- Tests 184 → 485, branch coverage 96% → 98%
- Milestone commit "G3": build + G3 + test hardening (pre-commit scrubber: 0 findings)

- Phase 5 (started 2026-11-29): manual UI walkthrough on a throwaway DB found that the admin source list was empty on a fresh install (C-034). Fixed with a `post_migrate` sync (D-026). `scripts/verify.sh` → `VERIFY: PASSED`, 490 tests. Not committed yet.

## Next

1. Phase 5: full README (M5: setup, run, demo, verify, known limitations, the level-up path), noting:
   - `SECURE_SSL_REDIRECT` behind a TLS proxy needs `SECURE_PROXY_SSL_HEADER` (C-029)
   - the HSTS env settings (C-032)
   - mutation testing is rerun by hand (CLAUDE.md)
2. Tick `deliverables.md`; submission check = `scripts/verify.sh` + the README from a clean checkout, logged as a C-entry

## Open questions

- _(none)_
