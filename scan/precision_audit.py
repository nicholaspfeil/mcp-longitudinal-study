"""Precision audit: how many detector findings are real, and which filters fix it.

Session 17. The first full scan (rules v2) flagged 655 repos, mostly fake
keys: test files of secret-redaction tools, `ghp_xxxx...` placeholders, a
loose Slack pattern. Before writing rules v3 we measure, per candidate filter,
how many findings it would remove. Evidence first, then the rule change.

Runs on GitHub Actions ONLY (.github/workflows/precision-audit.yml). It clones
every repo that has a finding, and those repos include attack-example files
that antivirus quarantines. A first version run on a laptop is exactly what
set off Windows Defender on 2026-11-17.

What it never does:
  - print, write or upload a matched string. Each match lives in memory
    long enough to compute yes/no flags, then is dropped;
  - name which repo or file survives the filters. A survivor is a likely
    REAL key, and this repo is public. The report holds totals only.

Output: docs/audits/precision-<stamp>.md
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from scan.detect import (ALLOWLIST, COMPILED, MIN_KEY_BODY_CHARS, PRIVATE_KEY_BLOCK,
                         RULES_VERSION, iter_source_files, private_key_identity, read_text)
from scan.run_scan import (CLONE_TIMEOUT_SECONDS, GIT_ENV, TEMP_PREFIX, WORKERS_PER_SHARD,
                           _force_remove, sweep_leftovers)

# --- Candidate filters. Each is a yes/no question about ONE match. ----------

# Path says it's a test or fixture.
TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs|testdata|test-data|fixtures?|__fixtures__"
    r"|__mocks__|mocks?)(/|$)"
    r"|(^|/)test_[^/]*$|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$|_spec\.[a-z]+$", re.I)
# Path says it's documentation-style example material.
EXAMPLE_PATH = re.compile(r"(example|sample|template|dummy|placeholder)", re.I)
# Path says it's a benchmark or evaluation dataset (the v2 trial's survivors).
EVAL_PATH = re.compile(r"(^|/)(evals?|benchmarks?|corpus|corpora|datasets?)(/|$)", re.I)
# The secret's body itself says it's not real.
PLACEHOLDER_WORD = re.compile(
    r"(example|your|test|fake|dummy|sample|placeholder|redact|xxxx|0000|1234|abcd)", re.I)
# Real Slack tokens: numeric workspace and user/bot ids, then a long secret.
STRICT_SLACK = re.compile(r"^xox[baprs]-\d{8,14}-\d{8,14}(-\d{8,14})?-[A-Za-z0-9]{24,34}$")
PREFIX = re.compile(r"^(AKIA|ghp_|AIza|sk_live_|xox[baprs]-)")


def shape(s: str) -> str:
    """Character classes only: 'Ab1-' -> 'Aa9-'. Reveals nothing secret."""
    return "".join("A" if c.isupper() else "a" if c.islower() else "9" if c.isdigit()
                   else c for c in s)


def low_diversity(body: str) -> bool:
    return len(set(body)) <= 6 or re.search(r"(.)\1{5,}", body) is not None


def sequential(body: str) -> bool:
    b = body.lower()
    return any(seq in b for seq in ("123456", "abcdef", "qwerty"))


def periodic_shape(body: str) -> bool:
    """Generated-looking bodies like 'Ab1Cd2Ef3...' repeat a 2-3 class pattern."""
    s = shape(body)
    return len(s) >= 12 and any(s == (s[:p] * len(s))[:len(s)] for p in (2, 3))


def flags_for(rule: str, rel: str, matched: str, body: str) -> dict:
    """Everything the report needs about one match. `matched` is NOT kept."""
    return {
        "rule": rule,
        "ext": (Path(rel).suffix.lower() or "(none)")[:10],
        "test": bool(TEST_PATH.search(rel)),
        "example": bool(EXAMPLE_PATH.search(rel)),
        "eval": bool(EVAL_PATH.search(rel)),
        "word": bool(PLACEHOLDER_WORD.search(body)),
        "lowdiv": low_diversity(body),
        "seq": sequential(body),
        "periodic": periodic_shape(body),
        "slack_strict": bool(STRICT_SLACK.match(matched)) if rule == "slack_token" else None,
        "shape": shape(matched)[:14],
    }


def audit_one(url: str) -> list[dict] | None:
    """Clone, flag every match, delete. None if the clone failed."""
    workdir = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    try:
        proc = subprocess.run(
            ["git", "-c", "credential.helper=", "-c", "core.symlinks=false", "clone",
             "--depth", "1", "--single-branch", "--no-tags", "--quiet",
             url, str(workdir / "repo")],
            capture_output=True, text=True, timeout=CLONE_TIMEOUT_SECONDS, env=GIT_ENV)
        if proc.returncode:
            return None
        root = workdir / "repo"
        rows: list[dict] = []
        for path in iter_source_files(root):
            text = read_text(path)
            if text is None:
                continue
            rel = path.relative_to(root).as_posix()
            for line in text.splitlines():
                for rule, pattern in COMPILED.items():
                    for m in pattern.finditer(line):
                        t = m.group(0)
                        if t not in ALLOWLIST:
                            rows.append(flags_for(rule, rel, t, PREFIX.sub("", t)))
            for m in PRIVATE_KEY_BLOCK.finditer(text):
                ident = private_key_identity(m.group(2))
                if len(ident) >= MIN_KEY_BODY_CHARS:
                    row = flags_for("private_key_block", rel, ident, ident)
                    row["word"] = bool(PLACEHOLDER_WORD.search(m.group(2)[:200]))
                    row["shape"] = m.group(1).strip() or "PKCS8"
                    rows.append(row)
        return rows
    except Exception:  # noqa: BLE001 - one bad repo must not end the audit
        return None
    finally:
        try:
            shutil.rmtree(workdir, onexc=_force_remove)
        except OSError:
            pass   # counted by sweep_leftovers() at the end


FILTERS = {
    "test path": lambda r: r["test"],
    "example path": lambda r: r["example"],
    "eval/benchmark path": lambda r: r["eval"],
    "placeholder word in body": lambda r: r["word"],
    "low-diversity body": lambda r: r["lowdiv"],
    "sequential run in body": lambda r: r["seq"],
    "periodic (generated) shape": lambda r: r["periodic"],
    "slack token not real format": lambda r: r["slack_strict"] is False,
}


def survives(r: dict, skip: str | None = None) -> bool:
    """True if no filter (except `skip`) would drop this match."""
    return not any(f(r) for name, f in FILTERS.items() if name != skip)


def build_report(results: dict[str, list[dict] | None], stamp: str) -> str:
    rows = [dict(r, repo=u) for u, out in results.items() if out for r in out]
    repos = lambda rs: len({r["repo"] for r in rs})  # noqa: E731
    kept = [r for r in rows if survives(r)]
    out = [
        f"# Precision audit, {stamp}",
        "",
        f"Rules version audited: {RULES_VERSION}. Generated by `scan/precision_audit.py`"
        " on GitHub Actions. Totals only: no secret, repo or file name appears here.",
        "",
        f"- repos with a past finding: {len(results)}",
        f"- cloned now: {sum(1 for v in results.values() if v is not None)}",
        f"- matches re-found: {len(rows)} in {repos(rows)} repos",
        f"- **surviving every filter: {len(kept)} in {repos(kept)} repos**",
        "",
        "## Each filter",
        "",
        "*Drops* = matches the filter removes on its own. *Only it* = matches that"
        " every other filter lets through, i.e. what we would lose by leaving it out.",
        "",
        "| filter | drops | repos | only it |",
        "|---|---:|---:|---:|",
    ]
    for name, f in FILTERS.items():
        hit = [r for r in rows if f(r)]
        only = [r for r in rows if f(r) and survives(r, skip=name)]
        out.append(f"| {name} | {len(hit)} | {repos(hit)} | {len(only)} |")
    out += ["", "## Per rule", "", "| rule | v2 matches | survive | v2 repos | survive |",
            "|---|---:|---:|---:|---:|"]
    for rule in sorted({r["rule"] for r in rows}):
        a = [r for r in rows if r["rule"] == rule]
        b = [r for r in a if survives(r)]
        out.append(f"| {rule} | {len(a)} | {len(b)} | {repos(a)} | {repos(b)} |")
    out += ["", "## Survivors", ""]
    out.append("File extensions: " + ", ".join(
        f"`{e}` {n}" for e, n in collections.Counter(r["ext"] for r in kept).most_common(15)))
    out.append("")
    out.append("Shapes (A=upper, a=lower, 9=digit; first 14 chars): " + ", ".join(
        f"{rule} `{s}` {n}" for (rule, s), n in
        collections.Counter((r["rule"], r["shape"]) for r in kept).most_common(12)))
    per_repo = collections.Counter(r["repo"] for r in kept)
    out.append("")
    out.append("Matches per surviving repo (how concentrated): " + ", ".join(
        str(n) for _, n in per_repo.most_common(20)))
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None, help="first N repos only")
    parser.add_argument("--out-dir", default="docs/audits")
    args = parser.parse_args()

    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("The precision audit runs on GitHub Actions only: it clones "
                         "repos that contain attack examples.\nRun it from the Actions "
                         "tab: 'Precision audit' -> Run workflow.")

    findings = [json.loads(line) for f in sorted(glob.glob("data/scans/findings-*.jsonl"))
                for line in open(f, encoding="utf-8") if line.strip()]
    urls = sorted({f["repository_url"] for f in findings})
    if args.limit:
        urls = urls[:args.limit]
    print(f"auditing {len(urls)} repos", flush=True)

    sweep_leftovers()
    results: dict[str, list[dict] | None] = {}
    with ThreadPoolExecutor(WORKERS_PER_SHARD) as pool:
        for i, (url, rows) in enumerate(zip(urls, pool.map(audit_one, urls)), 1):
            results[url] = rows
            if i % 50 == 0 or i == len(urls):
                print(f"  {i}/{len(urls)}", flush=True)
    print(f"leftover clone folders: {sweep_leftovers()}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(results, stamp)
    (out_dir / f"precision-{stamp}.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
