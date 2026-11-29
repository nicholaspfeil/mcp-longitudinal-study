# Scan output schema

**Status: decided 2026-10-06 (session 15) by Nicholas. Changing it changes the
data - treat like `RULES_VERSION`.**

The scanner writes two append-only JSON Lines files per run per shard, named
`<kind>-<run stamp>-shardNNofMM.jsonl` (`scan.run_scan`, `.github/workflows/scan.yml`). They are linked by
`(repository_url, observed_at)`.

## `data/scans/scans-<timestamp>.jsonl` - one line per repository attempted

Every repository the scanner *tries* gets exactly one line, whether it was
clean, had findings, or failed. A missing line means "not attempted", never
"clean".

| field | meaning |
|---|---|
| `repository_url` | the repo scanned. Scans are keyed by URL, not server: 16% of live panel servers share a repo |
| `observed_at` | when this repo was scanned (UTC, ISO 8601) |
| `commit_sha` | the commit **actually cloned and read**, from the checkout itself - not the SHA the liveness check recorded, which may be older |
| `rules_version` | `detect.RULES_VERSION` at scan time |
| `status` | `scanned`, `not_found`, `unreachable`, `timeout` or `scan_error` |
| `n_findings` | number of findings; meaningful only when `status == "scanned"` |
| `error` | error message for non-`scanned` statuses, else `null` |

### Measurement A fields - security contact (from 2026-11-29, `scan/contact.py`)

Added in session 19. Additive: lines written before then don't have these keys
at all, and a missing key means **not measured**, never "no policy". All are
`null` unless `status == "scanned"` and the contact detector ran cleanly.

| field | meaning |
|---|---|
| `contact_version` | `contact.CONTACT_VERSION`, the contact detector's own counter (independent of `rules_version`). `null` = not measured; the work list then re-scans the repo |
| `security_policy_path` | policy file found in the repo, at its real path and capitalisation (`.github/SECURITY.md`, `security.txt`...), or `null` if none. Looks only in `.github/`, the root and `docs/`, in that order (GitHub's documented precedence) |
| `security_policy_template` | `true` if the policy is still GitHub's unedited template; `null` when there's no policy |
| `security_policy_channel` | `true` if the policy contains an email or URL; `null` when there's no policy |
| `readme_security_contact` | `true` if a root README has a security heading with an email/URL in that section, or a "report a vulnerability" paragraph with one. Lower confidence than the policy fields |

What this does **not** see, so it can only under-count: org-level default
policies (the owner's `.github` repository) and GitHub's private
vulnerability reporting toggle. Both, if measured later, get their own fields.

Status meanings:

- `scanned` - the scan completed. "Clean" is `scanned` with `n_findings == 0`;
  "found keys" is a subset of `scanned`, not its own status.
- `not_found` - git reported the repository missing or private. Evidence of
  death (feeds the death rule).
- `unreachable` - network failure. Evidence of nothing; never counts as death.
- `timeout` - exceeded the clone/scan time limit. Kept separate because it is
  *not random*: large repositories hit it repeatedly.
- `scan_error` - our own code failed. A bug to fix, not a property of the repo.

## `data/scans/findings-<timestamp>.jsonl` - one line per credential found

| field | meaning |
|---|---|
| `repository_url`, `observed_at` | link to exactly one scan line |
| `file` | path relative to repo root. **Written only until 2026-12-22**, see below |
| `line` | 1-based line number. **Written only until 2026-12-22**, see below |
| `rule` | key from `detect.RULES` |
| `match_sha256` | fingerprint of the match; the credential itself is never stored |
| `path_class` | rules v3+: `test`, `eval`, `example` or `source` (`detect.path_class`). Missing on v1/v2 lines. A label, never a filter: analysis chooses. |

**From 2026-12-23 (session 21), findings lines no longer contain `file` or
`line`.** Rules v3 removes the fakes, so file + line on this public repo would
point straight at probably-live keys. The detector still computes them (it
needs the path for `path_class`); `scan.run_scan.PUBLISHED_FINDING_FIELDS`
decides what is written. Older lines keep both fields: append-only, nothing is
rewritten.

Facts about the scan (commit, rules version, status) live only on the scan
line, never copied into findings, so the two files cannot disagree.

## Not recorded, on purpose

Repositories whose HEAD has not changed since their last successful scan are
not re-scanned and get no new line: the code is byte-identical, and the
liveness file records that the commit did not change.
