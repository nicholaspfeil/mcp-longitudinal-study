"""Detect exposed credentials in a repository's source.

The outcome variable of this study. Everything else records whether things
exist; this records whether they are broken.

Design constraints, all from docs/ -- read these before changing anything here:

  Precision over recall. Published MCP scanners average ~46% precision and
  ~24% recall (MCPZoo, arXiv 2607.11086). In a snapshot paper that is a
  footnote. Here a detector that changes its mind about unchanged code
  manufactures fake "vulnerability appeared" and "vulnerability fixed" events
  that flow straight into the survival curves. Recall we can sacrifice.
  Precision and stability we cannot.

  Determinism. This detector, on this input, must always return this answer --
  forever, not just today. That is why dependency auditing (pip-audit, npm
  audit) is deliberately absent: those compare against a CVE database that
  changes, so untouched code would flip from clean to vulnerable the day a CVE
  is published, recording a "vulnerability appeared" event for code nobody
  edited.

  Never store a credential. This repository is public. Findings record a hash
  of the match, never the match itself.

RULES_VERSION and the re-scan policy (decided 2026-09-13):

  Any change to RULES or ALLOWLIST bumps RULES_VERSION, and the whole history
  is then re-scanned so the series stays comparable. The alternative -- letting
  detector versions be a hard boundary -- would split the study at every rule
  change, and a continuous twelve-month series is the entire product.

  The cost of that choice: we can never lose the ability to re-run. Raw
  snapshots, the panel file, and the ability to fetch any past commit must all
  be preserved indefinitely.

Usage:
    python -m scan.detect PATH_TO_REPO
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

# Bump this on ANY change to RULES, PRIVATE_KEY_BLOCK or ALLOWLIST below, then
# re-scan history.
#
#   1  2026-09-16  first version
#   2  2026-11-10  private keys matched BEGIN..END and fingerprinted on the key
#                  body; v1 matched only the BEGIN line, so every RSA key in the
#                  world shared one fingerprint (session 16)
#   3  2026-11-28  placeholder values dropped (see is_placeholder); Slack rule
#                  tightened to the real token format; every finding labelled
#                  with path_class. Evidence: docs/audits/precision-20261128T225718Z.md
#                  -- v2 matches were ~92% fake (session 18)
RULES_VERSION = 3

# Chosen because each format is unambiguous -- a string matching one of these
# is a credential, not a coincidence.
#
# Deliberately NOT included: `password\s*=`, `api_key\s*=`, and high-entropy
# string detection. They would raise recall and destroy precision, and their
# false positives move when unrelated lines are edited, which manufactures fake
# remediation events.
RULES: dict[str, str] = {
    "aws_access_key_id":  r"AKIA[0-9A-Z]{16}",
    "github_token":       r"ghp_[A-Za-z0-9]{36}",
    "google_api_key":     r"AIza[0-9A-Za-z_-]{35}",
    "stripe_live_key":    r"sk_live_[0-9a-zA-Z]{24}",
    # v3: real Slack tokens are numeric team and user/bot ids, then a long
    # secret. v2's `xox[baprs]-[0-9A-Za-z-]{10,}` matched `xoxb-your-bot-token`
    # and similar: 1,009 of its 1,010 audited matches were fake.
    "slack_token":        r"xox[baprs]-\d{8,14}-\d{8,14}(?:-\d{8,14})?-[A-Za-z0-9]{24,34}(?![A-Za-z0-9])",
}

COMPILED = {name: re.compile(pattern) for name, pattern in RULES.items()}

# Private keys span many lines, so they cannot be one of the line-at-a-time
# RULES above: a pattern given one line never sees the key material below the
# BEGIN line. This one runs over the whole file instead.
#
#   - BEGIN and END must name the same key type (the \1 back-reference).
#   - The body is capped at 10,000 characters so a stray BEGIN in a README can
#     never pair with an unrelated END pages later. A 4096-bit RSA key is ~3,300.
#   - DOTALL lets `.` cross line breaks. It also matches keys written on ONE
#     line with literal backslash-n escapes -- the format of Google
#     service-account JSON files, the most commonly leaked private key of all.
PRIVATE_KEY_RULE = "private_key_block"
PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN ([A-Z ]*)PRIVATE KEY-----(.{0,10000}?)-----END \1PRIVATE KEY-----",
    re.DOTALL,
)

# A real key body is hundreds of base64 characters (the smallest common key,
# Ed25519, is ~64). Fewer than this is a documentation placeholder such as
# "...", "<your key here>" or "MIIE...", not a credential.
MIN_KEY_BODY_CHARS = 60

# Documentation placeholders that match the patterns above but are not real
# credentials. These are stable false positives -- they do not flicker, so they
# would not create fake events, but they would inflate prevalence with a
# constant. Add to this list as they are found; adding here bumps RULES_VERSION.
ALLOWLIST: set[str] = {
    "AKIAIOSFODNN7EXAMPLE",      # AWS's own documentation example
    "AKIAI44QH8DHBEXAMPLE",      # AWS docs, second example
}

# --- Rules version 3: placeholder values (session 18) ------------------------
#
# The allowlist above can't keep up: the v2 audit found thousands of distinct
# fake values (`ghp_xxxx...`, `AKIA1234567890ABCDEF`, `sk_live_your_key_here`).
# So v3 asks a question about the VALUE: does it look typed by a person rather
# than generated by a machine? Real credentials are random. Every check below
# is deterministic and looks only at the matched string, so the same input
# always gets the same answer -- no flicker, no fake events.
#
# Each costs some recall in principle. A random 36-character token contains
# "abcd" (any case) with probability ~1 in 30,000. That loss is stable and
# tiny; the precision gain was ~92% of all matches.
PLACEHOLDER_WORD = re.compile(
    r"example|your|test|fake|dummy|sample|placeholder|redact|xxxx|0000|1234|abcd", re.I)
SEQUENTIAL_RUNS = ("123456", "abcdef", "qwerty")
# Private keys are hundreds of base64 characters: a 4-letter word turns up in
# a real one by chance about 1 time in 250. Only long, unambiguous words there.
PLACEHOLDER_WORD_IN_KEY = re.compile(r"example|placeholder|redacted|dummy|insert|replace", re.I)
TOKEN_PREFIX = re.compile(r"^(AKIA|ghp_|AIza|sk_live_|xox[baprs]-)")


def char_shape(s: str) -> str:
    """Character classes only: 'Ab1-' -> 'Aa9-'."""
    return "".join("A" if c.isupper() else "a" if c.islower() else "9" if c.isdigit()
                   else c for c in s)


def is_low_diversity(body: str) -> bool:
    """'xxxxxxxx', 'AAAA0000AAAA0000': too few distinct characters, or a long run."""
    return len(set(body)) <= 6 or re.search(r"(.)\1{5,}", body) is not None


def is_periodic(body: str) -> bool:
    """'Aa9Aa9Aa9...': classes repeating with period 2 or 3. Generated test data.

    Requires two or more classes, or every all-capitals AWS key (about 1 real
    key in 180) would count as 'period 1'.
    """
    s = char_shape(body)
    if len(s) < 12 or len(set(s)) < 2:
        return False
    return any(s == (s[:p] * len(s))[:len(s)] for p in (2, 3))


def is_placeholder(rule: str, matched: str) -> bool:
    """True if a match is a person-made stand-in, not a credential. v3."""
    if rule == PRIVATE_KEY_RULE:
        # `matched` is the raw block body here; judge the base64 identity.
        identity = private_key_identity(matched)
        return (bool(PLACEHOLDER_WORD_IN_KEY.search(matched))
                or is_low_diversity(identity) or is_periodic(identity))
    body = TOKEN_PREFIX.sub("", matched)
    return (bool(PLACEHOLDER_WORD.search(body)) or is_low_diversity(body)
            or any(run in body.lower() for run in SEQUENTIAL_RUNS) or is_periodic(body))


# Where in the repo a finding sits. Recorded, NOT filtered: a real key pasted
# into a test file is still a leak, but analysis will usually want "source"
# only. Labelling keeps both choices open; dropping would decide it forever.
# Checked in this order; the first match wins.
PATH_CLASSES = [
    ("test", re.compile(
        r"(^|/)(tests?|__tests__|spec|specs|testdata|test-data|fixtures?|__fixtures__"
        r"|__mocks__|mocks?)(/|$)"
        r"|(^|/)test_[^/]*$|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$|_spec\.[a-z]+$", re.I)),
    ("eval", re.compile(r"(^|/)(evals?|benchmarks?|corpus|corpora|datasets?)(/|$)", re.I)),
    ("example", re.compile(r"example|sample|template|dummy|placeholder", re.I)),
]


def path_class(relative_path: str) -> str:
    """'test', 'eval', 'example' or 'source'."""
    for label, pattern in PATH_CLASSES:
        if pattern.search(relative_path):
            return label
    return "source"

# Vendored third-party code. Scanning it would measure npm's and PyPI's
# security and attribute it to this author -- and a finding would "appear" the
# day someone commits the output of `npm install`.
EXCLUDED_DIRS = {
    ".git", "node_modules", "vendor", "venv", ".venv", "env",
    "site-packages", "dist", "build", ".next", "target",
    "__pycache__", ".tox", ".mypy_cache", ".pytest_cache",
}

# Minified bundles and data blobs are slow to scan and are not hand-written
# source. 1 MB is far above any real source file.
MAX_FILE_BYTES = 1_000_000


def iter_source_files(root: Path):
    """Yield every scannable file under root.

    You do not need to modify this. It is the mechanical part: skipping
    vendored directories, oversized files, and anything that is not text.
    """
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in EXCLUDED_DIRS for part in path.parts):
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        yield path


def read_text(path: Path) -> str | None:
    """Read a file as text, or return None if it is binary/unreadable.

    You do not need to modify this. A NUL byte in the first block is the
    standard cheap test for "this is not text".
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    return raw.decode("utf-8", errors="replace")


