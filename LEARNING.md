# LEARNING.md

Concepts that came up while building this project, logged as we hit them, for
independent study. Not homework — a map of what's around you. Cross off what
you've actually read about.

Format: **concept** — why it matters here — where to start.

---

## Session 1 — 2026-09-05 (domain scoping)

### Statistics / methods

- [ ] **Survival analysis (time-to-event analysis)** — the entire analysis
  layer of this project. Instead of "what fraction are vulnerable," it asks
  "how long until the event happens," and it handles subjects you stop
  observing before the event. Start: the Kaplan–Meier estimator, then the
  Cox proportional hazards model. `lifelines` is the friendly Python library.

- [ ] **Right-censoring** — a server that vanishes, or is still broken when
  the study ends, has a *lower bound* on its fix time, not a missing value.
  Throwing those rows away is the classic beginner error and it biases every
  number toward "fixes are fast." Understand why before you write any
  analysis code.

- [ ] **Competing risks** — "gets fixed," "gets deleted," and "gets abandoned"
  are three different exits from the study, and treating deletion as just
  censoring is a modelling choice with consequences. Read this after
  Kaplan–Meier makes sense.

- [ ] **Precision and recall, and why they trade off** — MCPZoo (arXiv
  2607.11086) found published MCP scanners average ~46% precision and ~24%
  recall, and agree with each other only ~16% of the time. Our detector's
  error rate directly becomes noise in our fix-time estimates. Understand the
  two numbers before choosing detectors.

- [ ] **Left truncation** — servers that were already broken and fixed before
  we started observing are invisible to us. Know the name of this bias even
  if we don't correct for it.

### Data / engineering

- [ ] **Cursor pagination vs. offset pagination** — the MCP registry API hands
  back a `nextCursor`. Why do APIs do this instead of `?page=2`? (Hint: what
  happens to page 2 when someone inserts a row into page 1?)

- [ ] **Idempotency** — if a scheduled run fires twice, or you re-run it after
  a crash, the database must not end up with double rows. This is a design
  property you build in, not a bug you fix later.

- [ ] **Content hashing for change detection** — how you know a tool
  description changed without storing every version forever. Look at SHA-256
  and the idea of a "fingerprint."

- [ ] **Append-only / immutable data** — why measurement studies never
  `UPDATE`. Related: event sourcing.

- [ ] **SQL basics, then joins** — unavoidable from here on. Start with
  `SELECT / WHERE / GROUP BY`, then `JOIN`, then indexes. SQLite is a
  zero-setup place to practice.

- [ ] **cron syntax** — the five-field schedule string. You'll write one in
  session 2 or 3. crontab.guru is the standard playground.

- [ ] **GitHub Actions** — what a "runner" is, what a workflow file is, and
  what "free for public repos" actually means. Also: why scheduled workflows
  are best-effort and can fire late or be skipped under load.

### Domain

- [ ] **Model Context Protocol** — read the spec's tools and transports
  sections, not a blog summary. You need to know what a tool description
  *is* structurally before you can detect a bad one.

- [ ] **Prompt injection, and why it isn't a bug you can patch** — the
  security substrate under most MCP-specific issues.

- [ ] **Tool poisoning and "rug pulls"** — malicious instructions hidden in
  tool descriptions; a server that behaves until it's been approved, then
  changes its description. Note that a rug pull is *only* detectable with a
  time series. That's your project.

- [ ] **Responsible disclosure norms** — coordinated disclosure, embargo
  periods, CVE assignment. Read this before you contact any maintainer,
  because RQ2 depends on it.

- [ ] **Research ethics for measurement studies** — the Menlo Report is the
  standard reference for network measurement research. Relevant the moment
  we consider touching a live endpoint.

---

## Session 5 — 2026-09-08 (environment, storage format)

### Data / engineering

- [ ] **How git actually stores things — delta compression** — git does not
  store files, it stores compressed objects, and it finds *similar* objects and
  stores one as a diff against another. This is why 29 MB of JSONL only grew
  `.git` by 4.3 MB, and why gzipping the snapshots first made the repository
  grow twenty times faster per run. General lesson worth internalising:
  compressing data before handing it to a system that already compresses can
  make things worse, because you have destroyed the redundancy it was relying
  on. Start: "git internals — packfiles" in the Pro Git book.

