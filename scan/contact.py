"""Measurement A: does a repository say how to report a vulnerability?

Feeds RQ2 (disclosure). Session 19. Output fields: docs/scan-schema.md.

What it measures, exactly: "at this commit, does the repository ITSELF hold a
vulnerability-reporting policy, and does that policy give a way to reach
someone?" It reads only files in the checkout that run_scan already made, so
the answer is a pure function of the commit -- same commit, same answer,
forever, like the credential detector.

What it deliberately does NOT see (so it can only UNDER-count):
  - org-level defaults: GitHub shows a SECURITY.md from the owner's special
    `.github` repository on every repo that lacks its own. That file is not in
    the clone, and it can change without this repo's commit changing.
  - GitHub private vulnerability reporting: a settings toggle, not a file.
Both are possible later measurements, kept as SEPARATE fields.

Versioning: CONTACT_VERSION is this detector's own counter. It never touches
detect.RULES_VERSION. Bump it on any change to the logic or constants below;
scan.worklist then re-scans every repo once so the series stays comparable.
"""

from __future__ import annotations

import re
from pathlib import Path

#   1  2026-11-29  first version (session 19)
CONTACT_VERSION = 1

# GitHub's documented precedence for community health files: .github/, then
# the root, then docs/. First directory with a match wins.
POLICY_DIRS = (".github", "", "docs")

# GitHub's docs only ever show `SECURITY.md` and don't say whether case or
# extension matter. We accept these (case-insensitive) and RECORD the exact
# path found, so analysis can apply a stricter definition later; a looser
# detector plus an exact record keeps both choices open.
POLICY_STEM = "security"
POLICY_SUFFIXES = ("", ".md", ".markdown", ".txt", ".rst", ".adoc")

# A stable sentence from the template GitHub pre-fills when you click "Create a
# security policy". A policy still containing it was never actually written.
# NOTE: not confirmed from GitHub's docs (they don't show the template); to be
# checked against real repos in the first audit.
TEMPLATE_MARKER = "Use this section to tell people how to report a vulnerability"

# What counts as "a way to reach someone".
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL = re.compile(r"https?://[^\s)>\]]+")

# README files looked at, at the repository root only, case-insensitive.
README_NAMES = ("readme.md", "readme.markdown", "readme.rst", "readme.txt", "readme")

# A sentence about reporting vulnerabilities (README rule, see below).
REPORT_PHRASE = re.compile(
    r"report(ing)?\s+(a\s+|any\s+)?(security\s+)?(vulnerabilit|security\s+(issue|bug|problem))",
    re.I)

# Files bigger than this are not hand-written policies; read only the start.
MAX_READ_BYTES = 200_000


def find_security_contact(root: Path) -> dict:
    """Return the four Measurement A fields for one checked-out repository.

    Written by Claude in session 21 (Nicholas chose to delegate it).
    The tests in tests/test_contact.py are the specification: run
        python -m unittest tests.test_contact -v
    and you're done when they all pass. Expect roughly 35-50 lines; small
    helper functions are welcome.

    Input:
      root   Path to the checkout's top folder. Read files only under it.

    Output: a dict with EXACTLY these keys --

      "security_policy_path"      str | None
          Path of the policy file relative to root, with forward slashes and
          the file's real capitalisation (e.g. ".github/SECURITY.md",
          "security.txt"). None if there isn't one.

      "security_policy_template"  bool | None
          True if the policy contains TEMPLATE_MARKER. None when no policy.

      "security_policy_channel"   bool | None
          True if the policy contains an EMAIL or a URL. None when no policy.
          (A GitHub ".../security/advisories/new" link is a URL, so it counts.)

      "readme_security_contact"   bool
          Always True or False, never None. True if a root README has EITHER
            (a) a Markdown heading containing "security" (any case) whose
                section -- up to the next heading line -- has an EMAIL or URL,
            OR
            (b) a paragraph (text between blank lines) matching REPORT_PHRASE
                that also has an EMAIL or URL.
          "This server is secure." alone is not a contact.

    Finding the policy:
      - Look in POLICY_DIRS in that order; the first directory holding a match
        wins. Within one directory, if several names match (SECURITY.md AND
        SECURITY.txt), pick the alphabetically first so the answer never
        depends on the order the filesystem lists files.
      - A match is a FILE (not a folder) whose name, lowercased, is
        POLICY_STEM + one of POLICY_SUFFIXES.
      - Only those three directories. Not src/, not packages/*/ -- GitHub
        doesn't look there either.

    Edge cases the tests check:
      - no policy, no README                 -> path None, readme False
      - an EMPTY policy file                 -> found; channel False
      - a folder called SECURITY.md          -> not a policy
      - security.py, CONTRIBUTING.md         -> not a policy
      - a symlink arrives (core.symlinks=false) as a tiny text file holding a
        path like "../docs/SECURITY.md"      -> found; channel False
      - unreadable bytes                     -> decode with errors="replace";
        never raise. One odd repo must not cost the credential scan line.
    """
    # Written by Claude (session 21) at Nicholas's direction ("Claude writes
    # it all"), replacing the stub he was going to fill in.
    root = Path(root)
    result = dict.fromkeys(CONTACT_FIELDS)
    policy = _find_policy(root)
    if policy is not None:
        text = _read(policy)
        result["security_policy_path"] = policy.relative_to(root).as_posix()
        result["security_policy_template"] = TEMPLATE_MARKER in text
        result["security_policy_channel"] = _has_channel(text)
    result["readme_security_contact"] = _readme_has_contact(root)
    return result


def _read(path: Path) -> str:
    """Start of a file as text. Never raises on odd bytes."""
    try:
        with path.open("rb") as f:
            return f.read(MAX_READ_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _has_channel(text: str) -> bool:
    return bool(EMAIL.search(text) or URL.search(text))


def _find_policy(root: Path) -> Path | None:
    """First policy file in GitHub's precedence order, or None."""
    names = {POLICY_STEM + suffix for suffix in POLICY_SUFFIXES}
    for folder_name in POLICY_DIRS:
        folder = root / folder_name if folder_name else root
        if not folder.is_dir():
            continue
        # sorted(): the answer must not depend on filesystem listing order.
        hits = sorted(p for p in folder.iterdir()
                      if p.is_file() and p.name.lower() in names)
        if hits:
            return hits[0]
    return None


def _readme_has_contact(root: Path) -> bool:
    """README rule (a) security heading + channel, or (b) phrase + channel."""
    for readme in sorted(p for p in root.iterdir()
                         if p.is_file() and p.name.lower() in README_NAMES):
        text = _read(readme)
        # (a) Walk Markdown sections. A sentinel heading closes the last one.
        in_security, section = False, []
        for line in text.splitlines() + ["# end"]:
            if line.lstrip().startswith("#"):
                if in_security and _has_channel("\n".join(section)):
                    return True
                in_security, section = "security" in line.lower(), []
            elif in_security:
                section.append(line)
        # (b) Paragraphs are separated by blank lines.
        for paragraph in re.split(r"\n\s*\n", text):
            if REPORT_PHRASE.search(paragraph) and _has_channel(paragraph):
                return True
    return False


CONTACT_FIELDS = (
    "security_policy_path",
    "security_policy_template",
    "security_policy_channel",
    "readme_security_contact",
)
