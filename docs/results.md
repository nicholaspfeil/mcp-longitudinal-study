# Results

*Generated 2026-12-24 00:11 UTC by `python -m analysis.report` from `data/`. Do not edit by hand: the weekly analysis workflow overwrites this file. Totals only; no repository, file or credential is named.*

## Data coverage

- Registry snapshots: 18, 2026-09-08 to 2026-12-15.
- Liveness checks: 16, 2026-09-13 to 2026-12-21.
- Credential scans by rules version (distinct days): v2: 6. **This report uses rules v2**: a time series must not mix detector versions.
- **Registry gap:** no snapshot between 2026-10-05 and 2026-10-19 (13 days). Events in it are interval-censored.

## RQ3: is the ecosystem getting healthier as it grows?

| week | registry entries | live panel repos | repos observed | with a source leak | share |
|---|---:|---:|---:|---:|---:|
| 2026-09-13 | 30,299 | 16,701 | - | - | - |
| 2026-09-14 | 32,316 | 16,695 | - | - | - |
| 2026-09-21 | 33,920 | 16,364 | - | - | - |
| 2026-09-28 | 36,964 | 16,314 | - | - | - |
| 2026-10-05 | 39,686 | 16,596 | - | - | - |
| 2026-10-12 | - | 16,558 | - | - | - |
| 2026-10-19 | 46,339 | 15,412 | - | - | - |
| 2026-10-26 | 50,451 | 16,487 | - | - | - |
| 2026-11-02 | 55,178 | 16,480 | - | - | - |
| 2026-11-09 | 60,528 | 16,457 | - | - | - |
| 2026-11-16 | 65,427 | 16,442 | 15,325 | 177 | 1.2% |
| 2026-11-23 | 71,639 | 16,419 | 15,607 | 185 | 1.2% |
| 2026-11-30 | 78,744 | 16,383 | 15,473 | 181 | 1.2% |
| 2026-12-07 | 85,367 | 16,336 | 15,579 | 186 | 1.2% |
| 2026-12-15 | 92,839 | 16,310 | 15,482 | 193 | 1.2% |
| 2026-12-21 | - | 16,294 | 15,475 | 189 | 1.2% |

*Live panel repos* is the frozen panel (session 11), so it can only shrink; growth of the ecosystem shows in *registry entries*. *Repos observed* are live repos whose current commit has a rules-v2 scan; weeks before rules-v2 scanning began show '-' (counting them would be immortal time bias, see analysis/timeline.py).

## RQ1: do leaked credentials get fixed, and how fast?

A leak is one (repository, rule, fingerprint). **Fixed** = absent from the repo's current commit in 2 observed weeks in a row, dated to the first. **Censored** if the repo dies (3 not-found weeks in a row) or the data ends.

### Primary: leaks in source files

479 leaks in 227 repos; 5 fixed, 3 censored by repo death, 471 still open at the end of the data. 422 were already present at the repo's first observation (left-truncated: their true age is unknown). Median time to fix: **not reached**.

| days since first seen | still unfixed (KM) | 95% CI |
|---:|---:|---:|
| 7 | 100.0% | 100.0% - 100.0% |
| 14 | 100.0% | 100.0% - 100.0% |
| 28 | 98.9% | 97.9% - 100.0% |

### Sensitivity: all leaks, including test/example/eval paths

1,871 leaks in 625 repos; 17 fixed, 7 censored by repo death, 1,847 still open at the end of the data. 1,673 were already present at the repo's first observation (left-truncated: their true age is unknown). Median time to fix: **not reached**.

| days since first seen | still unfixed (KM) | 95% CI |
|---:|---:|---:|
| 7 | 100.0% | 100.0% - 100.0% |
| 14 | 99.9% | 99.8% - 100.0% |
| 28 | 99.0% | 98.5% - 99.5% |

Source leaks by rule:

| rule | leaks | fixed |
|---|---:|---:|
| github_token | 128 | 1 |
| slack_token | 92 | 1 |
| google_api_key | 90 | 0 |
| private_key_block | 80 | 1 |
| aws_access_key_id | 70 | 1 |
| stripe_live_key | 19 | 1 |

## RQ2: does a disclosure channel go with faster fixes?

Observational only (decided 2026-12-23): we never contact anyone or test a key. Repos are split by Measurement A: does the repo publish a security contact (a SECURITY.md with an email/URL, or a README security contact)?

*Pending.* 0 source leaks are in repos with a Measurement A observation so far. The first full Measurement A data comes from the first scan at contact_version 1 (from 2026-12-29).

## Measurement C: repo-jacking exposure

*Pending.* First totals after the next weekly repository check.

## Read these before quoting a number

- Rules v2 (all data before 2026-12-29) was ~92% fake matches (docs/audits/precision-20261128T225718Z.md). Restricting to source paths removes the largest group of fakes but not placeholders typed into source. Treat v2 counts as an upper bound; v3 numbers replace them once v3 has 3 weeks of scans.
- Most leaks were already there when observation began; their durations start at first observation, not at the commit that leaked them.
- 'Fixed' means removed from the current commit. The key may still be in git history and may still work; revocation is not observable without using the key, which we never do.
- Two registry snapshots are missing (2026-10-12, 2026-12-21); see coverage.
