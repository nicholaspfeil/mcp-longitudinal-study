"""Regenerate docs/results.md from everything in data/. Written by Claude, session 21.

    python -m analysis.report                 # writes docs/results.md
    python -m analysis.report --stdout        # print instead

Deterministic: the same data/ always gives the same report, apart from the
"generated" line. Reads only; never writes to data/. Runs weekly on Actions
after the credential scan (.github/workflows/analysis.yml).

Publication rule (sessions 18 and 21): totals only. No repository, file or
fingerprint appears in the report.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from analysis.survival import kaplan_meier, logrank, median_survival, survival_at
from analysis.timeline import (DEATH_WEEKS, FIXED_WEEKS, SCANS_DIR, ScanIndex,
                               all_timelines, load_scans, load_weeks, observations)

RAW_DIR = Path("data/raw")
REPOJACK_DIR = Path("data/repojack")
OUT = Path("docs/results.md")
MIN_WEEKS_FOR_A_VERSION = 3   # don't switch rules versions on one week of data
CHECKPOINTS = (7, 14, 28, 42, 56, 91, 182, 365)


def _stamp(name: str) -> datetime | None:
    m = re.search(r"(\d{8}T\d{6}Z)", name)
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) if m else None


def _count_lines(path: Path) -> int:
    files = sorted(path.glob("part-*.jsonl")) if path.is_dir() else [path]
    n = 0
    for f in files:
        with f.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                n += block.count(b"\n")
    return n


def registry_series(raw_dir: Path = RAW_DIR) -> list[tuple[datetime, int]]:
    snaps = sorted(p for p in raw_dir.glob("registry-*")
                   if not p.name.endswith(".partial") and _stamp(p.name))
    return [(_stamp(p.name), _count_lines(p)) for p in snaps]


def gaps(times: list[datetime], max_days: float = 9) -> list[tuple[datetime, datetime]]:
    return [(a, b) for a, b in zip(times, times[1:]) if (b - a).days > max_days]


def choose_rules_version(scans_dir: Path = SCANS_DIR) -> tuple[int, dict[int, int]]:
    """Newest rules version with enough weeks of scans; else the one before."""
    weeks: dict[int, set[str]] = collections.defaultdict(set)
    for p in scans_dir.glob("scans-*.jsonl"):
        with p.open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                weeks[r["rules_version"]].add(r["observed_at"][:10])
    counts = {v: len(d) for v, d in sorted(weeks.items())}
    ok = [v for v, n in counts.items() if n >= MIN_WEEKS_FOR_A_VERSION]
    return (max(ok) if ok else max(counts)), counts


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def km_section(title: str, tl: list) -> list[str]:
    if not tl:
        return [f"### {title}", "", "No leaks in this group yet.", ""]
    rows = kaplan_meier([t.days for t in tl], [int(t.fixed) for t in tl])
    med = median_survival(rows)
    reasons = collections.Counter(t.end_reason for t in tl)
    horizon = max(t.days for t in tl)
    out = [f"### {title}", "",
           f"{len(tl):,} leaks in {len({t.repository_url for t in tl}):,} repos; "
           f"{reasons['fixed']:,} fixed, {reasons['repo_dead']:,} censored by repo death, "
           f"{reasons['end_of_data']:,} still open at the end of the data. "
           f"{sum(t.prevalent for t in tl):,} were already present at the repo's first "
           f"observation (left-truncated: their true age is unknown). "
           f"Median time to fix: **{'not reached' if med is None else f'{med:.0f} days'}**.",
           "", "| days since first seen | still unfixed (KM) | 95% CI |", "|---:|---:|---:|"]
    for d in CHECKPOINTS:
        if d > horizon:
            break
        s = survival_at(rows, d)
        se = next((r.std_err for r in reversed(rows) if r.time <= d), 0.0)
        out.append(f"| {d} | {_pct(s)} | {_pct(max(0, s - 1.96 * se))} - {_pct(min(1, s + 1.96 * se))} |")
    out.append("")
    return out


def build(raw_dir=RAW_DIR, scans_dir=SCANS_DIR, repojack_dir=REPOJACK_DIR) -> str:
    rv, rv_weeks = choose_rules_version(scans_dir)
    weeks = load_weeks()
    index: ScanIndex = load_scans(rv, scans_dir)
    tl = all_timelines(weeks, index)
    source = [t for t in tl if t.path_class == "source"]
    reg = registry_series(raw_dir)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    L = ["# Results", "",
         f"*Generated {now} by `python -m analysis.report` from `data/`. Do not edit by "
         "hand: the weekly analysis workflow overwrites this file. Totals only; no "
         "repository, file or credential is named.*", "",
         "## Data coverage", "",
         f"- Registry snapshots: {len(reg)}, {reg[0][0]:%Y-%m-%d} to {reg[-1][0]:%Y-%m-%d}." if reg else "- Registry snapshots: none.",
         f"- Liveness checks: {len(weeks)}, {weeks[0].observed_at:%Y-%m-%d} to {weeks[-1].observed_at:%Y-%m-%d}." if weeks else "- Liveness checks: none.",
         "- Credential scans by rules version (distinct days): " + ", ".join(f"v{v}: {n}" for v, n in rv_weeks.items())
         + f". **This report uses rules v{rv}**: a time series must not mix detector versions.",
         ]
    for a, b in gaps([t for t, _ in reg]):
        L.append(f"- **Registry gap:** no snapshot between {a:%Y-%m-%d} and {b:%Y-%m-%d} "
                 f"({(b - a).days} days). Events in it are interval-censored.")
    if reg and weeks and (weeks[-1].observed_at - reg[-1][0]).days > 9:
        L.append(f"- **Registry gap, still open:** the newest snapshot is {reg[-1][0]:%Y-%m-%d}, "
                 f"{(weeks[-1].observed_at - reg[-1][0]).days} days before the newest liveness check.")
    L.append("")

    # ---- RQ3
    L += ["## RQ3: is the ecosystem getting healthier as it grows?", "",
          "| week | registry entries | live panel repos | repos observed | with a source leak | share |",
          "|---|---:|---:|---:|---:|---:|"]
    reg_by_day = {t.date(): n for t, n in reg}
    for w in weeks:
        nearest = min(reg_by_day, key=lambda d: abs((d - w.observed_at.date()).days), default=None)
        n_reg = (f"{reg_by_day[nearest]:,}" if nearest is not None
                 and abs((nearest - w.observed_at.date()).days) <= 3 else "-")
        if index.starts_at is None or w.observed_at < index.starts_at:
            L.append(f"| {w.observed_at:%Y-%m-%d} | {n_reg} | {len(w.live):,} | - | - | - |")
            continue
        observed = with_leak = 0
        for url, sha in w.live.items():
            found = index.leaks.get((url, sha))
            if found is None:
                continue
            observed += 1
            with_leak += any(pc == "source" for pc in found.values())
        share = _pct(with_leak / observed) if observed else "-"
        L.append(f"| {w.observed_at:%Y-%m-%d} | {n_reg} | {len(w.live):,} | "
                 f"{observed:,} | {with_leak:,} | {share} |")
    L += ["", "*Live panel repos* is the frozen panel (session 11), so it can only shrink; "
          "growth of the ecosystem shows in *registry entries*. *Repos observed* are live "
          f"repos whose current commit has a rules-v{rv} scan; weeks before rules-v{rv} "
          "scanning began show '-' (counting them would be immortal time bias, see "
          "analysis/timeline.py).", ""]

    # ---- RQ1
    L += ["## RQ1: do leaked credentials get fixed, and how fast?", "",
          f"A leak is one (repository, rule, fingerprint). **Fixed** = absent from the repo's "
          f"current commit in {FIXED_WEEKS} observed weeks in a row, dated to the first. "
          f"**Censored** if the repo dies ({DEATH_WEEKS} not-found weeks in a row) or the data ends.",
          ""]
    L += km_section("Primary: leaks in source files", source)
    L += km_section("Sensitivity: all leaks, including test/example/eval paths", tl)
    by_rule = collections.Counter(t.rule for t in source)
    fixed_rule = collections.Counter(t.rule for t in source if t.fixed)
    L += ["Source leaks by rule:", "", "| rule | leaks | fixed |", "|---|---:|---:|"]
    L += [f"| {r} | {n:,} | {fixed_rule[r]:,} |" for r, n in by_rule.most_common()]
    L.append("")

    # ---- RQ2
    L += ["## RQ2: does a disclosure channel go with faster fixes?", "",
          "Observational only (decided 2026-12-23): we never contact anyone or test a key. "
          "Repos are split by Measurement A: does the repo publish a security contact "
          "(a SECURITY.md with an email/URL, or a README security contact)?", ""]
    have_contact = [t for t in source if t.repository_url in index.contact]
    if len(have_contact) < 20:
        L += [f"*Pending.* {len(have_contact)} source leaks are in repos with a Measurement A "
              "observation so far. The first full Measurement A data comes from the first "
              "scan at contact_version 1 (from 2026-12-29).", ""]
    else:
        def has(url):
            c = index.contact[url]
            return bool(c.get("security_policy_channel") or c.get("readme_security_contact"))
        yes = [t for t in have_contact if has(t.repository_url)]
        no = [t for t in have_contact if not has(t.repository_url)]
        chi2, p = logrank([t.days for t in yes], [int(t.fixed) for t in yes],
                          [t.days for t in no], [int(t.fixed) for t in no])
        L += km_section("Repos WITH a security contact", yes)
        L += km_section("Repos WITHOUT one", no)
        L += [f"Log-rank test: chi-square = {chi2:.2f}, p = {p:.3f} "
              "(association, not cause: repos that publish a contact differ in many ways).", ""]
    contact_rows = list(index.contact.values())
    if contact_rows:
        n = len(contact_rows)
        pol = sum(bool(r.get("security_policy_path")) for r in contact_rows)
        ch = sum(bool(r.get("security_policy_channel")) for r in contact_rows)
        rd = sum(bool(r.get("readme_security_contact")) for r in contact_rows)
        tmpl = sum(bool(r.get("security_policy_template")) for r in contact_rows)
        L += [f"Measurement A prevalence ({n:,} repos observed): SECURITY policy {_pct(pol / n)}, "
              f"with a contact channel {_pct(ch / n)}, unedited GitHub template {_pct(tmpl / n)}, "
              f"README security contact {_pct(rd / n)}. In-repo only: org-level defaults are "
              "not seen, so these are lower bounds.", ""]

    # ---- Measurement C
    L += ["## Measurement C: repo-jacking exposure", ""]
    totals = sorted(repojack_dir.glob("totals-*.json")) if repojack_dir.is_dir() else []
    if totals:
        latest = json.loads(totals[-1].read_text(encoding="utf-8"))
        L += [f"Latest totals ({totals[-1].stem.replace('totals-', '')}):", "", "```",
              json.dumps(latest, indent=2, sort_keys=True), "```", "",
              "`owner_missing` is an upper bound on hijackable entries: GitHub retires "
              "some names, and we never test by registering one.", ""]
    else:
        L += ["*Pending.* First totals after the next weekly repository check.", ""]

    # ---- caveats
    L += ["## Read these before quoting a number", "",
          f"- Rules v2 (all data before 2026-12-29) was ~92% fake matches "
          "(docs/audits/precision-20261128T225718Z.md). Restricting to source paths "
          "removes the largest group of fakes but not placeholders typed into source. "
          "Treat v2 counts as an upper bound; v3 numbers replace them once v3 has "
          f"{MIN_WEEKS_FOR_A_VERSION} weeks of scans.",
          "- Most leaks were already there when observation began; their durations "
          "start at first observation, not at the commit that leaked them.",
          "- 'Fixed' means removed from the current commit. The key may still be in "
          "git history and may still work; revocation is not observable without "
          "using the key, which we never do.",
          "- Two registry snapshots are missing (2026-10-12, 2026-12-21); see coverage.",
          ""]
    return "\n".join(L)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stdout", action="store_true")
    args = parser.parse_args()
    text = build()
    if args.stdout:
        print(text)
    else:
        OUT.write_text(text, encoding="utf-8")
        print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
