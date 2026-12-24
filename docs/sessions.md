# Session log

One entry per working session. What we decided, what changed, what's open.
Future sessions read this first.

---

## Session 1 — 2026-09-05 — domain scoping

Deliberately no code. Mapped the problem space.

Established that "MCP server" means three different things — registry
metadata, published package/source, and running endpoint — and that prior
papers often conflate them. Verified the official MCP Registry API live: it
supports `updated_since` with cursor pagination, and every entry carries
`publishedAt`, `updatedAt`, `status` (`active`/`deprecated`/`deleted`) and
`statusChangedAt`. The status transitions are a free, timestamped "server
vanished" signal for censoring. `repository` is an optional field, which is a
sampling-frame limitation to be honest about.

Split security problems into conventional vulnerabilities (~7.2% prevalence in
prior work, credential exposure most common at ~3.6%, detectable with
deterministic tooling) and MCP-specific ones (tool poisoning ~5.5%, rug pulls,
exposed endpoints, token passthrough).

Key finding from the literature: published MCP scanners have ~45% mean
precision, ~24% recall, and ~16% pairwise agreement (MCPZoo, arXiv 2607.11086).
Concluded that detector *stability* matters more than coverage here, and that
LLM classifiers are dangerous as the outcome variable because the provider
silently changes the model underneath.

Novelty claim checked against five recent papers — all snapshots, none
longitudinal. Two are from 2026, so the literature needs rechecking every few
months.

Flagged that RQ2 (does disclosure accelerate remediation) is a causal claim
that is hard to obtain observationally, because disclosed vulnerabilities are
not a random sample. Unresolved.

Open: unit of observation; cohort design; RQ2 approach; storage format.

---

## Session 2 — 2026-09-07 — concept review

No decisions. Re-explained the study from scratch: what longitudinal means,
survival analysis, right-censoring, competing risks, why measurement
instability is the main threat, and why missed scheduled runs are data rather
than errors.

Corrected an important misconception: this study does **not** observe
breaches. It observes whether a weakness pattern is present in published code
and how long it persists. The clock runs from *first observation of the
finding* to *first observation of its absence* — both endpoints are properties
of our observation, not of the world, so all results are lower bounds.

---

## Session 3 — 2026-09-08 — scope locked, first code

**Decision: Tier 1 (registry metadata) + Tier 2 (published source) only. No
probing of third-party live endpoints.** Written up in `docs/ethics.md` as a
standing rule. Sandboxed dynamic analysis ("Tier 2.5" — running open-source
servers ourselves in a container) noted as a possible later extension that
would require its own written justification first.

Reasoning recorded in `docs/ethics.md`. Short version: consent, legal
exposure, measurement noise, and operational sustainability — plus the
observation that live probing buys a common signal ("built a scanner") at the
cost of the rare one (a year of clean data).

Started the first build step: characterising the sampling frame before
designing the schema, because the schema is the expensive decision and it
should be made against real numbers rather than assumptions.

Open: repository location; unit of observation; cohort design; RQ2 approach;
storage format.

---

## Session 4 — 2026-09-08/09 — first census, and the storage decision

`fetch_all_servers()` written and working. Nicholas wrote it; first version
unwrapped `entry["server"]` and discarded `_meta`, which would have thrown away
every timestamp in a longitudinal study. Corrected to store entries whole.
Standing rule from this: **store raw, reshape at analysis time.**

**First census: 28,625 entries, 28,625 unique names, 0 duplicates.** So
`version=latest` collapses versions correctly and 28,625 is the sampling frame.
29 MB uncompressed.

Characterisation of that snapshot:

| | count | share |
|---|---|---|
| with `repository` | 21,796 | 76.1% |
| — GitHub | 21,762 | 99.8% of those |
| — GitLab | 34 | 0.2% |
| with `packages` | 13,177 | 46.0% |
| with `remotes` | 16,512 | 57.7% |
| `active` | 28,303 | 98.9% |
| `deprecated` | 322 | 1.1% |
| `deleted` | 0 | — |

`publishedAt` spans 2025-09-09 to 2026-09-08 — the registry's entire life, so
there is almost no pre-study history to miss.

**The finding that changed the design: zero `deleted` entries.** Either nothing
has been deleted in a year, or deletion removes the entry from the API rather
than flagging it. We cannot tell from one snapshot, and the worse case has to be
assumed.

That kills the planned `updated_since` delta-fetch optimisation. A delta run
returns records that *changed*; a removed server does not appear in it at all,
because removal is an absence rather than a change. Deltas would have silently
destroyed the ability to detect disappearance, which is the censoring signal the
survival analysis depends on. **We therefore need the complete list of what
exists on every run.**

**Decision: Option A — full snapshot every run, gzipped, weekly.**

Reasoning: simplicity is the best predictor that an unattended job survives
twelve months; A's data can always be reduced to a manifest-plus-changes scheme
later, but a manifest scheme's data can never be expanded back into full
snapshots; and repo growth is not yet a measured problem. Revisit after four or
five snapshots by watching the size of `.git`.

Weekly cadence means every reported fix-time carries ±7 days of granularity,
which must be stated rather than reporting means to two decimals.

Side effect worth noting: choosing A defers the schema decision. Raw snapshots
can be reshaped into any analysis schema later, so the expensive, hard-to-reverse
choice does not have to be made now.

Open: RQ2 approach; detector set; scheduled workflow and its monitoring.

---

## Session 5 — 2026-09-08 — environment, and the gzip decision reversed

Housekeeping first. Repository created and pushed to
`github.com/nicholaspfeil/mcp-longitudinal-study`; "repository location" is
closed. Python 3.12.10 installed (this machine is **Windows on ARM64**, which
matters below), `.venv` created, `requests==2.32.3` installed.

**`pandas==2.2.3` will not install here.** No pandas 2.x release ships a
`win_arm64` wheel — checked against PyPI directly, not assumed. pip falls back
to building from source, which needs an MSVC toolchain. The first version with
an ARM64 Windows wheel is 3.0.0, a major release with breaking changes. Left
unresolved deliberately: nothing built so far needs pandas, and `characterize.py`
does its job with `json` + `collections.Counter`. Decide when a dataframe is
actually required. Note the asymmetry — the Linux x64 CI runner installs 2.2.3
fine, so `requirements.txt` currently works in CI and not on the dev machine.

