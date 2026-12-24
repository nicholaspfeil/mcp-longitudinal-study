"""Turn weekly observations into one timeline per leaked credential.

Written by Claude (session 21) to Nicholas's decisions of 2026-12-23:

  DEATH   a repo is dead after DEATH_WEEKS (3) weekly liveness checks in a
          row say "not found". Death is dated to the FIRST of those weeks.
          Weeks with other errors (network, timeout) are skipped, neither
          counting toward death nor resetting the streak: they are evidence
          of nothing (docs/scan-schema.md).

  FIXED   a leak is fixed when its fingerprint is absent from the repo's
          current commit in FIXED_WEEKS (2) observed weeks in a row. The fix
          is dated to the first of those weeks. A key that disappears for one
          week and comes back was moved or flickered, not fixed.

  LEAK    one (repository, rule, fingerprint). The same key in two files of
          one repo is one leak. The same key in two repos is two leaks: each
          repo has to fix it.

How a week is observed: the liveness check (Monday) records each repo's
HEAD commit. The scanner reads commits, so the week's credential state is
the scan of THAT commit at the chosen rules version -- whenever it was made,
since a commit never changes. A repo whose commit was never scanned at that
rules version is unobserved that week, not clean.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from scan.detect import path_class

DEATH_WEEKS = 3
FIXED_WEEKS = 2
NOT_FOUND_MARKERS = ("not found", "could not read username", "authentication")

REPO_STATE_DIR = Path("data/repo-state")
SCANS_DIR = Path("data/scans")


def _jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


# ------------------------------------------------------------------ loading

@dataclass
class Week:
    observed_at: datetime
    live: dict[str, str] = field(default_factory=dict)   # url -> head sha
    not_found: set[str] = field(default_factory=set)


def load_weeks(state_dir: Path = REPO_STATE_DIR) -> list[Week]:
    """One Week per liveness file, oldest first. Rows are per server; a repo
    shared by several servers is live if any of its rows is."""
    weeks = []
    for path in sorted(state_dir.glob("repos-*.jsonl")):
        rows = list(_jsonl(path))
        if not rows:
            continue
        week = Week(_when(rows[0]["observed_at"]))
        for r in rows:
            url = r["repository_url"]
            if r["reachable"] and r.get("head_sha"):
                week.live.setdefault(url, r["head_sha"])
        for r in rows:
            url = r["repository_url"]
            err = (r.get("error") or "").lower()
            if url not in week.live and any(m in err for m in NOT_FOUND_MARKERS):
                week.not_found.add(url)
        weeks.append(week)
    return weeks


LeakKey = tuple[str, str]          # (rule, fingerprint)


@dataclass
class ScanIndex:
    """What each scanned (repo, commit) contained, at one rules version."""
    rules_version: int
    leaks: dict[tuple[str, str], dict[LeakKey, str]]   # (url, sha) -> {leak: path_class}
    contact: dict[str, dict]                          # url -> latest contact fields
    # First scan at this rules version. Weeks before it are NOT observed, even
    # when the commit then was later scanned: a repo whose September commit is
    # still current in November is, by construction, one that changed nothing
    # -- counting those weeks would make every early leak look unfixed
    # (immortal time bias). Clock starts when the measurement did.
    starts_at: datetime | None = None


def load_scans(rules_version: int, scans_dir: Path = SCANS_DIR) -> ScanIndex:
    lines = [r for p in sorted(scans_dir.glob("scans-*.jsonl")) for r in _jsonl(p)]
    first_scan: dict[tuple[str, str], str] = {}   # (url, sha) -> observed_at
    contact: dict[str, dict] = {}
    for r in sorted(lines, key=lambda r: r["observed_at"]):
        if r["status"] != "scanned" or r["rules_version"] != rules_version:
            continue
        # A commit's content never changes: the first scan of it is enough.
        first_scan.setdefault((r["repository_url"], r["commit_sha"]), r["observed_at"])
        if r.get("contact_version") is not None:
            contact[r["repository_url"]] = r     # sorted, so the latest wins
    # Findings link to their scan line by (url, observed_at).
    wanted = {(url, at): (url, sha) for (url, sha), at in first_scan.items()}
    leaks: dict[tuple[str, str], dict[LeakKey, str]] = {k: {} for k in set(wanted.values())}
    for p in sorted(scans_dir.glob("findings-*.jsonl")):
        for f in _jsonl(p):
            key = wanted.get((f["repository_url"], f["observed_at"]))
            if key is None:
                continue
            pc = f.get("path_class") or (path_class(f["file"]) if f.get("file") else "unknown")
            leak = (f["rule"], f["match_sha256"])
            # A key seen in source anywhere counts as a source leak.
            if leaks[key].get(leak) != "source":
                leaks[key][leak] = pc
    # The Monday liveness check comes a day before Tuesday's scan; the week
    # whose commits the first scan read starts up to 2 days earlier.
    starts = min((_when(at) for at in first_scan.values()), default=None)
    return ScanIndex(rules_version, leaks, contact,
                     starts - timedelta(days=2) if starts else None)


# ---------------------------------------------------------------- timelines

@dataclass(frozen=True)
class LeakTimeline:
    repository_url: str
    rule: str
    fingerprint: str
    path_class: str
    first_seen: datetime
    end: datetime
    fixed: bool                   # True = event, False = censored
    end_reason: str               # "fixed", "repo_dead", "end_of_data"
    prevalent: bool               # already present at the repo's first observation

    @property
    def days(self) -> float:
        return (self.end - self.first_seen).total_seconds() / 86400


def death_time(url: str, weeks: list[Week]) -> datetime | None:
    """First week of the first run of DEATH_WEEKS consecutive not-founds."""
    run: list[datetime] = []
    for w in weeks:
        if url in w.live:
            run = []
        elif url in w.not_found:
            run.append(w.observed_at)
            if len(run) >= DEATH_WEEKS:
                return run[0]
        # anything else: skipped, streak kept
    return None


def observations(url: str, weeks: list[Week], index: ScanIndex):
    """(week time, {leak: path_class}) for every week this repo was observed."""
    for w in weeks:
        if index.starts_at is not None and w.observed_at < index.starts_at:
            continue
        sha = w.live.get(url)
        if sha is not None and (url, sha) in index.leaks:
            yield w.observed_at, index.leaks[(url, sha)]


def repo_timelines(url: str, weeks: list[Week], index: ScanIndex) -> list[LeakTimeline]:
    dead_at = death_time(url, weeks)
    obs = [(t, s) for t, s in observations(url, weeks, index) if dead_at is None or t < dead_at]
    if not obs:
        return []
    out = []
    seen = {leak for _, s in obs for leak in s}
    for leak in sorted(seen):
        first = next(i for i, (_, s) in enumerate(obs) if leak in s)
        absent: list[datetime] = []
        fixed_at = None
        for t, s in obs[first + 1:]:
            if leak in s:
                absent = []
            else:
                absent.append(t)
                if len(absent) >= FIXED_WEEKS:
                    fixed_at = absent[0]
                    break
        if fixed_at is not None:
            end, reason = fixed_at, "fixed"
        elif dead_at is not None:
            end, reason = dead_at, "repo_dead"
        else:
            end, reason = obs[-1][0], "end_of_data"
        pc = "source" if any(s.get(leak) == "source" for _, s in obs) else obs[first][1][leak]
        out.append(LeakTimeline(url, leak[0], leak[1], pc, obs[first][0], end,
                                reason == "fixed", reason, prevalent=(first == 0)))
    return out


def all_timelines(weeks: list[Week], index: ScanIndex) -> list[LeakTimeline]:
    urls = sorted({url for url, _ in index.leaks})
    return [t for url in urls for t in repo_timelines(url, weeks, index)]
