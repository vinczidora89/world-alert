#!/usr/bin/env bash
# The definition of "done" (D-024, CLAUDE.md): a task is finished only when this script exits 0.
# Runs every step (does not stop at the first failure) and prints a summary. Offline; never touches db.sqlite3.
#
#   scripts/verify.sh           all steps
#   VERIFY_SKIP_DEMO=1 ...      skip the demo step (only for quick local loops; never to declare "done")
set -uo pipefail
cd "$(dirname "$0")/.."

declare -a NAMES=() RESULTS=()
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

step() {  # step "<name>" <command...>
    local name="$1"; shift
    printf '\n== %s\n' "$name"
    if "$@"; then RESULTS+=("PASS"); else RESULTS+=("FAIL"); fi
    NAMES+=("$name")
}

deploy_check() {
    # Production settings audit with DEBUG off, for a fully opted-in HTTPS deployment. The HSTS values are set
    # here only because they belong to the deployment (TLS setup); every other deploy warning must be fixed in
    # settings (C-028 f, C-029, C-032).
    DJANGO_DEBUG=False \
    DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')" \
    DJANGO_SECURE_HSTS_SECONDS=31536000 \
    DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=True \
    DJANGO_SECURE_HSTS_PRELOAD=True \
    WORLD_ALERT_DB="$tmp/deploy.sqlite3" \
        uv run python manage.py check --deploy --fail-level WARNING
}

scrub_repo() {
    # Every file that git would commit: tracked plus untracked, minus .gitignore'd ones.
    git ls-files -z --cached --others --exclude-standard | xargs -0 uv run python scripts/scrub.py --check
}

step "lockfile in sync (uv sync --locked)"     uv sync --locked --quiet
step "lint (ruff)"                             uv run ruff check .
step "security lint (bandit)"                  uv run bandit -q -c pyproject.toml -r alerts worldalert
step "tests + branch coverage >= 95%"          uv run pytest -q -p no:cacheprovider \
                                                   --cov=alerts --cov=worldalert --cov-branch \
                                                   --cov-report=term:skip-covered --cov-fail-under=95
step "django system check"                     uv run python manage.py check --fail-level WARNING
step "migrations match models"                 uv run python manage.py makemigrations --check --dry-run
step "deploy settings (DEBUG off)"             deploy_check
step "openspec validate --strict"              env OPENSPEC_TELEMETRY=0 openspec validate add-world-alert-mvp --strict
step "secret scrubber (all committable files)" scrub_repo
if [[ "${VERIFY_SKIP_DEMO:-0}" != "1" ]]; then
    step "offline demo (scripts/demo.sh)"      scripts/demo.sh
fi

printf '\n== summary\n'
fail=0
for i in "${!NAMES[@]}"; do
    printf '%-4s  %s\n' "${RESULTS[$i]}" "${NAMES[$i]}"
    [[ "${RESULTS[$i]}" == "PASS" ]] || fail=1
done
if [[ "${VERIFY_SKIP_DEMO:-0}" == "1" ]]; then
    echo "NOTE  demo skipped (VERIFY_SKIP_DEMO=1): this run does not count as verified"
    fail=1
fi
if (( fail )); then echo "VERIFY: FAILED"; exit 1; fi
echo "VERIFY: PASSED"
