# Do Leaked Secrets in MCP Servers Get Fixed? A Longitudinal Measurement of the Model Context Protocol Ecosystem

**Nicholas Pfeil, Horkos Research**
*Working draft, 2026-12-23. Preliminary: five weeks of credential data, under
a detector version that is being replaced. Every number here is regenerated
by `python -m analysis.report` (see `docs/results.md`); update the draft from
that file, never by hand-editing numbers.*

---

## Abstract

Security studies of the Model Context Protocol (MCP) ecosystem have so far
been snapshots: scan N servers once, report M problems. Snapshots can't
say whether problems get fixed, how long that takes, or whether the
ecosystem improves as it grows. We present a longitudinal panel study of
**23,367 MCP servers (19,352 source repositories)** drawn from the official
MCP Registry on 2026-09-11 and observed weekly. We record registry state,
repository liveness and, since 2026-11-17, hardcoded credentials in each
repository's current commit. In the first five weeks of credential
observation, about **1.2% of observed repositories carry a credential-shaped
string in non-test source code**, and **remediation is slow**: of 479 such
leaks, 5 were removed within the window, and a Kaplan-Meier estimate puts
**98.9% (95% CI 97.9-100%) still unfixed 28 days after first observation**.
Meanwhile the registry itself **more than tripled** (28,625 to 92,839 entries
in 14 weeks). We describe the measurement design, which is built so that
an unchanged repository can never produce a spurious "fixed" or "appeared"
event, the precision problems that come with secret detection at scale, and
the ethics of measuring other people's leaked keys.

## 1. Introduction

MCP lets AI assistants call external tools through small servers that
anyone can publish. The official registry lists servers by name, package
and repository, and it is growing fast. Its security problems are
familiar (leaked secrets, abandoned repositories, prompt injection through
tool descriptions), but they show up at a scale and pace where nobody
reviews each server.

Earlier work measures these problems at one moment. This study adds
time, and asks:

- **RQ1.** When a public MCP server leaks a credential, does it get fixed,
  and how long does that take?
- **RQ2.** Does having a disclosure channel go with faster remediation?
- **RQ3.** Is the ecosystem getting healthier as it grows, or accumulating
  unfixed problems?

Time-to-remediation is a survival question. Repositories that disappear,
or leaks still open when the data ends, are **censored**, not fixed. We use
survival analysis (Kaplan-Meier estimation, log-rank tests) instead of
the cross-sectional percentages a snapshot can report.

## 2. Data and measurement

### 2.1 Three tiers, weekly, unattended

| tier | what | how | since |
|---|---|---|---|
| 1 | registry snapshot | full walk of the registry API | 2026-09-08 |
| 2 | repository liveness | `git ls-remote` per repo: reachable? which commit? | 2026-09-13 |
| 3 | credential scan | shallow clone of each live repo's default branch; detector | 2026-11-17 |

All three run as scheduled GitHub Actions jobs on a public repository at
zero cost, commit their results back as append-only, timestamped JSON
Lines, and check in with a dead man's switch, so a silent failure becomes
an alert. Two registry snapshots are missing (weeks of 2026-10-12 and
2026-12-21); events in those intervals are interval-censored.

### 2.2 The panel

On 2026-09-11 we froze the panel: every registry server with a repository
field, 23,367 servers in 19,352 repositories. The panel never changes. That
separates "the same servers getting better or worse" from "new servers
arriving", which the registry series measures separately. 16,701
repositories were reachable in the first week and 16,294 in the latest.

### 2.3 Credential detection

The detector matches six unambiguous formats (AWS access key IDs, GitHub
personal tokens, Google API keys, Stripe live keys, Slack tokens, PEM
private keys). We deliberately left out generic `password=` patterns and
entropy heuristics. In a longitudinal study a detector that changes its
mind about unchanged code manufactures fake events, so **precision and
determinism matter more than recall**.

Three design rules follow:

1. **Never store a secret.** A finding is a SHA-256 fingerprint of the
   match. Private keys are canonicalized first (key type plus base64 body),
   so line endings, rewrapping and JSON escaping can't change identity.
2. **Scans are keyed by commit.** A repository is re-scanned only when its
   commit changes, or when the detector version changes. The second rule
   means every repository is re-scanned once under each new version, so a
   series never mixes detector versions.
3. **A precision audit before any rule change.** Totals-only, run on
   disposable CI machines (Section 5).

**Precision.** The first full scan (rules v2, 16,442 repositories) matched
4,219 strings in 657 repositories. An audit found about **92% were not
credentials**: fake keys in the test suites of secret-redaction tools,
placeholders (`ghp_xxxx...`, `AKIA1234...`), and a loose Slack pattern (1,009
of 1,010 matches fake). Rules v3 (from 2026-12-29) drops values that look
typed by a person (placeholder words, low character diversity,
keyboard/counting runs, machine-made alternating patterns) and tightens
Slack to the real token format. The audit predicts **342 matches in 115
repositories** would remain. Rules v3 also **labels** each finding by
location (`source`, `test`, `example`, `eval`) instead of dropping test
paths, because a real key pasted into a test file is still a leak.