def fingerprint(matched_text: str) -> str:
    """Hash a matched secret. Identity and redaction in one step.

    You do not need to modify this.

    This is what makes a finding trackable across weeks. Identity must NOT
    include the line number: if someone adds an import above a hardcoded key,
    the key moves from line 40 to line 47 without changing. Keyed on line, that
    reads as one finding fixed and a new one appearing -- two fake events.

    It must also not be the file alone, or two different AWS keys in one file
    would collapse into a single finding.

    And the hash is why the credential itself is never written down. This repo
    is public; committing live keys found in other people's code would be
    indefensible.
    """
    return hashlib.sha256(matched_text.encode("utf-8")).hexdigest()


def private_key_identity(body: str) -> str:
    """The part of a key block that identifies the key: base64 characters only.

    A deliberate normalisation, unlike the line rules, which hash exactly what
    they match. The same key can be stored with LF or CRLF line endings
    (git converts them per machine), indented inside YAML, or escaped as a
    literal backslash-n inside JSON. None of those change the key, and none may
    change its fingerprint, or a checkout on a different OS reads as one key
    fixed and another leaked.

    Literal backslash-n / backslash-r escapes are removed first, before their
    'n' or 'r' could be kept as a base64 character.
    """
    body = body.replace("\\n", "").replace("\\r", "")
    return "".join(re.findall(r"[A-Za-z0-9+/=]", body))