- [ ] **Wheels, source distributions, and platform tags** — a wheel is a
  prebuilt package compiled for one specific OS + CPU + Python version, named
  like `charset_normalizer-3.5.1-cp312-cp312-win_arm64.whl`. When no wheel
  matches your platform, pip silently falls back to compiling from source and
  you need a C compiler. This is the cause of most "why won't this install"
  pain on Windows, and it is why `pandas==2.2.3` cannot install on this laptop.
  Learn to read a wheel filename; it tells you exactly what it will and will
  not run on.

- [ ] **Verifying a lossless transformation** — before deleting an original,
  prove the copy is good: same byte count, same line count, same SHA-256 of the
  decompressed content. Related: why `gzip` needs its stream *closed* before
  the file is valid (the CRC trailer is written on close), and why relying on
  garbage collection to flush a file is a bug that fails intermittently rather
  than never.

- [ ] **Content-addressed storage and hashing** — SHA-256 as an identity check
  for data. Already listed under session 1 as "content hashing for change
  detection"; this session was the first time we actually used it for
  something. Same idea, different application.

- [ ] **Test doubles / mocking** — you cannot ask the registry to break on
  demand, so you replace it. `fetch_page` is a module-level name; reassigning
  `fetch_registry.fetch_page` to a function you control makes the loop call
  yours instead, letting you exercise a failure path reality will not hand you.
  This is how the cursor guard was verified. Start: `unittest.mock`, then
  `pytest` fixtures — and the distinction between a *stub* (returns canned
  data) and a *mock* (also asserts how it was called).

- [ ] **Loop invariants and progress arguments** — the cursor guard is really a
  claim that every iteration must make progress, plus a check that the claim
  holds. Any `while True` deserves the question "what guarantees this
  terminates, and what happens if that guarantee is violated?" Most infinite
  loops in production are a progress assumption nobody wrote down.

---

## Session 10 - 2026-09-10 (first diffs)

### Statistics / methods

- [ ] **Interval censoring** - distinct from the right-censoring already on
  this list. Servers vanish with no timestamp, so all that is known is that
  death happened *between two observations*. The interval width is the polling
  gap. Read this alongside right-censoring; both appear in the same analysis.

- [ ] **Recurrent events and reversible states** - a server observed going
  `deprecated -> active` breaks the assumption that states are absorbing. The
  same subject can produce several events. Look up multi-state survival
  models, and the Andersen-Gill and Prentice-Williams-Peterson extensions to
  Cox regression. Only after Kaplan-Meier makes sense.

- [ ] **Sampling frame vs population, and cluster effects** - one publisher
  produced 83% of a window's new entries. Servers are not independent
  observations; they cluster by publisher, and a bulk publisher can dominate
  any aggregate. Look up clustered/correlated data, the design effect, and why
  a naive standard error is too small when observations cluster.

### Data / engineering

- [ ] **Set operations** - `-` for difference, `&` for intersection, `|` for
  union. The whole diff is three of these plus a loop. Worth knowing they are
  near-instant on large sets because sets are hash tables, which is why
  comparing 30,000 names takes no measurable time.

---

## Session 15 - 2026-10-06 (scan pipeline design)

### Statistics / methods

- [ ] **Missing data vs a negative result** - "we looked and found nothing" and
  "we didn't look" are different observations, and a dataset that stores only
  positives can't tell them apart. Look up *missing completely at random /
  missing at random / missing not at random*. Then ask which one a failed clone
  is: big repos time out more often, so failures aren't random.

- [ ] **Construct validity** - does the measurement measure the thing you claim?
  "Key removed from HEAD" vs "key revoked" is a textbook case. Read how security
  measurement papers define *remediation*.

### Data / engineering

- [ ] **Shallow and partial clones** - `--depth 1` (history cut) vs
  `--filter=blob:limit=...` (big files skipped). Why git can do this at all:
  read how commits, trees and blobs relate in git's object model.

- [ ] **Embarrassingly parallel work and sharding** - work that splits into
  independent pieces with no shared state. Look up GitHub Actions
  `strategy.matrix`, and hash-based partitioning: why `hash(key) % N` gives
  every worker a stable, roughly equal share.

- [ ] **Normalization (one-to-many relationships)** - one scan has zero or more
  findings, so they live in two tables linked by a shared key, not one table
  with a list column. This is the core idea behind relational databases and
  SQL joins, and Nicholas arrived at it himself while designing the scan
  output. Start with "first normal form" and "one-to-many".

- [ ] **Hash randomization** - Python's built-in `hash()` of a string changes
  every time Python starts (look up `PYTHONHASHSEED` and "hash flooding" to see
  why that was a deliberate security fix). Anything that must agree across
  machines or runs, like shard assignment, needs a fixed hash such as SHA-256.

