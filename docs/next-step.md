# NEXT STEP - read this first when you sit down

*Last updated 2026-12-23 (session 21). Unfamiliar word? Check `docs/glossary.md`.*

---

## Where things are

Everything below runs on GitHub Actions, unattended. Nothing runs on your
laptop (session 17).

| workflow | what | when (UTC) |
|---|---|---|
| `snapshot.yml` | Tier 1: registry snapshot | Mon 07:17 |
| `repo-check.yml` | Tier 2: repository liveness | Mon 08:23 |
| `repojack.yml` | Measurement C totals | after each repo check |
| `scan.yml` | Tier 3: credentials (rules v3) + Measurement A (contact v1) | Tue 06:41 |
| `analysis.yml` | regenerates `docs/results.md` | after each scan |
| `precision-audit.yml` | detector false-positive audit | manual / on change |

Current results: `docs/results.md`. Paper draft: `docs/paper/draft.md`.

## Do next (Nicholas)

1. **Re-run the registry snapshot** if it hasn't succeeded since
   2026-12-21: Actions -> *Weekly registry snapshot* -> Run workflow. The
   page-limit bug that broke it is fixed on main (`MAX_PAGES`).
2. **Secrets** (Settings -> Secrets and variables -> Actions):
   `REPOJACK_KEY` (any long random string: encrypts per-entry repo-jacking
   rows; without it they are deleted, totals still work),
   `HEALTHCHECK_URL_REPOJACK`, and `HEALTHCHECK_URL_SCAN` if it isn't set.
3. **After Tue 2026-12-29:** the first full re-scan under rules v3 and
   Measurement A (~16,300 repos, ~20 min). Check the run is green and that
   *Weekly analysis* ran after it.
4. **Read the code Claude wrote for you** (session 21): `scan/contact.py`,
   `classify_entry` in `scan/repojack.py`, `analysis/`. You should be able to
   explain each line; LEARNING.md has the concepts.

## Later

- After 3 weeks of v3 data (~2027-01-12) the report switches to v3
  automatically. Then update the numbers in the paper draft from
  `docs/results.md`.
- Run the precision audit again under v3 (Actions -> *Precision audit*).
- Measurement B: start with the census in `docs/measurement-b-plan.md`.
- RQ3 beyond the frozen panel: scanning newly registered servers.

## When an alarm emails you

Re-run the failed workflow **the same day**, after reading the failing
step's log. A missed registry snapshot can't be taken afterwards: that is
how the 10-12 and 12-21 gaps happened.

## Decided (2026-12-23)

Death = 3 not-found weeks in a row. Fixed = absent 2 observed weeks in a
row. Observational only: nobody is contacted, no key is tested. Findings
publish no file or line.
