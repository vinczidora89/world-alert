#!/usr/bin/env bash
# SessionEnd hook: copy the session transcript (and any subagent transcripts)
# into prompts/transcripts/, then scrub them. Safe to re-run: same session -> same file.
set -euo pipefail
ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
DEST="$ROOT/prompts/transcripts"
mkdir -p "$DEST"

input="$(cat)"
src="$(jq -r '.transcript_path // ""' <<<"$input")"
sid="$(jq -r '.session_id // ""' <<<"$input")"
src="${src/#\~/$HOME}"
[ -n "$src" ] && [ -f "$src" ] || exit 0
[ -n "$sid" ] || sid="$(basename "$src" .jsonl)"

# Reuse an existing file for this session (resumed sessions), else date-prefix it.
# No `| head` pipes here: under pipefail, head closing the pipe SIGPIPEs the producer
# on large transcripts and set -e aborts the script (C-004).
existing=""
for f in "$DEST"/*_"${sid}".jsonl; do [ -f "$f" ] && { existing="$f"; break; }; done
if [ -n "$existing" ]; then
  name="$(basename "$existing" .jsonl)"
else
  first_ts="$(jq -rn 'first(inputs | select(.timestamp) | .timestamp) // ""' "$src" 2>/dev/null || true)"
  first_ts="${first_ts:0:10}"
  name="${first_ts:-$(date -u +%F)}_${sid}"
fi
cp "$src" "$DEST/$name.jsonl"

# Subagent transcripts live next to the session file in <session-id>/subagents/.
subdir="$(dirname "$src")/$sid/subagents"
if [ -d "$subdir" ]; then
  mkdir -p "$DEST/${name}_subagents"
  # .meta.json records agent type and model (evidence for D-005).
  for f in "$subdir"/*.jsonl "$subdir"/*.meta.json; do [ -f "$f" ] && cp "$f" "$DEST/${name}_subagents/"; done
fi

python3 "$ROOT/scripts/scrub.py" --fix "$DEST" >/dev/null 2>&1 || true