def scan_private_keys(text: str, relative_path: str) -> list[dict]:
    """Find every complete private key block in a whole file. Written by Claude."""
    findings: list[dict] = []
    for match in PRIVATE_KEY_BLOCK.finditer(text):
        identity = private_key_identity(match.group(2))
        if len(identity) < MIN_KEY_BODY_CHARS:
            continue
        if is_placeholder(PRIVATE_KEY_RULE, match.group(2)):
            continue
        findings.append({
            "file": relative_path,
            # Line of the BEGIN marker: count the line breaks before it.
            "line": text.count("\n", 0, match.start()) + 1,
            "rule": PRIVATE_KEY_RULE,
            # Key type plus body, so an RSA and an EC key can never collide.
            "match_sha256": fingerprint(match.group(1) + identity),
            "path_class": path_class(relative_path),
        })
    return findings


def scan_text(text: str, relative_path: str) -> list[dict]:
    """Find every credential in one file's text.

    ---- YOUR JOB. ----

    Contract:
      - `text` is the whole file. `relative_path` is its path relative to the
        repository root, as a string, used only for reporting.
      - Returns a list of finding dicts, each with exactly these keys:

            "file"          relative_path
            "line"          1-based line number where the match starts
            "rule"          the key from RULES that matched
            "match_sha256"  fingerprint() of the matched text
            "path_class"    path_class(relative_path)  (added in v3)

      - Returns an empty list when there is nothing. Never None.
      - v3: matches where is_placeholder() is true are not findings.

    The shape of the work:
      - Walk the file a line at a time. `enumerate(text.splitlines(), 1)` gives
        you (line_number, line) pairs with 1-based numbering.
      - For each line, try every compiled pattern in COMPILED. `.finditer()`
        returns every match in that line, not just the first -- a config file
        can easily hold two keys on one line.
      - Skip any match whose text is in ALLOWLIST.

    Things that are easy to get wrong:
      - A single line can match MORE THAN ONE rule, and a single rule can match
        more than once on a line. Do not stop at the first hit.
      - `line` is recorded for a human investigating later. It is deliberately
        NOT part of the finding's identity -- see fingerprint() above for why
        that distinction is load-bearing.
      - Use match.group(0) for the matched text: that is what gets hashed and
        what gets checked against ALLOWLIST.
      - Do not lowercase, strip, or normalise anything. These patterns are
        case-sensitive on purpose, and normalising is a research decision being
        made by accident.

    Roughly 12 lines.
    """
    findings: list[dict] = []

    for line_number, line in enumerate(text.splitlines(), 1):
        # Every rule against every line: one line can match more than one rule.
        for rule_name, pattern in COMPILED.items():
            # finditer, not search: one rule can match more than once per line.
            for match in pattern.finditer(line):
                matched_text = match.group(0)
                if matched_text in ALLOWLIST:
                    continue
                # v3 (written by Claude, session 18): drop person-made stand-ins.
                if is_placeholder(rule_name, matched_text):
                    continue
                findings.append({
                    "file": relative_path,
                    "line": line_number,
                    "rule": rule_name,
                    "match_sha256": fingerprint(matched_text),
                    "path_class": path_class(relative_path),
                })

    # Rules version 2: multi-line private keys, scanned over the whole file.
    findings.extend(scan_private_keys(text, relative_path))
    return findings


def scan_repo(root: Path) -> list[dict]:
    """Scan every source file in a repository. Mechanical; already written."""
    findings: list[dict] = []
    for path in iter_source_files(root):
        text = read_text(path)
        if text is None:
            continue
        relative = path.relative_to(root).as_posix()
        findings.extend(scan_text(text, relative))
    return findings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", help="path to a checked-out repository")
    parser.add_argument("--json", action="store_true", help="emit JSON lines")
    args = parser.parse_args()

    root = Path(args.repo)
    if not root.is_dir():
        raise SystemExit(f"Not a directory: {root}")

    findings = scan_repo(root)

    if args.json:
        for f in findings:
            print(json.dumps({"rules_version": RULES_VERSION, **f}, ensure_ascii=False))
        return

    scanned = sum(1 for _ in iter_source_files(root))
    print(f"{root.name}: {scanned:,} files scanned, {len(findings)} finding(s)")
    for f in findings:
        print(f"  {f['rule']:<20} {f['file']}:{f['line']}  sha256={f['match_sha256'][:12]}")


if __name__ == "__main__":
    main()