**Reversed session 4's decision to gzip snapshots.** Full snapshots every run
stands — the reasoning about deletion being an absence rather than a flag is
untouched. Only the compression is reversed.

Measured it on the two real snapshots rather than arguing from file size:

|  | marginal cost of the 2nd snapshot |
|---|---|
| plain `.jsonl` | ~0.2 MB |
| gzipped `.jsonl.gz` | ~4.1 MB |

Git does not store files, it stores objects, and it *delta-compresses* similar
ones before zlib-compressing the result. Consecutive registry dumps are nearly
identical text, so git stores the second as a diff against the first. Gzip
destroys this: a `.gz` is high-entropy binary, so two gzipped files of nearly
identical input share no byte sequences, git cannot delta them, and every run
costs full size forever.

The argument that settles it regardless of churn rate: **plain JSONL's worst
case equals gzip's every case.** If a week's churn changed every line, git
would store ~4.3 MB — the same as a 4.35 MB `.gz`. Any churn below total, and
the delta wins. Gzip has no scenario where it comes out ahead.

At weekly cadence that is roughly 226 MB/year gzipped against 15–60 MB/year
plain. Session 4 said to revisit after four or five snapshots by watching
`.git`; this is that revisit, done early with a controlled comparison instead.

Consequences: both `.gz` files deleted, run 2 written as plain `.jsonl` and
verified lossless by SHA-256 round-trip, `characterize.py` reverted to reading
plain files. The 29 MB blob from `8c38199` stays in history permanently; not
worth rewriting for one file.

Also fixed: the `USER_AGENT` stale `TODO` and missing `https://` scheme, and a
docstring in `fetch_all_servers` that claimed entries were unwrapped to
`server` with `_meta` discarded, when the code correctly stores them whole.

**Cursor guard added** — the check the original stub asked for. Tracks every
cursor used in a `set` and raises if one comes back a second time.

Three details that are load-bearing:

- `next_cursor` is a separate variable from `cursor`. The old line
  `cursor = data.get(...)` read the new value and destroyed the sent one in
  the same statement; you cannot compare two values while holding one.
- The `if not next_cursor: break` must come **before** the repeat check.
  `cursor=None` means "send no cursor," which the registry reads as *start
  from the beginning* — so letting `None` past the guard would silently
  restart the walk and duplicate all 28k entries. This ordering is also why
  `None` never enters `seen_cursors`, so there is no collision with the
  initial value.
- A `set` rather than a single previous value, so `A → B → A → B` is caught
  as well as `A → A`. Costs ~287 strings.

Raises rather than breaks: a truncated snapshot on disk is indistinguishable
from a real one later and would read as a mass-deletion event in the survival
curves. Missing data is honest; corrupt data wearing a disguise is not.

Verified with a stubbed `fetch_page` — stuck cursor raises after 2 calls
(previously 1000 calls over ~17 minutes ending in a misleading `MAX_PAGES`
error), alternating cycle raises after 3, and normal/single-page pagination
does not false-positive.

**Caught during that run: `main()` was still writing `.jsonl.gz`.** The
previous commit reverted `characterize.py` but missed the writer, so the
storage decision was only half-applied and the third snapshot came out
compressed. Fixed, `gzip` import dropped, snapshot converted in place and
verified rather than re-fetching 287 pages for data already held.

Third census: 28,635 entries. Registry churn observed today: 28,625 → 28,632
→ 28,635 across roughly 2.5 hours.

Open: RQ2 approach; detector set; scheduled workflow and its monitoring; the
pandas pin.

---

## Session 6 — 2026-09-09/10 — the clock starts

`.github/workflows/snapshot.yml` written and **verified running**. Weekly,
Mondays 07:17 UTC, odd minute chosen because scheduled runs are best-effort
and top-of-the-hour schedules are the ones that get delayed or skipped. Manual
`workflow_dispatch` run went green and produced commit `9707a0a`, authored by
`github-actions[bot]`, containing a snapshot nobody made by hand.

**The study is now self-collecting.** From here, gaps in the series are
permanent.

Ordering rationale, worth keeping because it is not obvious: detectors were
deliberately deferred behind the scheduler. Registry metadata cannot be
reconstructed — the API serves current state only, so a tool description
edited tomorrow is gone. Source code can be reconstructed, because the
repositories are in git and a detector written in month four can be run
against any past commit. Collect what expires; compute what doesn't, later.

**Growth is much faster than estimated, and the estimate was bad.**

| | entries |
|---|---|
| 2026-09-08 19:17 (manual) | 28,635 |
| 2026-09-10 01:01 (robot) | 30,282 |

+1,647 in ~30 hours, about 55/hour. An earlier figure of ~4/hour in these
notes was extrapolated from a 2.5-hour window containing 10 new entries — far
too small a sample, and stated far too confidently. Treat it as retracted.

Field proportions moved at the same time: `repository` 76.1% → 77.1%,
`packages` 46.0% → 43.9%, `remotes` 57.7% → 59.7%. Proportions over ~29,000
records do not drift 1–2 points in 30 hours by themselves, so the new entries
have a different shape from the existing population — the signature of a bulk
import rather than organic growth.

Probably a burst; 5.8% per 30 hours would compound absurdly if sustained.
Watch it over the next few snapshots, because it bears on whether the sampling
frame is stable enough to be treated as a cohort at all.

Storage holding: `.git` is 5.2 MB against 114 MB of raw snapshots. The fourth
snapshot cost ~0.4 MB despite 1,647 new rows. Gzipped, the four would be
~17 MB.

Open: monitoring (deferred deliberately, do not let it slide); RQ2 approach;
detector set; the pandas pin; whether registry growth is a burst or a trend.

---

## Session 7 — 2026-09-10 — what the registry does not contain

Enumerated every server-level key across all 30,282 records rather than
inspecting one entry:

