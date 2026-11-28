"""Tests for scan/precision_audit.py. No network, no clones, no real keys.

    python -m unittest discover tests
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

from scan import precision_audit as pa

FAKE = "AKIA" + "QWERTYUIOPASDFGH"   # shape of an AWS key, not a key


class Flags(unittest.TestCase):
    def test_test_path_is_flagged(self):
        r = pa.flags_for("aws_access_key_id", "src/__tests__/redact.test.ts", FAKE, FAKE[4:])
        self.assertTrue(r["test"])

    def test_ordinary_path_is_not(self):
        r = pa.flags_for("aws_access_key_id", "src/config.py", FAKE, FAKE[4:])
        self.assertFalse(r["test"] or r["example"] or r["eval"])

    def test_placeholder_bodies(self):
        self.assertTrue(pa.low_diversity("XXXXXXXXXXXXXXXX"))
        self.assertTrue(pa.sequential("ab123456cd"))
        self.assertTrue(pa.periodic_shape("Aa9Bb8Cc7Dd6Ee5"))
        self.assertFalse(pa.periodic_shape("Q7vLm2Xp9TzR4kW"))

    def test_slack_strictness(self):
        loose = "xoxb-" + "your-bot-token"
        real_shape = "xoxb-" + "1" * 11 + "-" + "2" * 12 + "-" + "A" * 24
        self.assertFalse(pa.flags_for("slack_token", "a", loose, loose)["slack_strict"])
        self.assertTrue(pa.flags_for("slack_token", "a", real_shape, real_shape)["slack_strict"])

    def test_matched_string_is_never_kept(self):
        r = pa.flags_for("aws_access_key_id", "a.py", FAKE, FAKE[4:])
        self.assertNotIn(FAKE, repr(r))
        self.assertNotIn(FAKE[4:], repr(r))


class Report(unittest.TestCase):
    def test_report_names_no_repo_or_file(self):
        row = pa.flags_for("aws_access_key_id", "secret/place.py", FAKE, FAKE[4:])
        report = pa.build_report({"https://github.com/someone/somerepo": [row]}, "t")
        self.assertNotIn("someone", report)
        self.assertNotIn("place.py", report)
        self.assertNotIn(FAKE, report)


class WhereItRuns(unittest.TestCase):
    def test_refuses_off_actions(self):
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch("sys.argv", ["precision_audit"]), \
             mock.patch.object(pa, "audit_one") as audit:
            with self.assertRaises(SystemExit):
                pa.main()
            audit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
