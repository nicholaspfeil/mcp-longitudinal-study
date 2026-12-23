"""Tests for the registry walk's safety rails (scan/fetch_registry.py).

    python -m unittest discover tests

fetch_page is replaced by a fake, so nothing touches the network.
"""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from scan import fetch_registry as fr


def fake_registry(pages: int):
    """A fake fetch_page serving `pages` pages of one entry each."""
    def fetch_page(cursor=None, updated_since=None):
        n = 0 if cursor is None else int(cursor)
        meta = {"nextCursor": str(n + 1)} if n + 1 < pages else {}
        return {"servers": [{"server": {"name": f"s{n}"}}], "metadata": meta}
    return fetch_page


class Walk(unittest.TestCase):
    def walk(self, pages, **limits):
        with mock.patch.object(fr, "fetch_page", fake_registry(pages)), \
             mock.patch.object(fr, "SLEEP_BETWEEN_PAGES", 0), \
             mock.patch.multiple(fr, **limits), \
             redirect_stdout(io.StringIO()) as out:
            servers = fr.fetch_all_servers()
        return servers, out.getvalue()

    def test_the_rail_is_far_above_todays_registry(self):
        """The 12-21 failure: ~1,000 real pages hit a 1,000-page rail."""
        self.assertGreaterEqual(fr.MAX_PAGES, 10 * 1_000)
        self.assertLess(fr.WARN_PAGES, fr.MAX_PAGES)

    def test_a_walk_under_the_rail_gets_everything(self):
        servers, _ = self.walk(30, MAX_PAGES=50, WARN_PAGES=40)
        self.assertEqual(len(servers), 30)

    def test_a_walk_over_the_rail_fails_loudly_not_short(self):
        with self.assertRaises(RuntimeError):
            self.walk(30, MAX_PAGES=10, WARN_PAGES=5)

    def test_warning_is_printed_before_the_rail(self):
        _, out = self.walk(30, MAX_PAGES=50, WARN_PAGES=20)
        self.assertEqual(out.count("::warning::"), 1)

    def test_no_warning_on_a_normal_walk(self):
        _, out = self.walk(30, MAX_PAGES=50, WARN_PAGES=40)
        self.assertNotIn("::warning::", out)


if __name__ == "__main__":
    unittest.main()