| key | coverage |
|---|---|
| `$schema`, `name`, `description`, `version` | 100% |
| `repository` | 77.8% |
| `title` | 60.1% |
| `remotes` | 59.7% |
| `websiteUrl` | 48.1% |
| `packages` | 43.9% |
| `icons` | 6.9% |
| `_meta` (server-level) | 4.2% |

**There is no tool-level data anywhere in the registry.** No `tools` key, no
per-tool descriptions, no key containing the substring "tool".

This constrains the research design and should not have to be rediscovered.
`domain-notes.md` names rug pulls — a tool description benign at approval time
and changed later — as the phenomenon *only* detectable with a time series,
and therefore as the novelty claim. **Tier 1 data cannot detect a tool-level
rug pull**, because the text sent to the model is not in what we collect.

What Tier 1 *can* measure longitudinally, and this is still substantial:

- `description` at the server level, **100% coverage**, ephemeral, and
  currently being captured weekly. A publisher rewriting their description is
  a coarse rug-pull-adjacent signal available for every server.
- `version` changes — the publisher shipped something.
- `status` transitions with `statusChangedAt` — the censoring signal.
- `name` as stable identity across snapshots.

Tool-level analysis requires Tier 2: tools are defined in source code, so they
must be parsed out of the cloned repository. This does not change the build
order — source code is in git and can be analysed retroactively, whereas
registry metadata cannot.

**Permanent hole in the sampling frame:** the ~22% of servers with no
`repository` (about 6,700) can never be analysed at tool level by any route
this project permits. Live probing would reach them; `ethics.md` rules it out.
State this in any write-up rather than burying it.

**Naming collision worth remembering:** `_meta` appears at the server level in
4.2% of records and is publisher-supplied. The `_meta` this study depends on
is one level up, on `entry`, and is present 100% of the time. Writing
`server.get("_meta")` returns `None` for 96% of records and fails silently.

Open: monitoring; RQ2 approach; detector set; the pandas pin; whether registry
growth is a burst or a trend.

---

## Session 8 - 2026-09-10 - the run that proved the gap

First scheduled-workflow failure, and it found a real design hole rather than
a bug in the workflow.

```
page 52  OK   com.openmedici/public:0.1.0
page 53  500 Server Error: Internal Server Error
```

One transient 500 from the registry on page 53 of ~303. `fetch_page` called
`raise_for_status()` with no retry, so the exception propagated, 52 pages of
good data already in memory were discarded, nothing was written, and the run
exited 1.

**Why this was urgent rather than annoying.** A walk is ~300 requests; weekly
for a year is ~15,700 requests against a free public API with no SLA. At that
volume a transient failure is not a risk being accepted, it is an event being
scheduled. Each one costs a week of the series permanently, because the
registry only serves current state and Monday does not come back.

**Fix: `urllib3.Retry` mounted on a `requests.Session`.** Chosen over a
hand-rolled loop because it also catches connection-level failures that
`except HTTPError` would miss, and because it implements exponential backoff,
which is the polite behaviour `ethics.md` asks for when a server is
struggling. The Session also reuses connections across the ~300 requests
instead of reopening each time.

Retry policy, and the reasoning behind which errors qualify:

| status | retried | why |
|---|---|---|
| 500, 502, 503, 504 | yes | the server broke; almost always transient |
| 429 | yes, honouring `Retry-After` | we are going too fast; slow down |
| connection errors, timeouts | yes | network blip |
| 4xx | **no** | we sent something wrong; retrying sends the same wrong thing and turns our own bug into a silent hang |

Verified against a local server that returns 500s on demand: three 500s then
success is absorbed in ~6s and returns data; a permanently broken server
raises `RetryError` after 6 attempts rather than hanging.

`urllib3==2.7.0` added to `requirements.txt` - it is now imported directly
rather than arriving as a hidden dependency of `requests`.

Also bumped `actions/checkout` to v5 and `actions/setup-python` to v6 ahead of
the Node 20 deprecation. Warnings now, hard failures later, and this job is
meant to run untouched for twelve months.

**Known remaining gap:** a run is still all-or-nothing. Retries cover a blip;
a sustained registry outage still costs the week. Partial-progress resumption
is possible but not built, and is probably not worth it until an outage
actually costs something.

Open: monitoring (secret still not set); RQ2 approach; detector set; the
pandas pin; whether registry growth is a burst or a trend.


---

## Session 9 - 2026-09-10 - the robot is complete

Workflow green, healthchecks.io green. Commit `f794e22` was produced by
`github-actions[bot]` with no human involved beyond pressing the button.

**The observation infrastructure is finished.** From here the study collects
itself weekly, and if it stops, something outside GitHub will say so.

What the two alarms cover, and why both are needed:

| failure | detected by | latency |
|---|---|---|
| run happens, run fails | GitHub failure email (verified working) | immediate |
| run never happens at all | healthchecks.io, absence of a check-in | up to period + grace (~8 days) |

GitHub cannot detect the second case: no run means no failure means no email.
The check-in service is deliberately outside GitHub because a monitor inside
the system it monitors cannot see that system being down - and the specific
worry, the 60-day inactivity rule disabling the schedule, is exactly that
case. Whether bot commits reset that clock is still unverified; the alarm now
means we find out within a week rather than at analysis time.

The check-in step is last in the job and guarded by `if: success()`, so a run
that fetches but fails to commit does not report health.

**Growth is bursty, and cannot yet be estimated.**

| snapshot | entries | delta | interval | implied rate |
|---|---|---|---|---|
| 09-08 17:46 | 28,625 | - | - | - |
| 09-08 18:41 | 28,632 | +7 | 55 min | ~7/hr |
| 09-08 19:17 | 28,635 | +3 | 36 min | ~5/hr |
| 09-10 01:01 | 30,282 | +1,647 | 29.7 h | ~55/hr |
| 09-10 01:45 | 30,299 | +17 | 44 min | ~23/hr |

Rates of 5, 7, 23 and 55 per hour from the same series. That is not noise
around a mean, it is bursty arrival, consistent with the bulk-import reading
of the +1,647 window. No rate should be quoted from this: five observations,
four of them clustered in two short windows, wildly uneven spacing. The weekly
runs will produce the first evenly-spaced series, and even spacing is the
point of the cadence rather than the frequency.

