#!/usr/bin/env python3
"""Find and redact personal data / secrets before they get committed.

Usage:
  scripts/scrub.py --check [PATH ...]   report findings, exit 1 if any
  scripts/scrub.py --fix   [PATH ...]   redact in place
Default PATH is prompts/. Directories are walked recursively.

.jsonl files are parsed line by line, so redaction keeps them valid JSON.
Nothing personal is hardcoded here: the home directory is read at runtime.
"""
import json
import os
import re
import sys
from pathlib import Path

HOME = os.path.expanduser("~")
HOME_DASHED = HOME.replace("/", "-")  # as used in ~/.claude/projects/<dir>

# Allowed: known service addresses, and domains reserved for documentation/tests
# (RFC 2606 / RFC 6761): example.com/.net/.org incl. subdomains, and the TLDs
# .example, .test, .invalid. Real provider domains (e.g. gmail.com) are never allowed.
EMAIL_ALLOW = re.compile(
    r"^(noreply@anthropic\.com|git@github\.com|.*@users\.noreply\.github\.com"
    r"|.*@([a-z0-9\-]+\.)*example\.(com|net|org)"
    r"|.*@([a-z0-9\-]+\.)*[a-z0-9\-]+\.(example|test|invalid))$",
    re.I,
)

# (kind, regex, replacement). Replacement may use groups.
PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED_PRIVATE_KEY]"),
    ("anthropic-key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"), "[REDACTED_API_KEY]"),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}"), "[REDACTED_API_KEY]"),
    ("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}"), "[REDACTED_SLACK_TOKEN]"),
    # All-zero workspace/bot ids (T000…/B000…) are documentation placeholders, not secrets.
    ("slack-webhook", re.compile(r"https://hooks\.slack\.com/services/(?!T0+/B0+/)[A-Za-z0-9/_\-]+"), "https://hooks.slack.com/services/[REDACTED]"),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,})"), "[REDACTED_GITHUB_TOKEN]"),
    ("assigned-secret", re.compile(
        r"(?i)((?:api[_\-]?key|secret|password|passwd|auth[_\-]?token|access[_\-]?token|smtp[_\-]?pass)[\"']?\s*[=:]\s*[\"']?)(?!\[REDACTED)([^\s\"'`]{8,})"),
        r"\1[REDACTED]"),
    ("home-path", re.compile(re.escape(HOME) + r"(?=/|\b)"), "~"),
    ("home-path", re.compile(re.escape(HOME_DASHED) + r"(?=-|\b)"), "-HOME"),
]
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# JSON keys whose values are always redacted (account identifiers in transcripts).
ALLOW_MARKER = "# scrub: allow"

SENSITIVE_KEYS = {"accountUuid", "organizationUuid", "userEmail", "email", "userID", "userId"}


def scrub_text(s, findings):
    for kind, rx, repl in PATTERNS:
        if kind == "home-path" and not HOME.strip("/"):
            continue
        s, n = rx.subn(repl, s)
        if n:
            findings.append((kind, n))

    def email_sub(m):
        if EMAIL_ALLOW.match(m.group(0)):
            return m.group(0)
        findings.append(("email", 1))
        return "[REDACTED_EMAIL]"

    return EMAIL_RE.sub(email_sub, s)


def scrub_json(o, findings):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k in SENSITIVE_KEYS and isinstance(v, str) and v and not v.startswith("[REDACTED"):
                findings.append((f"key:{k}", 1))
                out[k] = "[REDACTED]"
            else:
                out[k] = scrub_json(v, findings)
        return out
    if isinstance(o, list):
        return [scrub_json(x, findings) for x in o]
    if isinstance(o, str):
        return scrub_text(o, findings)
    return o


def process(path, fix):
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []  # binary / unreadable: skip
    findings = []
    if path.suffix == ".jsonl":
        out_lines = []
        for i, line in enumerate(text.splitlines(), 1):
            f = []
            try:
                new = json.dumps(scrub_json(json.loads(line), f), ensure_ascii=False)
            except json.JSONDecodeError:
                new = scrub_text(line, f)
            findings += [(i, k, n) for k, n in f]
            out_lines.append(new if f else line)
        new_text = "\n".join(out_lines) + ("\n" if text.endswith("\n") else "")
    else:
        new_text_lines = []
        for i, line in enumerate(text.split("\n"), 1):
            # Deliberate test placeholders: a Python line ending in the marker is skipped (C-027).
            # Only for .py files, so transcripts and docs (where real secrets get pasted) stay fully scrubbed.
            if path.suffix == ".py" and line.rstrip().endswith(ALLOW_MARKER):
                new_text_lines.append(line)
                continue
            f = []
            new_text_lines.append(scrub_text(line, f))
            findings += [(i, k, n) for k, n in f]
        new_text = "\n".join(new_text_lines)
        # multi-line private keys
        f = []
        new_text = PATTERNS[0][1].sub(lambda m: (f.append(1), PATTERNS[0][2])[1], new_text)
        findings += [(0, "private-key", 1) for _ in f]
    if fix and findings and new_text != text:
        path.write_text(new_text, encoding="utf-8")
    return findings


def iter_files(paths):
    for p in paths:
        p = Path(p)
        if p.is_dir():
            yield from (f for f in sorted(p.rglob("*")) if f.is_file() and ".git" not in f.parts)
        elif p.is_file():
            yield p


def main(argv):
    mode = None
    paths = []
    for a in argv:
        if a in ("--check", "--fix"):
            mode = a
        else:
            paths.append(a)
    if mode is None:
        print(__doc__)
        return 2
    total = 0
    for f in iter_files(paths or ["prompts"]):
        if f.resolve() == Path(__file__).resolve():
            continue  # don't flag our own regexes
        for line, kind, n in process(f, mode == "--fix"):
            total += n
            print(f"{f}:{line}: {kind} x{n}")
    verb = "redacted" if mode == "--fix" else "found"
    print(f"scrub: {total} item(s) {verb}", file=sys.stderr)
    return 1 if (mode == "--check" and total) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
