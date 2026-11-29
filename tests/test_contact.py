"""Specification for Measurement A (scan/contact.py), session 19.

    python -m unittest tests.test_contact -v

Each test builds a tiny fake repository in a temporary folder. Nothing here
clones or contacts anything. The emails and URLs are made up.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scan.contact import CONTACT_FIELDS, TEMPLATE_MARKER, find_security_contact

GITHUB_TEMPLATE = f"""# Security Policy

## Supported Versions

Use this section to tell people about which versions of your project are
currently being supported with security updates.

## Reporting a Vulnerability

{TEMPLATE_MARKER}.
"""


class Repo(unittest.TestCase):
    """Base: self.make({"path": "content", ...}) builds a fake checkout."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, files: dict[str, str]) -> dict:
        for rel, text in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return find_security_contact(self.root)


class Shape(Repo):
    def test_exact_keys(self):
        self.assertEqual(set(self.make({})), set(CONTACT_FIELDS))

    def test_nothing_at_all(self):
        self.assertEqual(self.make({}), {
            "security_policy_path": None,
            "security_policy_template": None,
            "security_policy_channel": None,
            "readme_security_contact": False,
        })

    def test_same_repo_same_answer(self):
        files = {"SECURITY.md": "Mail security@acme.example\n", "README.md": "# x\n"}
        self.assertEqual(self.make(files), find_security_contact(self.root))


class FindingThePolicy(Repo):
    def test_root(self):
        self.assertEqual(self.make({"SECURITY.md": "x"})["security_policy_path"], "SECURITY.md")

    def test_dot_github(self):
        r = self.make({".github/SECURITY.md": "x"})
        self.assertEqual(r["security_policy_path"], ".github/SECURITY.md")

    def test_docs(self):
        self.assertEqual(self.make({"docs/SECURITY.md": "x"})["security_policy_path"],
                         "docs/SECURITY.md")

    def test_github_precedence_dot_github_then_root_then_docs(self):
        r = self.make({"docs/SECURITY.md": "x", "SECURITY.md": "x", ".github/SECURITY.md": "x"})
        self.assertEqual(r["security_policy_path"], ".github/SECURITY.md")
        self._tmp.cleanup(); self.setUp()
        r = self.make({"docs/SECURITY.md": "x", "SECURITY.md": "x"})
        self.assertEqual(r["security_policy_path"], "SECURITY.md")

    def test_case_and_extension_recorded_as_found(self):
        for name in ("security.md", "SECURITY.txt", "SECURITY.rst", "SECURITY", "Security.adoc"):
            with self.subTest(name=name):
                self._tmp.cleanup(); self.setUp()
                self.assertEqual(self.make({name: "x"})["security_policy_path"], name)

    def test_two_names_in_one_dir_pick_alphabetical_first(self):
        r = self.make({"SECURITY.txt": "x", "SECURITY.md": "x"})
        self.assertEqual(r["security_policy_path"], "SECURITY.md")


class NotAPolicy(Repo):
    def test_folder_named_like_a_policy(self):
        (self.root / "SECURITY.md").mkdir()
        self.assertIsNone(find_security_contact(self.root)["security_policy_path"])

    def test_other_files(self):
        r = self.make({"security.py": "x", "CONTRIBUTING.md": "Email security@acme.example",
                       "src/security/README.md": "x", "SECURITY.md.bak": "x"})
        self.assertIsNone(r["security_policy_path"])

    def test_only_the_three_github_locations(self):
        r = self.make({"src/SECURITY.md": "x", "packages/server/SECURITY.md": "x"})
        self.assertIsNone(r["security_policy_path"])


class PolicyContents(Repo):
    def test_email_is_a_channel(self):
        r = self.make({"SECURITY.md": "Report issues to security@acme.example.\n"})
        self.assertIs(r["security_policy_channel"], True)
        self.assertIs(r["security_policy_template"], False)

    def test_advisory_link_is_a_channel(self):
        r = self.make({"SECURITY.md":
                       "Use https://github.com/acme/server/security/advisories/new\n"})
        self.assertIs(r["security_policy_channel"], True)

    def test_empty_policy_is_found_without_a_channel(self):
        r = self.make({"SECURITY.md": ""})
        self.assertEqual(r["security_policy_path"], "SECURITY.md")
        self.assertIs(r["security_policy_channel"], False)

    def test_policy_without_contact(self):
        r = self.make({"SECURITY.md": "We do not offer security support.\n"})
        self.assertIs(r["security_policy_channel"], False)

    def test_unedited_github_template(self):
        r = self.make({"SECURITY.md": GITHUB_TEMPLATE})
        self.assertIs(r["security_policy_template"], True)
        self.assertIs(r["security_policy_channel"], False)

    def test_symlink_checked_out_as_text(self):
        r = self.make({"SECURITY.md": "../docs/SECURITY.md"})
        self.assertEqual(r["security_policy_path"], "SECURITY.md")
        self.assertIs(r["security_policy_channel"], False)

    def test_bad_bytes_never_raise(self):
        (self.root / "SECURITY.md").write_bytes(b"\xff\xfe mail sec@acme.example \x00")
        self.assertIs(find_security_contact(self.root)["security_policy_channel"], True)


class Readme(Repo):
    def test_security_heading_with_email(self):
        r = self.make({"README.md": "# Server\n\nStuff.\n\n## Security\n\n"
                                    "Please email security@acme.example.\n"})
        self.assertIs(r["readme_security_contact"], True)

    def test_security_heading_with_link(self):
        r = self.make({"README.md": "## Reporting Security Issues\nSee "
                                    "https://acme.example/security\n"})
        self.assertIs(r["readme_security_contact"], True)

    def test_report_phrase_with_email_in_same_paragraph(self):
        r = self.make({"README.md": "# Server\n\nTo report a vulnerability, write to\n"
                                    "sec@acme.example.\n"})
        self.assertIs(r["readme_security_contact"], True)

    def test_other_readme_names(self):
        r = self.make({"readme.rst": "To report a security issue email sec@acme.example\n"})
        self.assertIs(r["readme_security_contact"], True)

    # --- must NOT match ---
    def test_security_mentioned_in_passing(self):
        r = self.make({"README.md": "# Server\n\nThis server is secure and fast.\n"
                                    "Docs: https://acme.example/docs\n"})
        self.assertIs(r["readme_security_contact"], False)

    def test_security_heading_without_a_channel(self):
        r = self.make({"README.md": "## Security\n\nTokens are kept in the OS keychain.\n\n"
                                    "## Contact\n\nhello@acme.example\n"})
        self.assertIs(r["readme_security_contact"], False)

    def test_report_phrase_and_email_in_different_paragraphs(self):
        r = self.make({"README.md": "Please report a vulnerability responsibly.\n\n"
                                    "Maintainer: hello@acme.example\n"})
        self.assertIs(r["readme_security_contact"], False)

    def test_readme_outside_root_is_ignored(self):
        r = self.make({"docs/README.md": "## Security\nsecurity@acme.example\n"})
        self.assertIs(r["readme_security_contact"], False)


if __name__ == "__main__":
    unittest.main()