**Next: the diffing code.** Compare snapshot N to N-1 and emit an event
stream - appeared, description changed, version changed, status changed,
disappeared. This is the first code that uses the time dimension at all, it is
core research logic so Nicholas writes it, and there are already five
snapshots with real events in them to test against. It will also stress-test
the assumption that `name` is a stable identity across snapshots, which
everything downstream depends on.

Open: RQ2 approach; detector set; the pandas pin; whether the 60-day
inactivity rule is actually reset by bot commits (watch for it around
2026-11-09).


---

## Session 10 - 2026-09-10 - first diffs, and three findings that change the design

`diff_snapshots()` written and working. Compares two snapshots by name and
emits appeared / disappeared / version_changed / description_changed /
status_changed. Prints a summary rather than writing events, deliberately -
the event schema is the same kind of expensive decision as the storage schema
and should be made against real numbers.

Sanity check on the 44-minute pair: 30,282 -> 30,299, appeared 17,
disappeared 0, net +17. Consistent.

The three separate `if` statements rather than `if/elif` paid off immediately:
`io.gjalla/mcp` changed version AND description in the same window, so it
belongs in two lists. An `elif` would have silently dropped one on the first
real run.

### Finding 1: deletion is invisible in `status`

Six servers vanished between 09-08 19:10 and 09-10 00:55. **All six were
`active` when last seen.** No snapshot has ever contained `status: deleted` -
checked across all five.

Servers are not marked deleted. They are removed from the API silently.

This confirms the worst-case assumption from session 4, which is what killed
the `updated_since` delta-fetch and forced full snapshots. A delta run returns
records that changed; a removed record does not appear at all, because absence
is not a change. **The storage architecture argued for on theory is now
empirically vindicated.**

Consequence: the censoring signal must come from set difference between
consecutive snapshots, not from the `status` field. And there is no
`deletedAt`, so death times are **interval-censored** with interval width
equal to the polling gap - plus or minus seven days at weekly cadence. State
this; do not smooth it.

### Finding 2: status transitions are reversible

`('io.gjalla/mcp-server', 'deprecated', 'active')` - a server went backwards.
Corroborated by the deprecated counts: 322 -> 333 -> **332**.

Deprecation is a phase, not an exit. A server can deprecate and revive,
possibly repeatedly. Treating the first `deprecated` as "left the study" would
bias every fix-time estimate in a direction undetectable after the fact. The
survival model needs reversible states or recurrent events, not a simple
absorbing-state progression.

### Finding 3: one publisher is 83% of growth

Of the 1,653 entries that appeared in the 30-hour window:

| publisher | new entries |
|---|---|
| `io.github.sadri-dridi` | **1,376 (83.2%)** |
| `io.github.BuilderIO` | 13 |
| `com.bestremotetools` | 12 |

One publisher mass-producing trivial single-purpose servers - `tz-asia-muscat`,
`lang-mr`, `unicode-len`. Not organic growth.

**Most consequential finding for research design.** The sampling frame is not
a sample of the MCP ecosystem, it is substantially a sample of whoever is
bulk-publishing that week. Any aggregate claim of the form "X% of MCP servers
have credential exposure" would be dominated by one person's code style.

`domain-notes.md` anticipated this - "a smaller, well-chosen, stable cohort
beats a large sloppy one." There is now hard evidence for it. Cohort design
moves from a deferred question to the next real decision: probably per-
publisher analysis, or a cap, or reporting weighted and unweighted side by
side.

Open: cohort design (now urgent); how to model reversible status; RQ2
approach; detector set; the pandas pin; the 60-day inactivity question
(watch 2026-11-09).


---

## Session 11 - 2026-09-10/11 - the panel is frozen

**Decision: analysis strategy is Option B - open population, report both.**
Everything keeps being collected. Statistics get computed twice: once over all
servers present that week, once over the frozen panel. Charts carry two lines
and an explanation of why they differ.

**Decision: panel membership is every server with a `repository` field.**
23,367 members, 77.1% of the snapshot, from 13,030 distinct publishers
(23,331 GitHub, 36 GitLab). 284 were already deprecated at freeze time and are
deliberately included - deprecation is a state being measured, and excluding
it would bias the panel toward servers that were healthy on day one.

Written to `data/panel-2026-09-11.json`, 8.1 MB, frozen from
`registry-20260910T014555Z.jsonl` observed 2026-09-10T01:39:22Z.

### Why a panel at all, and why today

Without a decision, the default was a repeated cross-section - "whatever is in
the registry that day." That is the wrong instrument for measuring change,
because the thing flowing in is not like the thing already there.

Stock and flow turn out to differ sharply here:

| | |
|---|---|
| stock: 30,299 servers from 18,175 publishers | diverse - 16,302 publishers have exactly one server, biggest is 5.0% of total |
| flow: +1,647 in one 30-hour window | concentrated - 83.2% from a single publisher |

