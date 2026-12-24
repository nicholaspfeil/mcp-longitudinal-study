# Scope and ethics

**Status: standing rule. Decided 2026-09-08. Do not quietly widen this.**

This study observes software written by real people who did not volunteer to
be studied. The scope below is deliberately narrower than what is technically
possible.

## What this project does

**Tier 1 — registry metadata.** Read public registry APIs (the official MCP
Registry, and possibly other aggregators). Names, descriptions, versions, tool
descriptions, publish timestamps, status transitions.

*Justification:* these are public REST APIs whose stated purpose is
consumption by automated aggregators. The official registry's own docs
instruct aggregators to poll on a regular basis.

**Tier 2 — published source code.** For servers that link a public source
repository, clone it and run static analysis. Reading only; no execution.

*Justification:* the code was deliberately published under an open licence.
Static analysis of public repositories is standard practice in software
engineering research and is what the existing literature does.

## What this project does NOT do

**No probing of third-party live endpoints.** We do not send requests to
anyone's deployed MCP server to observe its behavior.

Reasons, in order of weight:

1. **Consent and impact.** A hosted endpoint is someone's running
   infrastructure. Requests consume their compute, appear in their logs, and
   may trigger their alerting. Nobody opted into that.
2. **Legal exposure.** Depending on what is sent and where the server is
   hosted, automated probing can engage computer-misuse statutes. This is a
   solo undergraduate project with no institutional review behind it.
3. **Measurement quality.** A server that is temporarily down is
   indistinguishable from one that has been deleted. Live probing injects
   exactly the kind of noise that corrupts survival curves — the analysis this
   whole project exists to produce.
4. **Sustainability.** Live probing roughly doubles the operational surface
   area of an unattended 12-month robot. The single largest threat to this
   project is that it quietly dies in month five.

**No exploitation, ever.** We identify the *presence* of a weakness pattern.
We never attempt to trigger, confirm, or exercise one. We are not measuring
breaches and cannot see them; we measure whether a recognizable weakness
appears in published code and how long it remains.

**No naming and shaming.** Findings are reported in aggregate. Individual
servers are not called out by name in any public output without a specific,
separately considered reason.

## Repo-jacking measurement (Measurement C, from 2026-12-01)

**What it is.** A registry entry points at `github.com/<owner>/<repo>`. If
the owner account is deleted, anyone can register that username, recreate the
repo, and serve their own code to everyone who installs from the entry. We
measure how many entries are in that state and how it changes week to week.

**Never register, claim or create.** We never register, claim, reserve or
create any GitHub account, organization or repository name we find, for any
reason, including "to protect it" or "to confirm it is free". Doing so is the
attack itself. We only ask GitHub's public API whether a name exists.

**Responsible disclosure first.** Findings are reported privately to the MCP
Registry maintainers before anything about them is published. Until that
report is made and they have had a reasonable time to respond:
- only **totals** are committed (`data/repojack/totals-*.json`); no owner,
  repository or server name appears in this repository, in run logs or in
  any public output;
- per-entry rows exist only encrypted (run artifact, `REPOJACK_KEY` secret),
  because artifacts and logs of a public repository are readable by anyone
  signed in to GitHub;
- the code refuses to write per-entry rows under `data/`.

**Honest about limits.** `owner_missing` is an upper bound: GitHub permanently
retires some names, and we cannot test registrability without registering.
Renamed accounts whose old URLs still redirect are not seen at all (Tier 2
finds them reachable), so the classic case is under-counted.

## Possible future extension, not currently in scope

**Tier 2.5 — sandboxed dynamic analysis.** Cloning an open-source server and
running it *ourselves* in a container, then inspecting its live behavior with
our own MCP client. This touches nobody else's infrastructure and is
consistent with the licences under which these servers are published.

If this is ever added, it gets its own section here first, written before any
code.

## Operating rules

- Identify ourselves. Any HTTP client sends a descriptive `User-Agent`
  naming the project and linking the repository.
- Be gentle. Rate limit below anything that could be mistaken for abuse, even
  where no published limit exists. We are never in a hurry; the study runs
  for a year.
- Respect the exits. If a maintainer asks to be excluded, they are excluded,
  and the exclusion is recorded as a censoring event rather than silently
  deleted from the data.
- Cache aggressively. Never re-fetch what has not changed. `updated_since`
  exists; use it.

## If in doubt

The default answer is the less intrusive one. Nothing in this project is
urgent enough to justify the other choice.

## Decisions of 2026-12-23 (session 21)

- **Observational only.** The study never contacts a maintainer, the
  registry or a key's issuer about an individual finding, and never tests
  whether a key works. RQ2 compares repositories that do and don't publish
  a disclosure channel; it doesn't create disclosures. A study that notifies
  owners would be an intervention on people and would need ethics-board
  (IRB) review first.
- **Findings publish no location.** From 2026-12-23, findings lines carry
  repository, rule, fingerprint and `path_class`, but no file path or line.
  Older lines are not rewritten (append-only).
- **Reports are totals only**: `docs/results.md`, `docs/audits/` and the
  repo-jacking totals never name a repository, file or credential.