All results below use rules v2 restricted to source paths. That removes
the largest class of fakes but not placeholders typed into source, so
**treat them as upper bounds** until v3 has accumulated weeks of data.

### 2.4 Events

A **leak** is one (repository, rule, fingerprint). A leak is **fixed**
when it is absent from the repository's current commit in **two observed
weeks in a row**, dated to the first; a key that vanishes for one week and
returns was moved, not fixed. A repository is **dead** after **three
consecutive** "not found" liveness checks, dated to the first; its open
leaks are censored there. Network errors count as neither.

The clock starts at the **first scan**, not the panel's start. A
commit first scanned in November that was already current in September
reveals September's state, but only for repositories that changed nothing
in between, so counting those weeks would bias every curve towards
"never fixed" (*immortal time bias*).

## 3. Results (preliminary)

### 3.1 Prevalence (RQ3)

| week | registry entries | repos observed | with a source leak |
|---|---:|---:|---:|
| 2026-11-16 | 65,427 | 15,325 | 177 (1.2%) |
| 2026-11-30 | 78,744 | 15,473 | 181 (1.2%) |
| 2026-12-15 | 92,839 | 15,482 | 193 (1.2%) |

Prevalence in the panel is flat at about 1.2% over five weeks while the
registry grows about 7,000 entries a week. Whether the *new* servers are
healthier than the panel requires scanning registry entries outside the
panel. That is the main extension for RQ3.

### 3.2 Time to remediation (RQ1)

479 source leaks in 227 repositories; 422 already present at the first
scan (left-truncated: their true age is unknown). Within five weeks, 5 were
fixed and 3 censored by repository death. Kaplan-Meier: 100% unfixed at
14 days, **98.9% (97.9-100%) at 28 days**; median not reached. Including
test, example and eval paths (1,871 leaks) gives 99.0% at 28 days, so the
result doesn't hinge on the path filter.

The early answer to RQ1 is that **leaked credentials in MCP servers mostly
stay put.** With 422 of 479 leaks predating observation, the typical leak
had already gone unfixed for an unknown time before we saw it.

### 3.3 Disclosure channels (RQ2)

Measurement A records whether each repository publishes a vulnerability
contact (a `SECURITY.md` in GitHub's three locations, with or without a
contact channel, or a README security section). It starts with the
2026-12-29 scan. On the four vendor repositories used for local testing, 3
had an in-repository policy with a contact; the fourth relies on an
organization-level default, which a clone can't see, so prevalence is a
**lower bound**. RQ2 will compare remediation curves between repositories
with and without a contact (log-rank test). The design is observational
(Section 5), so any difference is an association, not an effect of
disclosure.

### 3.4 Repo-jacking exposure

Measurement C asks, for each unreachable GitHub repository, whether its
**owner account** still exists. If it doesn't, anyone could register the
name and serve code under a registry entry that users trust. Its weekly
totals start after the 2026-12-28 liveness check. An early unauthenticated
sample of 30 owners found 2 missing (about 7%, 95% CI about 1-22%).

## 4. Limitations

- **Short window.** Five weeks of credential data; the study is designed
  for twelve months or more.
- **Detector version.** All credential results above are v2 upper bounds.
- **Fixed is not revoked.** Removal from the current commit leaves the key
  in git history and possibly still valid. Revocation can't be observed
  without using the key, which we never do.
- **Left truncation.** Most leaks predate observation.
- **Coverage.** Only servers with public source. 71% of registry entries
  list a hosted endpoint, and many of those have no public repository.
- **Lower bounds.** Org-level security policies and private vulnerability
  reporting aren't visible in a clone (Measurement A); renamed accounts that
  still redirect look alive (Measurement C).
- **Tool-description poisoning (Measurement B)** is not yet measured.
  The registry contains tool descriptions for only 67 of 92,839 entries, so
  they must be extracted from source; `docs/measurement-b-plan.md` estimates
  this is feasible for roughly half to two thirds of live repositories and
  proposes a census first.

## 5. Ethics

The study reads public source code only. It never installs, runs or calls
an MCP server, and never uses a credential it finds. Findings are stored as
fingerprints; from 2026-12-23 even the file path and line are no longer
published, because after removing the fakes those would form a public
directory of probably-live keys. Repositories that contain attack-example
files are cloned only on disposable CI machines, never on a personal
computer (after an antivirus incident in November 2026). Per-entry
repo-jacking results are encrypted or discarded; only totals are public.
**No one is contacted**: RQ2 is answered observationally, which keeps the
study from becoming an experiment on maintainers, and so it needs no ethics
board review. If a follow-up study notifies owners, it would need one.

## 6. Reproducibility

Code, data and every decision (`docs/sessions.md`) are in the public
repository. Every observation carries the time it was actually made, and
nothing is ever overwritten. `python -m analysis.report` regenerates every
number in this paper from `data/`; the statistical code is checked against
a published textbook dataset (`tests/test_survival.py`).

## 7. Next steps

1. Three or more weeks of rules-v3 data; then replace every v2 number.
2. First RQ2 comparison once Measurement A has covered the panel.
3. Measurement B census (how tool descriptions appear in source), then a
   decision on building the detector.
4. Extend RQ3 beyond the frozen panel to newly registered servers.
