#!/usr/bin/env bash
# UserPromptSubmit hook: append each user prompt to prompts/prompt-log.md.
# Must print nothing to stdout (stdout of this hook is added to Claude's context).
set -euo pipefail
ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
LOG="$ROOT/prompts/prompt-log.md"
mkdir -p "$(dirname "$LOG")"

input="$(cat)"
sid="$(jq -r '.session_id // "unknown"' <<<"$input")"
prompt="$(jq -r '.prompt // ""' <<<"$input")"
[ -z "$prompt" ] && exit 0

[ -f "$LOG" ] || printf '# Prompt log\n\nEvery prompt typed into Claude Code in this project, appended automatically by `scripts/hooks/log-prompt.sh`. Full transcripts (including AI responses and tool calls) are in `prompts/transcripts/`.\n' >"$LOG"

{
  printf '\n## %s · session `%s`\n\n' "$(date -u +'%Y-%m-%d %H:%M:%S UTC')" "${sid:0:8}"
  printf '%s\n' "$prompt" | sed 's/^/> /'
} >>"$LOG"

python3 "$ROOT/scripts/scrub.py" --fix "$LOG" >/dev/null 2>&1 || true
