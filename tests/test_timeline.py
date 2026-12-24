"""The death rule and the fix rule (analysis/timeline.py), on made-up weeks."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from analysis.timeline import ScanIndex, Week, death_time, repo_timelines

T0 = datetime(2026, 11, 16, tzinfo=timezone.utc)
URL = "https://github.com/acme/server"
KEY = ("aws_access_key_id", "f" * 64)


def weeks_from(states: list) -> tuple[list[Week], ScanIndex]:
    """states: per week, one of
         "nf"          not found
         "err"         some other error (unobserved)
         ("A", True)   live on commit A, and commit A contains KEY
         ("A", False)  live on commit A, KEY absent
         ("A", None)   live on commit A, which was never scanned
    """
    weeks, leaks = [], {}
    for i, st in enumerate(states):
        w = Week(T0 + timedelta(weeks=i))
        if st == "nf":
            w.not_found.add(URL)
        elif isinstance(st, tuple):
            sha, has = st
            w.live[URL] = sha
            if has is not None:
                leaks[(URL, sha)] = {KEY: "source"} if has else {}
        weeks.append(w)
    return weeks, ScanIndex(3, leaks, {})


def one(states):
    weeks, index = weeks_from(states)
    out = repo_timelines(URL, weeks, index)
    return out[0] if out else None


class Death(unittest.TestCase):
    def test_three_not_founds_in_a_row(self):
        weeks, _ = weeks_from([("A", True), "nf", "nf", "nf"])
        self.assertEqual(death_time(URL, weeks), T0 + timedelta(weeks=1))

    def test_two_are_not_enough(self):
        weeks, _ = weeks_from([("A", True), "nf", "nf", ("A", True), "nf"])
        self.assertIsNone(death_time(URL, weeks))

    def test_other_errors_neither_count_nor_reset(self):
        weeks, _ = weeks_from(["nf", "err", "nf", "err", "nf"])
        self.assertEqual(death_time(URL, weeks), T0)


class Fixed(unittest.TestCase):
    def test_gone_two_weeks_in_a_row_is_fixed_at_the_first(self):
        t = one([("A", True), ("A", True), ("B", False), ("B", False)])
        self.assertTrue(t.fixed)
        self.assertEqual(t.end_reason, "fixed")
        self.assertEqual(t.days, 14)

    def test_gone_one_week_then_back_is_not_fixed(self):
        t = one([("A", True), ("B", False), ("C", True), ("C", True)])
        self.assertFalse(t.fixed)
        self.assertEqual(t.end_reason, "end_of_data")
        self.assertEqual(t.days, 21)

    def test_gone_only_in_the_last_week_is_censored(self):
        t = one([("A", True), ("A", True), ("B", False)])
        self.assertFalse(t.fixed)
        self.assertEqual(t.end_reason, "end_of_data")

    def test_unobserved_weeks_are_skipped_not_counted_as_absent(self):
        t = one([("A", True), ("B", None), "err", ("C", False), ("C", False)])
        self.assertTrue(t.fixed)
        self.assertEqual(t.days, 21)      # first ABSENT observed week, not the unscanned one

    def test_repo_death_censors(self):
        t = one([("A", True), ("A", True), "nf", "nf", "nf"])
        self.assertFalse(t.fixed)
        self.assertEqual(t.end_reason, "repo_dead")
        self.assertEqual(t.days, 14)

    def test_prevalent_vs_new(self):
        self.assertTrue(one([("A", True), ("A", True)]).prevalent)
        self.assertFalse(one([("A", False), ("B", True), ("B", True)]).prevalent)

    def test_weeks_before_scanning_began_are_not_observed(self):
        """Immortal time: the same commit seen before scans started doesn't count."""
        weeks, index = weeks_from([("A", True), ("A", True), ("A", True), ("B", False), ("B", False)])
        index.starts_at = T0 + timedelta(weeks=2)
        t = repo_timelines(URL, weeks, index)[0]
        self.assertEqual(t.first_seen, T0 + timedelta(weeks=2))
        self.assertEqual(t.days, 7)

    def test_clean_repo_has_no_timelines(self):
        self.assertIsNone(one([("A", False), ("A", False)]))


if __name__ == "__main__":
    unittest.main()
