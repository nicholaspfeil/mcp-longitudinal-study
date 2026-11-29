"""Tests for the session-17 safety changes to scan/run_scan.py.

    python -m unittest discover tests

None of these touch the network or clone anything.
"""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scan import run_scan


class LeftoverSweep(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_removes_leftovers_including_read_only_git_files(self):
        clone = self.root / f"{run_scan.TEMP_PREFIX}abc" / "repo" / ".git" / "objects"
        clone.mkdir(parents=True)
        obj = clone / "pack.idx"
        obj.write_text("x")
        os.chmod(obj, stat.S_IREAD)          # how git leaves its object files
        self.assertEqual(run_scan.sweep_leftovers(self.root), 0)
        self.assertFalse((self.root / f"{run_scan.TEMP_PREFIX}abc").exists())

    def test_leaves_other_folders_alone(self):
        (self.root / "someone-elses-folder").mkdir()
        run_scan.sweep_leftovers(self.root)
        self.assertTrue((self.root / "someone-elses-folder").exists())

    def test_reports_what_it_could_not_delete(self):
        (self.root / f"{run_scan.TEMP_PREFIX}stuck").mkdir()
        with mock.patch.object(run_scan.shutil, "rmtree", side_effect=PermissionError):
            self.assertEqual(run_scan.sweep_leftovers(self.root), 1)


class WhereItRuns(unittest.TestCase):
    def test_full_scan_refuses_to_run_off_actions(self):
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch("sys.argv", ["run_scan"]), \
             mock.patch.object(run_scan, "select_repos") as select:
            with self.assertRaises(SystemExit):
                run_scan.main()
            select.assert_not_called()       # refused before reading the work list

    def test_safe_list_parses(self):
        urls = run_scan.read_repos_file(Path("tests/safe_repos.txt"))
        self.assertTrue(urls)
        self.assertTrue(all(u.startswith("https://github.com/") for u in urls))


class PublishedFindings(unittest.TestCase):
    """Session 21: public findings carry no file path and no line number."""

    def test_no_file_or_line(self):
        row = run_scan.published_finding("u", "t", {
            "file": "config/prod.env", "line": 12, "rule": "aws_access_key_id",
            "match_sha256": "ab" * 32, "path_class": "source"})
        self.assertEqual(set(row), {"repository_url", "observed_at", "rule",
                                    "match_sha256", "path_class"})
        self.assertNotIn("config/prod.env", repr(row))


class MeasurementAWiring(unittest.TestCase):
    """scan_one with git mocked out: no network, no clone."""

    def run_scan_one(self, contact_result):
        ok = mock.Mock(returncode=0, stdout="abc123\n", stderr="")
        with mock.patch.object(run_scan.subprocess, "run", return_value=ok), \
             mock.patch.object(run_scan, "scan_repo", return_value=[]), \
             mock.patch.object(run_scan, "find_security_contact", **contact_result):
            line, _ = run_scan.scan_one("https://example.invalid/r")
        return line

    def test_fields_land_on_the_scan_line(self):
        fields = {"security_policy_path": "SECURITY.md", "security_policy_template": False,
                  "security_policy_channel": True, "readme_security_contact": False}
        line = self.run_scan_one({"return_value": fields})
        self.assertEqual(line["status"], "scanned")
        self.assertEqual(line["contact_version"], run_scan.CONTACT_VERSION)
        self.assertEqual({k: line[k] for k in fields}, fields)

    def test_a_contact_bug_never_costs_the_credential_line(self):
        line = self.run_scan_one({"side_effect": ValueError("boom")})
        self.assertEqual(line["status"], "scanned")
        self.assertEqual(line["n_findings"], 0)
        self.assertIsNone(line["contact_version"])
        self.assertTrue(all(line[k] is None for k in run_scan.CONTACT_FIELDS))


if __name__ == "__main__":
    unittest.main()