- [ ] **Fan-out / fan-in in CI** - a matrix job fans out, and an artifact
  upload/download fans back in to one job. Read GitHub's docs on
  `needs`, `if: always()`, and job outputs. Same shape as MapReduce.

---

## Session 16 - 2026-11-10 (finishing the scanner)

- [ ] **Regex flags and back-references** - `re.DOTALL` lets `.` match line
  breaks. `\1` means "the same text group 1 matched", which is how a key's END
  line is forced to name the same type as its BEGIN line. Also look up *lazy*
  quantifiers (`.*?`) vs greedy (`.*`), and why the difference decides whether
  two keys in one file are found as two matches or as one giant one.

- [ ] **Regression tests** - a test that pins down behaviour you already
  verified, so a later change can't quietly break it. Run `python -m unittest
  discover tests -v` and read `tests/test_detect.py`: each test is a claim
  about the detector in plain Python. Then learn `pytest`, which most projects
  use instead. A test only proves something if it can fail. That's why these
  were also run against the old buggy detector, to watch them fail.

- [ ] **Canonicalization before hashing** - two byte strings can be "the same
  thing" (one key, different line endings). Hashing compares bytes, so you have
  to decide what "same" means *before* you hash. Look up canonical forms; JSON
  canonicalization (RFC 8785) is a good example.

---

## Session 17 - 2026-11-17 (Defender quarantines and temp-folder cleanup)

- [ ] **try/finally** - code in `finally:` runs whether the `try:` block
  returns, raises or finishes normally. It is how you promise cleanup. Two
  gaps to know: if code *inside* `finally` raises, that new error replaces
  whatever was happening before it, even a `return`. And if the process itself
  is killed (Task Manager, a session closing, a power cut), `finally` never
  runs at all. Python can't clean up after a process that no longer exists.

- [ ] **tempfile.TemporaryDirectory** - a context manager (`with ... as d:`)
  that creates a temp folder and deletes it when the block exits. Underneath
  it's the same try/finally. Read the docs for `ignore_cleanup_errors=True`
  (Python 3.10+) and look up *context managers* and `__exit__`. Then see why
  `shutil.rmtree` fails on Windows when a file is read-only (git's object
  files are) or another program has it open (an antivirus scanning it).

- [ ] **Sparse checkout and partial clone** - `git sparse-checkout` writes only
  some folders to disk, and `--filter=blob:none` downloads file contents only
  when they're needed. Learn both, then ask the research question first:
  *which files does skipping make invisible?* A leak in `tests/` is still a
  leak. Measurement shortcuts change what you measure.

- [ ] **Antivirus and security-research data** - a study that downloads other
  people's code will download attack examples too (prompt-injection corpora,
  exploit test cases). Antivirus is right to flag them. The fix is *where* you
  run the work (a throwaway CI machine), not turning protection off.

---

## Session 18 - 2026-11-28 (rules v3)

- [ ] **Precision, recall and base rates** - precision = of the things you
  flagged, how many were real; recall = of the real things, how many you
  flagged. Our v2 detector flagged 4,219 matches and roughly 92% were fakes.
  Look up the *base rate fallacy*: when real leaks are rare and fake keys are
  everywhere (every secret-redaction tool ships test fixtures), even a
  pattern that is "usually right" floods you with false alarms. Read
  `docs/audits/precision-20261128T225718Z.md` and work out precision yourself.

- [ ] **Label, don't filter** - v3 drops fake *values* (it is confident they
  are not credentials) but only *labels* suspicious *places* (`path_class`).
  Dropping a finding is a decision you can't take back once a year of data is
  collected; a label lets every later analysis choose. Look up "measurement
  vs. analysis decisions" and *sensitivity analysis*: running the same study
  with and without test files and showing the answer doesn't depend on it.

---

## Session 19 - 2026-11-29 (Measurement A: security contact)

- [ ] **Coordinated disclosure** - when someone finds a vulnerability, they
  tell the maintainer privately first and give them time to fix it before
  going public. A `SECURITY.md` file says *how* to do that. Read the CERT
  Guide to Coordinated Vulnerability Disclosure (free online), and look up
  why "full disclosure" (publish immediately) exists as the alternative. RQ2
  depends on this distinction.

- [ ] **Community health files and the default `.github` repository** - GitHub
  looks for `SECURITY.md` in `.github/`, the root, then `docs/`, and if a
  repo has none it shows the owner's default from a repo literally named
  `.github`. Our clone can't see that default, so Measurement A can only
  *under-count*. Knowing which way a measurement is biased is almost as good
  as having no bias. Look up *measurement bias* and *lower bounds*.

- [ ] **Tests as a specification** - `tests/test_contact.py` was written
  *before* the function it tests. The tests are the definition of "correct",
  and you're done when they pass. Look up *test-driven development (TDD)* and
  the "red, green, refactor" loop. Run `python -m unittest tests.test_contact -v`
  now: every test is red, which is the point.

- [ ] **Mocking** - `tests/test_run_scan.py` replaces `subprocess.run` with a
  fake (`unittest.mock.patch`) so it can test `scan_one` without cloning
  anything. Read the `unittest.mock` docs, especially `patch.object`,
  `return_value` and `side_effect` (make the fake raise an error, to prove
  the real code survives it).

---

## Session 20 - 2026-12-01 (Measurement C: repo-jacking)

- [ ] **Repo-jacking and dangling references** - the general pattern is "a
  name that something still points at becomes available to a stranger". It
  also happens with expired domains, deleted S3 buckets and abandoned npm
  package names. Search *repojacking*, *dependency confusion* and *subdomain
  takeover*; notice that all three are the same idea.

- [ ] **GraphQL vs REST** - REST is one URL per thing (`/users/acme`); GraphQL
  is one request that says which fields of which things you want. Read the
  first page of GitHub's "Forming calls with GraphQL" docs, and look at the
  query `lookup_owners` builds. Why do the names travel as *variables* and
  never pasted into the query text? (Hint: SQL injection, which you'll meet
  with databases.)

- [ ] **Rate limits and batching** - the Actions token gets 1,000 requests an
  hour. 2,400 one-at-a-time calls = ~2.5 hours; batched 50 per query = ~50
  queries. Batching is the standard fix whenever per-request cost dominates.

- [ ] **Upper vs lower bounds** - Measurement A can only under-count;
  `owner_missing` can only over-count. Reporting which direction your error
  goes is often more honest than pretending there is none. Look up
  *bounding* in measurement and *sensitivity analysis*.

- [ ] **Symmetric encryption** - one secret key both locks and unlocks
  (`openssl enc -aes-256-cbc`). Look up AES, and what `-pbkdf2` adds: turning
  a password into a key slowly, so guessing passwords is expensive.

- [ ] **Confidence intervals for a proportion** - the smoke sample found 2 of
  30 owners missing. That is "about 7%", but with 30 the honest range is
  roughly 1-22%. Look up the *Wilson interval*; compute it for 2/30.

---

## Session 21 - 2026-12-23 (a safety limit that went stale)

- [ ] **Limits that are right today and wrong next month** - `MAX_PAGES = 1000`
  was a sensible guard in September (300 pages). The data grew 7% a week and
  passed it in December. Any hard-coded number about *size* (page limits,
  timeouts, file-size caps, the 100 MB push limit from session 16) needs
  either a lot of headroom or a warning before it's reached. Look up
  *capacity planning* and *growth rates*: at +70 pages/week, how many weeks
  until the 120-minute job timeout? Work it out from the comment in
  `scan/fetch_registry.py`.

---

## Session 21 - 2026-12-23 (the analysis)

- [ ] **Immortal time bias** - the first version of `analysis/timeline.py`
  counted September weeks as "observed" for any repo whose November commit
  already existed in September. Only repos that changed nothing could be
  seen that way, so every early leak looked unfixed. Look up "immortal time
  bias" (a famous example is studies of Oscar winners' lifespans), and
  explain to yourself why starting the clock at the first scan fixes it.

- [ ] **Validating statistics code against a known answer** -
  `tests/test_survival.py` checks our Kaplan-Meier and log-rank code
  against the Freireich (1963) leukaemia data, whose answers are printed in
  textbooks. Whenever you write a statistical method yourself, find a
  published example and reproduce it first. Work the 6-MP curve by hand:
  S(6) = 1 - 3/21 = 0.857, S(7) = 0.857 x (1 - 1/17) ...

- [ ] **Observational vs interventional studies, and IRBs** - watching
  public repositories is observational. Emailing maintainers about their
  leaked keys and measuring how fast they react would be an *intervention*
  on people, which universities require an Institutional Review Board to
  approve first. Look up your university's IRB and what "human subjects
  research" means; RQ2's design depends on it.

- [ ] **Compiled dependencies** - `lifelines` (via scipy) and PyYAML failed
  to install on a Windows ARM laptop because no pre-built "wheel" exists
  for that platform, so pip tries to compile C code. Look up Python wheels,
  `manylinux`, and why a pure-Python implementation is sometimes the more
  durable choice for a 12-month project.
