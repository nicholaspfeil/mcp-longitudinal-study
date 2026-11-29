# NEXT STEP - read this first when you sit down

*Last updated 2026-11-29 (session 19). Unfamiliar word? Check `docs/glossary.md`.*

---

## Where things are

| | what | when (UTC) | state |
|---|---|---|---|
| Tier 1 | registry snapshot (`snapshot.yml`) | Mondays 07:17 | running, green |
| Tier 2 | repo liveness check (`repo-check.yml`) | Mondays 08:23 | running, green |
| Tier 3 | credential scan (`scan.yml`) | Tuesdays 06:41 | running, rules v2 |
| audit | precision audit (`precision-audit.yml`) | manual / on push | first report in `docs/audits/` |
| alarm | healthchecks.io, one check per job | - | is `HEALTHCHECK_URL_SCAN` set? check |

Full scans run **only on GitHub Actions** (session 17, the Defender incident).
Locally: `python -m scan.run_scan --repos-file tests/safe_repos.txt`.

## Open branches (not on main)

- **`security-contact`** - Measurement A. Waiting on Nicholas to write
  `find_security_contact` in `scan/contact.py`.
- **`rules-v3`** - credential rules v3 (~92% of v2 matches were fake).
  Waiting on the publication decision below.

## Do next

1. **Write `find_security_contact`** (`scan/contact.py`, on branch
   `security-contact`). The docstring is the spec; run
   `python -m unittest tests.test_contact -v` until all pass. ~35-50 lines.
2. Claude reviews it. Then a smoke run: push the branch, Actions -> *Weekly
   credential scan* -> Run workflow on `security-contact`, `limit` = 5,
   **untick commit**.
3. **Decide the publication question** (needed before v3 merges): should the
   public findings files keep `file` and `line`? Recommended: keep
   fingerprint, rule and `path_class`; drop file path and line.
4. Merge A (and ideally v3 in the same week: one full re-scan, ~20 min,
   instead of two).
5. Then Measurement B (tool-description poisoning): investigation first,
   where do tool definitions live, before any code.

## When the alarm emails you

Re-run the failed workflow **the same day** (Actions -> the run -> Re-run
jobs). Read the failing step's log first. A registry snapshot can't be taken
retroactively, so a run that isn't repeated is a permanent gap. That's how
the 10-12 snapshot was lost.

## Still undecided (research decisions, yours)

- death rule: how many unreachable weeks in a row count as dead (N)
- what counts as "fixed": removed from HEAD, or revoked?
- what to do about live keys we find (ethics + RQ2)
- publishing file paths in findings (above)
