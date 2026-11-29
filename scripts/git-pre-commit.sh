#!/usr/bin/env bash
# Git pre-commit guard: refuse to commit staged files containing secrets / personal data.
# Install: ln -sf ../../scripts/git-pre-commit.sh .git/hooks/pre-commit
# Bypass deliberately (after checking!): git commit --no-verify
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
mapfile -t files < <(git diff --cached --name-only --diff-filter=ACM)
[ ${#files[@]} -eq 0 ] && exit 0
cd "$ROOT"
if ! python3 scripts/scrub.py --check "${files[@]}"; then
  echo "pre-commit: possible secrets/personal data above. Run: python3 scripts/scrub.py --fix <files> && git add <files>" >&2
  exit 1
fi