The population is a long tail; the arrivals are lumpy. For RQ3 ("is the
ecosystem getting healthier") that gap is fatal if ignored: a bulk publisher
uploading 3,000 trivial clean servers would move the aggregate vulnerability
rate down, and the finding would read as improvement when nothing improved.

Freezing today rather than later is the whole point. Picking a panel in March
would select from servers that still exist in March - selecting for servers
that do not die, then measuring how often they die. That is survivorship bias,
and it yields a clean, wrong answer. The list is cheap to write now and
impossible to reconstruct honestly later.

### The write-once guard

`scan/freeze_panel.py` refuses to run if any `data/panel-*.json` exists, and
exits non-zero. Verified by running it twice. The guard is deliberately a hard
stop rather than a warning: the failure it prevents is silent, six months
delayed, and invalidates the study rather than breaking it. Changing the
membership rule now requires writing down why here first and moving the old
file aside by hand, so the decision leaves a trace.

Servers without a repository (6,932) are not panel members but continue to be
collected weekly and remain available for Tier 1 analysis. They can never
enter Tier 2 - no source to read - which is a permanent hole in the frame,
already recorded in session 7.

Open: how to model reversible status; RQ2 approach (unresolved since session 1
and possibly not answerable observationally - decide whether to drop it);
detector set; the pandas pin; the 60-day inactivity question (watch
2026-11-09).


---

## Session 12 - 2026-09-12/13 - first Tier 2 observation

`check_repos` ran on Actions and produced the first repository liveness
observation: `data/repo-state/repos-20260913T042248Z.jsonl`, 23,367 records,
6.5 MB, about 13 minutes wall clock.

| | | |
|---|---|---|
| reachable | 19,870 | 85.0% |
| unreachable | 3,497 | 15.0% |

**15.0% falls inside the 12.2-20.5% interval predicted from a 300-repo random
sample**, which is the check that matters: a half-failed run would have
reported thousands of extra dead repositories and looked like a catastrophic
week for the ecosystem rather than a broken observation.

Breakdown of the unreachable: 3,462 not found (deleted, renamed or private),
19 auth-wanted, 16 other. **Zero timeouts and zero rate limiting** - 23,367
unauthenticated git requests from one runner IP in 13 minutes did not trip
GitHub's abuse protection, which was the anticipated failure. Median check
0.26s, p95 0.45s, max 2.97s.

Local runs had been killed for memory twice; the runner handled it without
difficulty and faster than the laptop, so Tier 2 collection belongs on Actions
permanently.

### The 3,497 are left-truncated, not events

They were already gone the first time we looked, so their death times are
unobservable and unrecoverable. The Tier 2 survival cohort is therefore the
**19,870 repositories caught alive**; only those can contribute an observed
duration. The dead 3,497 remain a finding about data quality - the registry
does not validate `repository`, and roughly 15% of the links are already rotten
- but they cannot enter a survival curve. State this explicitly in any
write-up rather than burying it.

There are now two independent clocks running: registry-entry presence (Tier 1,
5 observations) and repository reachability (Tier 2, 1 observation). A server
can exit via either without the other, which is the competing-risks structure
identified in session 10, now actually instrumented.

Open: detector pattern list and rules_version policy (both decided by
Nicholas, unresolved); HEALTHCHECK_URL_REPOS not yet set so the repo-check job
has no alarm; RQ2 approach; the pandas pin; first scheduled unattended runs
fire Monday 2026-09-14.


---

## Session 13 - 2026-09-14/16 - first unattended runs, three infrastructure failures

The first scheduled Monday. Both jobs fired; one produced nothing, and the
reasons are worth keeping because none of them were in the research code.

**Failure 1 - the snapshot job was killed by its own timeout.** Scheduled
07:17, ran 30m23s against a `timeout-minutes: 30` set with what looked like 6x
headroom over a ~6-minute walk. The retry logic is what consumed it: every 5xx
backs off 2/4/8/16s, and across 300+ pages a flaky hour compounds into hours.
Killed mid-walk, so no commit and no Monday observation. Raised to 120
minutes - an idle runner is free on a public repo, a lost week is not.

**Failure 2 - the alarm could not report it.** healthchecks stayed green and
was not wrong: last ping was 2026-09-10, period one week, so it was not due
until the 17th. But that means a Monday failure would not surface until
Thursday - nine days of silence on the collector whose data cannot be
backfilled. "Did it run" and "did it fail" are different questions and only
the first was instrumented. Both workflows now ping `<url>/fail` on failure,
which turns the check red immediately. This cannot catch a job killed by the
job-level timeout, since GitHub cancels remaining steps; the raised timeout is
the defence there.

**Failure 3 - the bot push was rejected.** A manual re-run collected 32,316
entries correctly, committed them, then failed to push: the job had checked
out 8dbdda8 and a human pushed deb3ab6 while it was collecting, making its
push a non-fast-forward. The runner was discarded with the snapshot on it, so
a correct collection produced no data. Both workflows now rebase onto
origin/main and retry five times.

Rebasing is unconditionally safe here because every observation is a new
timestamped file that nothing else touches. That falls out of the append-only
rule, which was adopted for data integrity and turns out to also make
concurrent writes recover automatically.

The `/fail` ping earned its keep on its first outing - failure email arrived
in minutes rather than on Thursday.

The repo check ran unattended successfully but **6h42m late** (scheduled
08:23, observed 15:05). Best-effort scheduling is real, not theoretical, and
this is why `observed_at` is recorded at run time rather than inferred from
cron.

### First week-scale Tier 1 diff (09-10 to 09-16, 6 days)

| | |
|---|---|
| appeared | 2,032 |
| disappeared | 15 |
| version_changed | 1,374 |
| description_changed | 271 |
| status_changed | 11 |

**The 83% publisher concentration was a burst, now confirmed.** Top publisher
is 28.1% of new entries over this window against 83.2% in the 30-hour window,
and growth slowed from ~1,300/day to ~336/day. The ecosystem is not
permanently dominated by one publisher, but it can be for a day - which is
precisely the distortion the frozen panel exists to survive.

271 description changes in six days, ~45/day, is the rug-pull-adjacent signal
at usable volume.

### First Tier 2 diff (09-13 to 09-14, 1.4 days)

12 repos died, **5 came back**, 3,102 gained commits, 20,248 unchanged.

**Repos revive, so a single unreachable observation must not count as death.**
One of the 12 "deaths" was `gitlab-org/gitlab` - GitLab's own flagship
repository, which plainly did not die. Transient failure. A death rule needs N
consecutive unreachable observations, and choosing N is an open research
decision. Without it every network hiccup manufactures a death event.

**Repository URLs are not unique.** `com.trustycap/trustycap` and
`com.trustysweep/sweep` both point at `TrustyCap-Technologies/trustycap-mcp`.
A finding in that repo would be counted twice, so any per-server prevalence is
silently repo-weighted. Measure how common this is before quoting a
prevalence.

**Clone budget is tighter than hoped.** 3,102 repos changed in 1.4 days
(15.6% of live). A week is plausibly 30-40%, so 6,000-8,000 clones at ~3.4s -
6 to 7.5 hours, over the 6-hour job limit. The scanner will need to be a
sharded matrix job, not a loop.

Open: `scan_text()` unwritten - the only thing blocking an actual security
measurement; N for the death rule; duplicate-repo prevalence; scanner
sharding; RQ2; the pandas pin.


## Session 14 - 2026-09-16 - scan_text() written

*Logged retroactively in session 15; reconstructed from commit f9828ce.*

Nicholas wrote `scan_text()`, the body of the credential detector: every line,
every rule against that line, and `finditer` rather than `search`, because
each shortcut causes its own undercount. Allowlisted placeholders are skipped
by exact matched text, so a real key on the same line as an example still
counts. Verified with six hand-made fixtures, then against nine real MCP repos
(802 files, zero findings). Because zero findings is also what a broken
detector returns, canaries were planted in a real checkout: a live-format key
was found, `AKIAIOSFODNN7EXAMPLE` was not, and a key inside `node_modules` was
never walked. The fixtures were not saved as tests.

Open: everything from session 13, plus the detector still runs only by hand.

## Session 15 - 2026-09-30/10-06 - restart, gap audit, scan pipeline design

New Claude session (the old app session broke); re-oriented from this log.
Both workflows ran unattended on 09-21, 09-28 and 10-05.

Gap audit, in priority order: (1) no scan pipeline, so no security data yet;
(2) "fixed" is undefined - removed from HEAD is not the same as revoked, since
the key stays in git history; (3) `private_key_block` matches only the PEM
header, so every private key gets the same fingerprint - left for Nicholas to
reason through; (4) `ethics.md` has no policy for live credentials we find,
which is tied to RQ2; (5) the death rule's N; (6) **registry snapshot files
grow ~3 MB/week (32.7 -> 37.2 MB); GitHub warns at 50 MB and rejects files over
100 MB, around 2027-03 at the current rate - inside the study window**; (7) no
saved tests; (8) `next-step.md` stale since 09-09.

Measured on 2026-09-28: 19,478 live panel servers but only **16,314 unique
repo URLs - 16% of live servers share a repo**. That partly answers the
duplicate-repo question. 4,422 URLs (27%) changed HEAD week over week.

Decided: the scan pipeline is keyed by repository URL, not by server.
Shallow clone with `--filter=blob:limit=1m` (matches `MAX_FILE_BYTES`),
sharded as an Actions matrix. Claude writes the plumbing; Nicholas decides
(A) which repos get scanned each week, (B) the output row schema - the crux,
since a clean repo currently leaves no row, so clean / failed / unscanned are
indistinguishable - and (C) which SHA is recorded. Then he writes
`select_repos()`.

Nicholas then decided all three. B: two files, `scans-*.jsonl` with one line
per repo *attempted* (clean or not), and `findings-*.jsonl` with one line per
key, linked by `(repository_url, observed_at)`. Status values are `scanned`,
`not_found`, `unreachable`, `timeout` and `scan_error`, plus `n_findings`.
He first proposed skipping clean repos for size and speed; pushed back,
because absence can't tell "clean" from a crash or timeout, and it costs about
1 MB/week. He then derived the two-file design himself. C: record the SHA
actually cloned. A: compare liveness against the last *successfully scanned*
SHA, not last week's liveness SHA, or a repo whose first scan failed is never
retried. Written up in `docs/scan-schema.md`.

`select_repos()` (in `scan/worklist.py`, renamed from `select.py` to avoid
shadowing the stdlib) was written by Claude at Nicholas's explicit request,
breaking rule 2 for this function, after two rounds of confusion about the ask.
It was followed by a line-by-line walkthrough. Takeaway for future sessions: he
does better with one concrete question at a time than with a docstring brief.
Checked on 10-05 data: 16,596 to scan (equal to unique live URLs, since nothing
has been scanned yet) and a hand-made case covering duplicates, timeout retry,
unchanged and unreachable repos.

2026-10-11: Claude wrote `scan/run_scan.py` and `.github/workflows/scan.yml`
(plumbing). Sixteen shards keyed by SHA-256 of the URL, eight running at once
with 3 workers each, 180 s clone timeout, plain `--depth 1` clone. The planned
`--filter=blob:limit=1m` was dropped: on a partial clone, checkout lazily
fetches the filtered blobs anyway. LFS smudge is off, symlinks are checked out
as plain files, and shards fan in through artifacts to one commit. Runs Tuesday
06:41 UTC. Verified on 12 real repos and a canary repo. Not pushed: fix #3
first, so the first full scan isn't spent on rules v1.

Open: #3 (Nicholas); `HEALTHCHECK_URL_SCAN` secret; push, then a smoke run
with commit off, then the first full scan; snapshot file-size deadline.

## Session 16 - 2026-11-09 - catching up after four weeks

**Known gap: no Tier 1 registry snapshot for the week of 2026-10-12.** The
scheduled run failed in "Fetch registry snapshot" after 6m27s, and the
healthcheck alarm fired as designed. The step log was never read and the run
was never repeated, so the cause is unknown. A registry state can't be
reconstructed after the fact, so the gap is permanent: the 10-05 -> 10-19
interval is two weeks wide, and Tier 1 events in it are interval-censored
across 14 days. Tier 2 (liveness) ran normally that day. Lesson: an alarm that
fires but isn't acted on the same day still costs the observation; the cheap
fix was a manual re-run on 10-12.

The `ubuntu-latest` -> Ubuntu 26 migration (from 10-19) went through without
breaking anything: every run on 10-19, 10-26, 11-02 and 11-09 succeeded.

Session 15's seven local commits were rebased onto the bot commits; still not
pushed. Work list on 11-09 data: 16,457 repos.

**Later the same session, at Nicholas's direction ("no more asking questions,
just build it"):** he explicitly set aside CLAUDE.md rules 1 and 2 to get the
scanner finished. So everything below was written by Claude, not him. Each
change was explained afterwards rather than decided together beforehand.

- **Private-key fingerprint bug fixed (gap #3); `RULES_VERSION` 1 -> 2.** v1
  matched only the `-----BEGIN ... PRIVATE KEY-----` line, because `scan_text`
  hands each pattern one line at a time, so every RSA key in the world got the
  same fingerprint. Nicholas confirmed the fingerprints collide, and chose
  option (a): match whole BEGIN..END blocks. Now `scan_private_keys()` runs
  over the whole file. BEGIN and END must name the same type, and the body is
  capped at 10,000 chars. Identity is the key type plus the body's base64
  characters only, so CRLF vs LF, re-wrapping, YAML indentation and JSON `\n`
  escaping (the Google service-account format) all give one fingerprint.
  Bodies under 60 base64 chars are treated as placeholders. Trade-off: a
  BEGIN line with no END no longer counts. No scan data existed yet, so
  nothing needs re-scanning.
- **First test suite:** `tests/`, stdlib `unittest`, so no new dependency.
  24 tests: the six session-14 fixtures, private keys, `select_repos`, and the
  snapshot layout. Checked against the v1 detector: 5 tests fail there, so the
  tests can catch the bug. The scan workflow runs them before every scan.
- **Snapshot size (gap #6) was urgent.** Files reached 61.9 MB on 11-09,
  growing ~5.5 MB/week, which would hit GitHub's 100 MB push limit in late
  December. New snapshots are now `data/raw/registry-<stamp>/part-NNN.jsonl`,
  each under 40 MB. Old single files are untouched (append-only).
  `scan/snapshots.py` is the only code that knows the layout; `diff`,
  `characterize` and `freeze_panel` now read through it. Verified by
  re-writing the real 11-09 snapshot: 60,528 records byte-identical across 2
  parts, and `diff` against the original reports zero events.

Open: `HEALTHCHECK_URL_SCAN` secret; a manual smoke run of the scan
(limit 5, commit off) before the first scheduled full run on Tuesday 11-17;
the 11-16 snapshot is the first in the new layout, so check it landed;
undecided: death-rule N, the definition of "fixed", and a live-key disclosure
policy (RQ2).

## Session 17 - 2026-11-17 (first scan results, Defender incident, laptop guard)

The first full v2 scan (11-17) covered 16,442 repos. 655 had findings, but
most were false positives: fake keys in the test files of secret-redaction
tools, placeholders like `ghp_xxxx...`, and a loose Slack pattern. I wrote a
one-off precision audit in my scratch folder (NOT in this repo) that
re-cloned those 655 repos **on Nicholas's laptop**. That was a mistake.
Windows Defender quarantined attack-example files from several of them
(prompt-injection corpora, exploit tests) between 14:19 and 15:33, left
`audit-*` folders in Temp that couldn't be deleted while it held them, and
the audit's report was lost. Nothing was scheduled; the ~30 min spacing was
the audit's progress through the repos. Changes, all written by Claude at
Nicholas's request ("use your best judgement"):
- `select_repos()` now only counts scans by the current `RULES_VERSION`, so a
  rules bump re-scans every live repo.
- `run_scan.py` refuses a full scan unless `GITHUB_ACTIONS=true`. Locally it
  takes `--repos-file tests/safe_repos.txt` (4 vendor repos that scanned clean)
  and writes to the gitignored `local-scans/`, never `data/`.
- `sweep_leftovers()` deletes `mcpscan-*` folders at the start and end of
  every run and prints how many remain, instead of failing silently.
- Decided NOT to skip tests/corpus folders: a key in a test file is still a
  leak, and v3 needs to see those paths to label them.
- 30 tests pass.
Open: re-run the precision audit as a manual Actions workflow (never local),
then design rules v3 from its counts. Research decisions still Nicholas's:
the death rule N, the definition of "fixed", and a disclosure policy for live
keys.

## Session 18 - 2026-11-28 (precision audit moved to Actions)

Status check: the 11-23 snapshot, the 11-23 repo check and the 11-24 scan all
ran on schedule and succeeded. The scan covered 2,769 repos (only repos that
changed or are new), still under rules v2. No Defender detections since
2026-11-17. The precision audit is now `scan/precision_audit.py` with its own
workflow (`precision-audit.yml`, manual or on push of the audit code). It
refuses to run off Actions, sweeps its clones, and commits a totals-only
report to `docs/audits/`. On purpose, the report never names a repo or file:
a match that survives every filter is a likely REAL key, and the repo is
public. 37 tests pass. Open: read the audit report, then write rules v3.
**Ethics question for Nicholas:** the committed findings files already list
repo + file + rule for every match, publicly. Once v3 separates real-looking
keys from fakes, that becomes a public map of probably-live credentials.
Needs a decision before v3 ships (options: commit only fingerprints and rule,
keep file paths out of the public repo, or delay publication).

## Session 20 - 2026-12-01 (Measurement C: repo-jacking, scaffolded)

Branch `repojack` (from main; not merged, not pushed). Nicholas asked for a
weekly repo-jacking measurement: for Tier 2-unreachable GitHub entries, does
the owner account still exist? Decisions he approved: (1) he writes the
classifier, `classify_entry` in `scan/repojack.py` (stub; the docstring and
`tests/test_repojack.py` are the spec), Claude wrote the plumbing; (2) only
TOTALS are committed, because a per-entry list of missing owners in a public
repo is a target list, which would break his "disclose privately to the
MCP Registry maintainers first" rule; (3) the class is `owner_missing`, an
upper bound, not "jackable", since GitHub retires some names and we can't
test registrability without registering (never). Two corrections Claude
made while building, flagged for Nicholas: the Actions token allows 1,000
REST calls an hour, not 5,000, so lookups use GraphQL batches of 50 (~130
queries, not ~5 hours); and artifacts of a public repo are downloadable by
any signed-in user, so the per-entry rows are encrypted with a
`REPOJACK_KEY` secret, and with no secret set they are deleted. Wiring: its
own workflow `repojack.yml` (runs after a successful repo check, plus manual
and push-smoke), runs the tests first, commits `data/repojack/totals-*.json`,
own healthcheck `HEALTHCHECK_URL_REPOJACK`. `repo-check.yml` and `data/`
untouched. 38 tests: 15 plumbing green, 23 classifier red until he writes it;
all 38 pass against a throwaway reference (not committed). Local smoke
(REST, unauthenticated, reference classifier, 11-30 Tier 2 file): 3,829
unreachable, 3,815 on GitHub, 2,389 distinct owners, 1 with an unregistrable
name; first 25 entries (10 owners): 1 `owner_missing`, 24
`repo_missing_owner_exists`, canary redirect detected. Random 30 owners: 2
missing (~7%, CI ~1-22%), so expect very roughly 20-500 missing owners.
Not covered: renamed accounts that still redirect (Tier 2 sees them as
alive), the textbook case; possible later measurement. GraphQL path tested
only with fakes, not yet against GitHub. Open: Nicholas writes
`classify_entry`; Claude reviews; set secrets `REPOJACK_KEY` (and
`HEALTHCHECK_URL_REPOJACK`); push branch (push-smoke runs, limit 50, no
commit); merge with his OK; draft the private report to the registry
maintainers before any per-entry data is published.

## Session 19 - 2026-11-29 (Measurement A: security contact, scaffolded)

Branch `security-contact` (from main; not merged, nothing pushed to main).
Nicholas set the working rules back to CLAUDE.md: he writes detector logic,
Claude writes plumbing, schema changes are proposed first, and no full scans
run locally. He then said "do it to the best of your judgment" on the four
open choices, so Claude decided: (1) in-repo policy only, with org-level
`.github` defaults and private vulnerability reporting as possible LATER
fields, so the measurement under-counts and says so; (2) README contact
recorded as its own lower-confidence field; (3) new fields on the scan line,
not a new file, because the answer is a function of the commit; (4) its own
counter, `CONTACT_VERSION`, independent of `RULES_VERSION`. What exists:
`scan/contact.py` (constants, and a `find_security_contact` stub whose
docstring is the spec); `tests/test_contact.py` (27 tests, including
must-not-match cases), proven satisfiable against a throwaway reference
implementation that was NOT committed; the wiring in `run_scan.scan_one`
(own try, so a contact bug can't cost the credential line, plus a failure
count in the run summary); `select_repos` now also needs the current
`contact_version`, so merging triggers one full re-scan (backfill); and the
schema in `docs/scan-schema.md`. Locally on the safe list with the reference:
3 of 4 vendor repos have a root SECURITY.md with a channel; Cloudflare has
none in-repo (likely an org default, which is the expected under-count).
GitHub's docs confirm the precedence (.github, root, docs) but don't state
accepted extensions/case or show the template text, so `TEMPLATE_MARKER` is
unverified. Open, in order: Nicholas writes `find_security_contact` until
`python -m unittest tests.test_contact -v` passes; Claude reviews; smoke run
on Actions (limit 5, commit off); merge with his OK. Also still open: branch
`rules-v3` (rules v3, 46 tests) waits on the decision about publishing file
paths in findings; merging A and v3 together saves one full re-scan.
Measurement B not started (investigation first, after A is merged).

## Session 21 - 2026-12-23 (registry outgrew the page limit)

**The 2026-12-21 registry snapshot failed, and so did a manual re-run on
12-23.** Cause: `MAX_PAGES = 1000` in `scan/fetch_registry.py`, a rail meant
to stop an infinite loop. The registry grows ~7,000 entries (~70 pages) a
week: 92,839 entries (929 pages) on 12-15, past 100,000 by 12-21, so the walk
hit the rail at page 1,000 and raised, throwing away 1,000 good pages. The
step log's failing line, 1,023, about one line per page, gave it away. Fix
(branch `fix-max-pages`, written by Claude): `MAX_PAGES = 10_000`, plus a
`::warning::` at 5,000 pages, shown on the run page, because the 120-minute
job timeout becomes the real limit at ~6,700 pages. New
`tests/test_fetch_registry.py` (5 tests, fake registry, no network) fails on
the old value. **Gap:** no snapshot for the week of 12-21; the first good
snapshot after merging is observed whenever it runs, so the 12-15 -> next
interval is wider than a week and Tier 1 events in it are interval-censored.
snapshot.yml, data/ and the schedule untouched. Not on main until Nicholas
OKs the push. Other state: `rules-v3` and `security-contact` still waiting
on him; a local-only `repojack` branch (Measurement C, from 12-01) was never
pushed.

**Later the same session: "complete the project to its fullest".** Claude
asked the open questions first; Nicholas's answers (2026-12-23):
(1) merge finished, tested branches to main without asking each time;
(2) **Claude writes all remaining research logic**, marked as such in the
code; (3) findings stop publishing `file` and `line`; (4) RQ2 is
**observational only**: nobody is contacted and no key is tested; (5)
**death rule N = 3** not-found weeks in a row; (6) **fixed = absent 2
observed weeks in a row**; (7) scope: ship A and C, investigate B but don't
build it; (8) deliver analysis code, a weekly report and a paper draft.
What landed on main, in order: the `MAX_PAGES` fix; rules v3 (rebased);
the publication change (`run_scan.PUBLISHED_FINDING_FIELDS`); Measurement
A with its detector (`find_security_contact`, written by Claude); Measurement
C from the local-only `repojack` branch with `classify_entry` (written by
Claude), whose push smoke test passed on Actions; `docs/measurement-b-plan.md`
(registry has tool descriptions for only 67 of 92,839 entries; in the four
safe repos 137 of 140 tool descriptions are string literals, an upper bound;
census proposed first); and `analysis/` (Kaplan-Meier and log-rank in plain
Python, checked against the Freireich 1963 textbook data; `lifelines` was
NOT added because its compiled dependencies don't build on Nicholas's
Windows ARM laptop, and the same is true of PyYAML), with `analysis.yml`
regenerating `docs/results.md` after every scan, and `docs/paper/draft.md`.
The analysis found and fixed an **immortal time bias** in its first version:
weeks before the first scan were being counted as observed. First results
(rules v2, source paths, upper bounds): 1.2% of observed repos carry a
leak; 479 leaks, 5 fixed in five weeks; KM 98.9% unfixed at 28 days. The
12-29 scan re-scans all ~16,300 live repos once (v3 plus contact v1). 141
tests. Still Nicholas's: re-run the registry snapshot (the 12-21 gap stays
open until one succeeds); secrets `REPOJACK_KEY`, `HEALTHCHECK_URL_REPOJACK`
and, if missing, `HEALTHCHECK_URL_SCAN`.
