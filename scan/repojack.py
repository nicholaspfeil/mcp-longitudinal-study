"""Measurement C: repo-jacking exposure of registry entries.

Session 20. Output fields: docs/scan-schema.md. Ethics: docs/ethics.md,
"Repo-jacking measurement".

What repo-jacking is: a registry entry points at github.com/<owner>/<repo>.
If the <owner> account has been deleted, anyone can register that username,
create <repo>, and every client that installs from the entry gets their code.
We MEASURE how many entries are exposed. We never register, claim or create
any account or repository name we find -- doing so would be the attack.

What it measures, exactly: "for registry entries whose repository Tier 2
found unreachable this week, does the owner account still exist, and does the
repository resolve somewhere else?" Only owners of already-unreachable repos
are asked about, so the API volume stays small (~2,400 owners, ~3,800 repos).

What it deliberately does NOT see (so `owner_missing` is an UPPER bound and
the whole measurement can only UNDER-count the classic case):
  - Whether a missing name can actually be registered. GitHub permanently
    retires some popular repository names after a rename ("namespace
    retirement"), and we cannot test registrability without trying to
    register, which we never do.
  - Renamed accounts whose old URLs still redirect. git follows the redirect,
    so Tier 2 marks those repos REACHABLE and they never get here, although
    they are the textbook repo-jacking case. Possible later measurement.

How it asks: GitHub's GraphQL API, 50 lookups per query, because the
workflow's GITHUB_TOKEN allows 1,000 requests an hour per repository. One REST
call per owner would take ~5 hours; batched it is ~130 queries. `--rest-smoke`
uses unauthenticated REST (60 calls an hour) for a tiny local try-out only.

Publication: per-entry rows name exposed owners. They are a target list, so
they are NEVER written under data/ (the public repository). Only totals are
committed. The workflow encrypts the rows before keeping them as a private
run artifact. See docs/ethics.md.

Usage:
    python -m scan.repojack --rows-out /tmp/rows.jsonl          # Actions
    python -m scan.repojack --rest-smoke --limit 20              # local try-out
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

#   1  2026-12-01  first version (session 20)
# Bump on any change to the selection, lookups or classifier, so the weekly
# totals series records where its definition changed.
REPOJACK_VERSION = 1

CLASSIFICATIONS = (
    "owner_missing",              # owner account does not exist: exposed (upper bound)
    "owner_name_invalid",         # owner missing, but the name can't be registered
    "repo_missing_owner_exists",  # owner exists; only exposed if the owner is deleted
    "redirected",                 # repo resolves under another owner/name
    "ok",                         # repo resolves at the same owner/name after all
    "error",                      # a lookup failed; we do not know
)

USER_AGENT = (
    "mcp-longitudinal-study/0.1 "
    "(academic measurement research; "
    "https://github.com/nicholaspfeil/mcp-longitudinal-study)"
)

API = "https://api.github.com"
GRAPHQL_URL = API + "/graphql"
BATCH = 50                      # aliases per GraphQL query (GitHub allows more)
PAUSE_BETWEEN_QUERIES = 1.0     # seconds; stays clear of secondary rate limits
RETRY_WAITS = (5, 20, 60, 180)  # seconds between attempts, then give up
LOW_REMAINING = 50              # below this many points left, wait for reset
MAX_ERROR_SHARE = 0.10          # more failed lookups than this: no observation
REST_SMOKE_MAX = 25             # unauthenticated REST: 60 calls/hour

# A repository that is known to have moved (GoogleCloudPlatform/kubernetes ->
# kubernetes/kubernetes). Asked every run: if it does NOT come back as moved,
# this run cannot detect `redirected` and the totals say so.
CANARY = ("GoogleCloudPlatform", "kubernetes", "kubernetes/kubernetes")

# What GitHub accepts for a NEW username: letters, digits and single hyphens,
# not at either end, at most 39 characters. Some old accounts predate the
# rule, so this decides only whether a MISSING name could be registered.
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")

GITHUB_URL_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/([^/\s?#]+)/([^/\s?#]+)", re.IGNORECASE
)


class LookupFailed(Exception):
    """A whole query failed after every retry."""


# --------------------------------------------------------------------------
# The research decision. Written by Claude in session 21 (delegated).
# --------------------------------------------------------------------------

def classify_entry(owner: str, repo: str,
                   owner_info: dict | None,
                   repo_info: dict | None) -> tuple[str, str | None]:
    """Decide how exposed one registry entry is. Returns (classification, redirect_to).

    Inputs (all produced by the plumbing below; you never call the network):

        owner, repo   as written in the registry URL, original case,
                      e.g. "SomeOrg", "some-mcp" (".git" already stripped).
        owner_info    None if the owner lookup FAILED (we don't know), else
                      {"found": bool, "login": str | None, "type": str | None}
                      where type is "User" or "Organization" when found.
        repo_info     None if the repo lookup FAILED, else
                      {"found": bool, "name_with_owner": str | None}
                      e.g. {"found": True, "name_with_owner": "NewOrg/some-mcp"}.

    Output: one of CLASSIFICATIONS, plus `redirect_to` (the repo's current
    "owner/name") whenever the repo was found under a DIFFERENT owner/name,
    otherwise None.

    The rules, first match wins:

      1. Owner NOT found and the owner name is not registrable
         (is_registrable_login is False)          -> "owner_name_invalid"
      2. Owner lookup failed                       -> "error"
      3. Owner NOT found                           -> "owner_missing"
         (even if the repo resolves elsewhere: the old name is still free,
          and registering it would break the redirect. Still report
          redirect_to in that case.)
      4. Repo lookup failed                        -> "error"
      5. Repo NOT found                            -> "repo_missing_owner_exists"
      6. Repo found under a different owner/name   -> "redirected"
      7. Otherwise                                 -> "ok"

    Edge cases the tests check:
      - GitHub names are case-insensitive: "SomeOrg/Some-MCP" resolving as
        "someorg/some-mcp" is "ok", NOT "redirected".
      - A failed lookup must never become "owner_missing". "We don't know"
        and "it's gone" are different findings.
      - Rule order matters: what should a failed owner lookup on an
        unregistrable name be? (Read rule 1 carefully.)
      - redirect_to is None unless the repo was found under another name.

    About 15-25 lines. Run `python -m unittest tests.test_repojack -v`.
    """
    # Written by Claude (session 21) at Nicholas's direction ("Claude writes
    # it all"), replacing the stub from session 20.
    here = f"{owner}/{repo}".lower()     # GitHub names are case-insensitive
    redirect_to = None
    if repo_info and repo_info.get("found"):
        current = repo_info.get("name_with_owner") or ""
        if current.lower() != here:
            redirect_to = current

    owner_missing = owner_info is not None and not owner_info.get("found")
    if owner_missing and not is_registrable_login(owner):          # rule 1
        return "owner_name_invalid", redirect_to
    if owner_info is None:                                          # rule 2
        return "error", None
    if owner_missing:                                               # rule 3
        return "owner_missing", redirect_to
    if repo_info is None:                                           # rule 4
        return "error", None
    if not repo_info.get("found"):                                  # rule 5
        return "repo_missing_owner_exists", None
    if redirect_to is not None:                                     # rule 6
        return "redirected", redirect_to
    return "ok", None                                               # rule 7


# --------------------------------------------------------------------------
# Selection: which entries get checked. Mechanical.
# --------------------------------------------------------------------------

def parse_github_url(url: str | None) -> tuple[str, str] | None:
    """("owner", "repo") from a github.com URL, or None for anything else."""
    if not url:
        return None
    m = GITHUB_URL_RE.match(url.strip())
    if not m:
        return None
    owner, repo = m.group(1), m.group(2)
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo:
        return None
    return owner, repo


def is_registrable_login(login: str) -> bool:
    return bool(LOGIN_RE.match(login or ""))


def tier2_reason(error: str | None) -> str:
    """Same buckets as scan.check_repos uses for its summary."""
    e = (error or "").lower()
    if "not found" in e:
        return "not_found"
    if "could not read username" in e or "authentication" in e:
        return "auth_wanted"
    if "timeout" in e:
        return "timeout"
    return "other"


def select_entries(state_rows: list[dict]) -> tuple[list[dict], int]:
    """Unreachable GitHub entries from one Tier 2 file, plus a count of
    unreachable entries skipped because they are not on github.com."""
    selected, skipped = [], 0
    for row in state_rows:
        if row.get("reachable"):
            continue
        parsed = parse_github_url(row.get("repository_url"))
        if parsed is None:
            skipped += 1
            continue
        selected.append({
            "name": row["name"],
            "repository_url": row["repository_url"],
            "owner": parsed[0],
            "repo": parsed[1],
            "tier2_reason": tier2_reason(row.get("error")),
        })
    return selected, skipped


# --------------------------------------------------------------------------
# GraphQL lookups. Mechanical.
# --------------------------------------------------------------------------

def _header(headers: dict, name: str) -> str | None:
    for k, v in (headers or {}).items():
        if k.lower() == name.lower():
            return v
    return None


def _http_post_json(url: str, payload: dict, headers: dict,
                    timeout: int = 60) -> tuple[int, dict, dict | None]:
    """POST JSON. Returns (status, headers, parsed body or None). Raises only
    on network failure (URLError, timeout); HTTP errors come back as data."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read())
        except ValueError:
            body = None
        return e.code, dict(e.headers or {}), body


def _wait_if_low(rate_limit: dict | None) -> None:
    if not rate_limit or rate_limit.get("remaining", LOW_REMAINING) >= LOW_REMAINING:
        return
    reset = datetime.fromisoformat(rate_limit["resetAt"].replace("Z", "+00:00"))
    wait = max(0.0, (reset - datetime.now(timezone.utc)).total_seconds()) + 5
    wait = min(wait, 3700)
    print(f"  rate limit low ({rate_limit['remaining']} left); waiting {wait:.0f}s",
          flush=True)
    time.sleep(wait)


def graphql(query: str, variables: dict, token: str) -> dict:
    """Run one query with retries and backoff. Returns the parsed body, which
    always has a non-null "data". Raises LookupFailed after the last retry."""
    headers = {
        "Authorization": f"bearer {token}",
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
    }
    last = "no attempt"
    for wait in (0,) + RETRY_WAITS:
        if wait:
            time.sleep(wait)
        try:
            status, hdrs, body = _http_post_json(
                GRAPHQL_URL, {"query": query, "variables": variables}, headers)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = type(e).__name__
            continue
        if status == 200 and isinstance(body, dict) and body.get("data") is not None:
            _wait_if_low(body["data"].get("rateLimit"))
            return body
        last = f"HTTP {status}"
        if status == 401:
            break                      # bad token: retrying cannot help
        retry_after = _header(hdrs, "Retry-After")
        if retry_after and retry_after.isdigit():
            time.sleep(min(int(retry_after), 900))
    raise LookupFailed(last)


def _batch_results(body: dict, aliases: list[str]) -> dict[str, dict | None | bool]:
    """Per alias: the node (dict), False for "does not exist", or None for
    "unknown". A null node counts as missing only when the query itself
    succeeded and no error other than NOT_FOUND is attached to it."""
    per_alias, global_error = {}, False
    for err in body.get("errors") or []:
        path = err.get("path") or []
        if path:
            per_alias[path[0]] = err.get("type")
        else:
            global_error = True
    out = {}
    for a in aliases:
        node = body["data"].get(a)
        if node:
            out[a] = node
        elif global_error or per_alias.get(a) not in (None, "NOT_FOUND"):
            out[a] = None
        else:
            out[a] = False
    return out


def _chunks(items: list, n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def lookup_owners(logins: list[str], token: str) -> tuple[dict, int]:
    """{login.lower(): owner_info or None}, and the number of queries made."""
    unique = sorted({l.lower(): l for l in logins}.values(), key=str.lower)
    results, queries = {}, 0
    for chunk in _chunks(unique, BATCH):
        aliases = [f"o{i}" for i in range(len(chunk))]
        decl = ", ".join(f"${a}: String!" for a in aliases)
        fields = " ".join(f"{a}: repositoryOwner(login: ${a}) {{ login __typename }}"
                          for a in aliases)
        query = f"query({decl}) {{ {fields} rateLimit {{ remaining resetAt }} }}"
        queries += 1
        try:
            body = graphql(query, dict(zip(aliases, chunk)), token)
            found = _batch_results(body, aliases)
        except LookupFailed:
            found = {a: None for a in aliases}
        for a, login in zip(aliases, chunk):
            node = found[a]
            if node is None:
                results[login.lower()] = None
            elif node is False:
                results[login.lower()] = {"found": False, "login": None, "type": None}
            else:
                results[login.lower()] = {"found": True, "login": node["login"],
                                          "type": node["__typename"]}
        time.sleep(PAUSE_BETWEEN_QUERIES)
    return results, queries


def lookup_repos(pairs: list[tuple[str, str]], token: str) -> tuple[dict, int]:
    """{"owner/repo".lower(): repo_info or None}, and the number of queries."""
    unique = sorted({f"{o}/{r}".lower(): (o, r) for o, r in pairs}.values(),
                    key=lambda p: f"{p[0]}/{p[1]}".lower())
    results, queries = {}, 0
    for chunk in _chunks(unique, BATCH):
        aliases = [f"r{i}" for i in range(len(chunk))]
        decl = ", ".join(f"${a}o: String!, ${a}n: String!" for a in aliases)
        fields = " ".join(f"{a}: repository(owner: ${a}o, name: ${a}n) {{ nameWithOwner }}"
                          for a in aliases)
        query = f"query({decl}) {{ {fields} rateLimit {{ remaining resetAt }} }}"
        variables = {}
        for a, (o, r) in zip(aliases, chunk):
            variables[f"{a}o"], variables[f"{a}n"] = o, r
        queries += 1
        try:
            body = graphql(query, variables, token)
            found = _batch_results(body, aliases)
        except LookupFailed:
            found = {a: None for a in aliases}
        for a, (o, r) in zip(aliases, chunk):
            node = found[a]
            key = f"{o}/{r}".lower()
            if node is None:
                results[key] = None
            elif node is False:
                results[key] = {"found": False, "name_with_owner": None}
            else:
                results[key] = {"found": True, "name_with_owner": node["nameWithOwner"]}
        time.sleep(PAUSE_BETWEEN_QUERIES)
    return results, queries


# --------------------------------------------------------------------------
# REST, unauthenticated: local smoke runs only (60 calls an hour).
# --------------------------------------------------------------------------

def _http_get_json(url: str, timeout: int = 30) -> tuple[int, dict | None]:
    """GET that follows redirects (a moved repo answers 301, then 200)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, None
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, None


def lookup_owners_rest(logins: list[str]) -> tuple[dict, int]:
    results, calls = {}, 0
    for login in sorted({l.lower(): l for l in logins}.values(), key=str.lower):
        status, body = _http_get_json(f"{API}/users/{urllib.request.quote(login)}")
        calls += 1
        if status == 200:
            results[login.lower()] = {"found": True, "login": body["login"],
                                      "type": body["type"]}
        elif status == 404:
            results[login.lower()] = {"found": False, "login": None, "type": None}
        else:
            results[login.lower()] = None
        time.sleep(PAUSE_BETWEEN_QUERIES)
    return results, calls


def lookup_repos_rest(pairs: list[tuple[str, str]]) -> tuple[dict, int]:
    results, calls = {}, 0
    for o, r in {f"{o}/{r}".lower(): (o, r) for o, r in pairs}.values():
        q = urllib.request.quote
        status, body = _http_get_json(f"{API}/repos/{q(o)}/{q(r)}")
        calls += 1
        key = f"{o}/{r}".lower()
        if status == 200:
            results[key] = {"found": True, "name_with_owner": body["full_name"]}
        elif status == 404:
            results[key] = {"found": False, "name_with_owner": None}
        else:
            results[key] = None
        time.sleep(PAUSE_BETWEEN_QUERIES)
    return results, calls


# --------------------------------------------------------------------------
# The run.
# --------------------------------------------------------------------------

def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def classify_all(entries: list[dict], owners: dict, repos: dict) -> list[dict]:
    rows = []
    for e in entries:
        owner_info = owners.get(e["owner"].lower())
        repo_info = repos.get(f"{e['owner']}/{e['repo']}".lower())
        cls, redirect_to = classify_entry(e["owner"], e["repo"], owner_info, repo_info)
        if cls not in CLASSIFICATIONS:
            raise ValueError(f"classify_entry returned unknown class {cls!r}")
        rows.append({
            **e,
            "owner_found": None if owner_info is None else owner_info["found"],
            "owner_type": None if owner_info is None else owner_info["type"],
            "repo_found": None if repo_info is None else repo_info["found"],
            "name_with_owner": None if repo_info is None else repo_info["name_with_owner"],
            "classification": cls,
            "redirect_to": redirect_to,
        })
    return rows


def summarise(rows: list[dict]) -> dict:
    """Totals only. Must never contain an owner, repo, URL or server name."""
    counts = Counter({c: 0 for c in CLASSIFICATIONS})
    by_reason: dict[str, Counter] = defaultdict(Counter)
    missing_owners = set()
    for r in rows:
        counts[r["classification"]] += 1
        by_reason[r["tier2_reason"]][r["classification"]] += 1
        if r["classification"] == "owner_missing":
            missing_owners.add(r["owner"].lower())
    return {
        "counts": dict(counts),
        "owner_missing_unique_owners": len(missing_owners),
        "by_tier2_reason": {k: dict(v) for k, v in sorted(by_reason.items())},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--state-file", default=None,
                        help="Tier 2 file (default: newest data/repo-state/repos-*.jsonl)")
    parser.add_argument("--out-dir", default="data/repojack",
                        help="where the totals file goes")
    parser.add_argument("--rows-out", default=None,
                        help="per-entry rows (JSONL). Refused if under data/.")
    parser.add_argument("--limit", type=int, default=None,
                        help="check only the first N selected entries")
    parser.add_argument("--rest-smoke", action="store_true",
                        help=f"unauthenticated REST, max {REST_SMOKE_MAX} entries, "
                             "totals go to local-scans/repojack")
    args = parser.parse_args(argv)

    data_dir = Path("data")
    if args.rows_out and _inside(Path(args.rows_out), data_dir):
        raise SystemExit("Refusing --rows-out under data/: per-entry rows name "
                         "exposed owners and data/ is public. See docs/ethics.md.")
    out_dir = Path(args.out_dir)
    if args.rest_smoke:
        args.limit = min(args.limit or REST_SMOKE_MAX, REST_SMOKE_MAX)
        if args.out_dir == "data/repojack":
            out_dir = Path("local-scans/repojack")
        if _inside(out_dir, data_dir):
            raise SystemExit("A smoke run is not an observation; it never writes to data/.")
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("GITHUB_TOKEN is not set (GraphQL needs a token). "
                             "For a local try-out use --rest-smoke.")

    if args.state_file:
        state_path = Path(args.state_file)
    else:
        files = sorted(Path("data/repo-state").glob("repos-*.jsonl"))
        if not files:
            raise SystemExit("No Tier 2 file in data/repo-state.")
        state_path = files[-1]

    observed_at = datetime.now(timezone.utc).isoformat()
    started = time.time()
    with state_path.open(encoding="utf-8") as f:
        state_rows = [json.loads(line) for line in f if line.strip()]
    entries, skipped = select_entries(state_rows)
    unreachable = sum(1 for r in state_rows if not r.get("reachable"))
    if args.limit:
        entries = entries[:args.limit]

    owners_wanted = [e["owner"] for e in entries]
    repos_wanted = [(e["owner"], e["repo"]) for e in entries] + [CANARY[:2]]
    print(f"state:   {state_path.name} ({len(state_rows):,} entries, "
          f"{unreachable:,} unreachable)")
    print(f"checking {len(entries):,} GitHub entries, "
          f"{len({o.lower() for o in owners_wanted}):,} owners "
          f"({'REST smoke' if args.rest_smoke else 'GraphQL'})", flush=True)

    if args.rest_smoke:
        owners, q1 = lookup_owners_rest(owners_wanted)
        repos, q2 = lookup_repos_rest(repos_wanted)
    else:
        owners, q1 = lookup_owners(owners_wanted, token)
        repos, q2 = lookup_repos(repos_wanted, token)

    canary = repos.get(f"{CANARY[0]}/{CANARY[1]}".lower())
    canary_ok = None if canary is None else (
        bool(canary["found"]) and
        (canary["name_with_owner"] or "").lower() == CANARY[2].lower())

    try:
        rows = classify_all(entries, owners, repos)
    except NotImplementedError as e:
        raise SystemExit(f"{e}. Run python -m unittest tests.test_repojack -v.")
    for r in rows:
        r["observed_at"] = observed_at
        r["repojack_version"] = REPOJACK_VERSION

    if args.rows_out:
        Path(args.rows_out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.rows_out, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    totals = {
        "observed_at": observed_at,
        "repojack_version": REPOJACK_VERSION,
        "mode": "rest-smoke" if args.rest_smoke else "graphql",
        "state_file": state_path.name,
        "state_observed_at": state_rows[0]["observed_at"] if state_rows else None,
        "entries_in_state": len(state_rows),
        "unreachable_in_state": unreachable,
        "skipped_not_github": skipped,
        "limit": args.limit,
        "checked": len(rows),
        "owners_looked_up": len({o.lower() for o in owners_wanted}),
        **summarise(rows),
        "canary_redirect_followed": canary_ok,
        "api_requests": q1 + q2,
        "elapsed_seconds": round(time.time() - started, 1),
    }

    print(json.dumps(totals, indent=2))
    errors = totals["counts"]["error"]
    if rows and errors / len(rows) > MAX_ERROR_SHARE:
        print(f"\n{errors:,} of {len(rows):,} lookups failed (> "
              f"{MAX_ERROR_SHARE:.0%}). Not an observation; no totals written.")
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = out_dir / f"totals-{stamp}.json"
    out_path.write_text(json.dumps(totals, indent=2) + "\n", encoding="utf-8")
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
