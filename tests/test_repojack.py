"""Specification for Measurement C (scan/repojack.py), session 20.

    python -m unittest tests.test_repojack -v

Nothing here touches the network: HTTP is replaced with fakes
(unittest.mock.patch) and time.sleep is patched out. Every owner and
repository name below is made up.

Two groups:
  Classify*  -- the spec for classify_entry, which Nicholas writes. They are
                red until he does. Several are must-NOT-flag cases: a wrong
                "owner_missing" is the worst error this measurement can make.
  Plumbing*  -- URL parsing, selection, GraphQL batching, retries, the
                publication guard. Already green.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scan import repojack
from scan.repojack import CLASSIFICATIONS, classify_entry

FOUND_USER = {"found": True, "login": "acme-dev", "type": "User"}
FOUND_ORG = {"found": True, "login": "Acme-Labs", "type": "Organization"}
OWNER_GONE = {"found": False, "login": None, "type": None}
REPO_GONE = {"found": False, "name_with_owner": None}


def repo_at(name_with_owner: str) -> dict:
    return {"found": True, "name_with_owner": name_with_owner}


# ----------------------------------------------------------------- classifier

class ClassifyExposed(unittest.TestCase):
    """The case we are measuring."""

    def test_owner_missing(self):
        self.assertEqual(classify_entry("gone-dev", "tool-mcp", OWNER_GONE, REPO_GONE),
                         ("owner_missing", None))

    def test_owner_missing_wins_over_a_repo_redirect(self):
        # Old name free + repo moved: registering the old name would break the
        # redirect, so this is still exposed. Rule 3, and redirect_to is kept.
        self.assertEqual(
            classify_entry("gone-dev", "tool-mcp", OWNER_GONE, repo_at("new-home/tool-mcp")),
            ("owner_missing", "new-home/tool-mcp"))

    def test_owner_missing_with_repo_lookup_failed_is_still_missing(self):
        # The owner answer alone decides rule 3; an unknown repo can't undo it.
        self.assertEqual(classify_entry("gone-dev", "tool-mcp", OWNER_GONE, None),
                         ("owner_missing", None))


class ClassifyMustNotFlag(unittest.TestCase):
    """None of these may come back as owner_missing."""

    def test_owner_lookup_failed_is_error_not_missing(self):
        cls, _ = classify_entry("acme-dev", "tool-mcp", None, REPO_GONE)
        self.assertEqual(cls, "error")

    def test_owner_and_repo_lookups_failed(self):
        self.assertEqual(classify_entry("acme-dev", "tool-mcp", None, None), ("error", None))

    def test_unregistrable_name_missing(self):
        # Underscores can't be used in a new GitHub username: nobody can take it.
        self.assertEqual(classify_entry("acme_dev", "tool-mcp", OWNER_GONE, REPO_GONE),
                         ("owner_name_invalid", None))

    def test_unregistrable_name_with_failed_lookup(self):
        # Rule 1 is about a MISSING owner. A failed lookup doesn't tell us
        # the owner is missing, so rule 1 doesn't fire and rule 2 does.
        self.assertEqual(classify_entry("acme_dev", "tool-mcp", None, REPO_GONE),
                         ("error", None))

    def test_trailing_hyphen_name_missing(self):
        self.assertEqual(classify_entry("acme-", "tool-mcp", OWNER_GONE, REPO_GONE),
                         ("owner_name_invalid", None))

    def test_unregistrable_name_that_exists_is_classified_normally(self):
        # Old accounts can predate the naming rule. If it exists, rule 1 is moot.
        legacy = {"found": True, "login": "old--name", "type": "User"}
        self.assertEqual(classify_entry("old--name", "tool-mcp", legacy, REPO_GONE),
                         ("repo_missing_owner_exists", None))

    def test_org_exists_repo_gone(self):
        self.assertEqual(classify_entry("Acme-Labs", "tool-mcp", FOUND_ORG, REPO_GONE),
                         ("repo_missing_owner_exists", None))

    def test_user_exists_repo_gone(self):
        self.assertEqual(classify_entry("acme-dev", "tool-mcp", FOUND_USER, REPO_GONE),
                         ("repo_missing_owner_exists", None))

    def test_owner_exists_repo_lookup_failed(self):
        self.assertEqual(classify_entry("acme-dev", "tool-mcp", FOUND_USER, None),
                         ("error", None))


class ClassifyResolves(unittest.TestCase):

    def test_same_name_is_ok(self):
        self.assertEqual(
            classify_entry("acme-dev", "tool-mcp", FOUND_USER, repo_at("acme-dev/tool-mcp")),
            ("ok", None))

    def test_case_difference_is_ok_not_redirected(self):
        self.assertEqual(
            classify_entry("Acme-Labs", "Tool-MCP", FOUND_ORG, repo_at("acme-labs/tool-mcp")),
            ("ok", None))

    def test_moved_to_other_owner(self):
        self.assertEqual(
            classify_entry("acme-dev", "tool-mcp", FOUND_USER, repo_at("acme-labs/tool-mcp")),
            ("redirected", "acme-labs/tool-mcp"))

    def test_renamed_within_owner(self):
        self.assertEqual(
            classify_entry("acme-dev", "tool-mcp", FOUND_USER, repo_at("acme-dev/tool-server")),
            ("redirected", "acme-dev/tool-server"))


class ClassifyContract(unittest.TestCase):

    CASES = [
        ("gone-dev", "r", OWNER_GONE, REPO_GONE),
        ("bad_name", "r", OWNER_GONE, None),
        ("acme-dev", "r", None, None),
        ("acme-dev", "r", FOUND_USER, REPO_GONE),
        ("acme-dev", "r", FOUND_USER, repo_at("acme-dev/r")),
        ("acme-dev", "r", FOUND_USER, repo_at("x/r")),
    ]

    def test_always_a_known_class_and_a_tuple(self):
        for args in self.CASES:
            with self.subTest(args=args):
                out = classify_entry(*args)
                self.assertIsInstance(out, tuple)
                self.assertEqual(len(out), 2)
                self.assertIn(out[0], CLASSIFICATIONS)

    def test_does_not_modify_its_inputs(self):
        owner, repo = dict(FOUND_USER), repo_at("x/r")
        classify_entry("acme-dev", "r", owner, repo)
        self.assertEqual(owner, FOUND_USER)
        self.assertEqual(repo, repo_at("x/r"))


# ------------------------------------------------------------------ plumbing

class PlumbingUrls(unittest.TestCase):

    def test_parse(self):
        p = repojack.parse_github_url
        self.assertEqual(p("https://github.com/acme-dev/tool-mcp"), ("acme-dev", "tool-mcp"))
        self.assertEqual(p("https://github.com/acme-dev/tool-mcp.git"), ("acme-dev", "tool-mcp"))
        self.assertEqual(p("https://github.com/acme-dev/tool-mcp/"), ("acme-dev", "tool-mcp"))
        self.assertEqual(p("https://github.com/Acme/Tool/tree/main/src"), ("Acme", "Tool"))
        self.assertEqual(p("http://www.github.com/a/b?x=1"), ("a", "b"))
        self.assertEqual(p(" https://github.com/a/b "), ("a", "b"))

    def test_parse_rejects_non_github_and_incomplete(self):
        p = repojack.parse_github_url
        for url in (None, "", "https://gitlab.com/a/b", "https://github.com/acme",
                    "https://gist.github.com/a/b", "https://github.com.evil.example/a/b",
                    "https://github.com/a/.git"):
            with self.subTest(url=url):
                self.assertIsNone(p(url))

    def test_registrable_login(self):
        ok = ("a", "acme-dev", "A1", "x" * 39)
        bad = ("", "-acme", "acme-", "ac--me", "acme_dev", "acme.dev", "x" * 40)
        for login in ok:
            self.assertTrue(repojack.is_registrable_login(login), login)
        for login in bad:
            self.assertFalse(repojack.is_registrable_login(login), login)


class PlumbingSelection(unittest.TestCase):

    def test_select_only_unreachable_github(self):
        rows = [
            {"name": "a", "repository_url": "https://github.com/x/a", "reachable": True,
             "error": None},
            {"name": "b", "repository_url": "https://github.com/x/b", "reachable": False,
             "error": "fatal: repository 'https://github.com/x/b/' not found"},
            {"name": "c", "repository_url": "https://gitlab.com/x/c", "reachable": False,
             "error": "not found"},
            {"name": "d", "repository_url": "https://github.com/y/d", "reachable": False,
             "error": "fatal: could not read Username for 'https://github.com'"},
        ]
        selected, skipped = repojack.select_entries(rows)
        self.assertEqual([e["name"] for e in selected], ["b", "d"])
        self.assertEqual(skipped, 1)
        self.assertEqual(selected[0]["tier2_reason"], "not_found")
        self.assertEqual(selected[1]["tier2_reason"], "auth_wanted")


def graphql_ok(data: dict, errors: list | None = None):
    body = {"data": {**data, "rateLimit": {"remaining": 900,
                                          "resetAt": "2099-01-01T00:00:00Z"}}}
    if errors:
        body["errors"] = errors
    return 200, {}, body


@mock.patch.object(repojack.time, "sleep", lambda s: None)
class PlumbingGraphql(unittest.TestCase):

    def test_alias_order_and_error_mapping(self):
        # Make the mapping explicit: sorted(["acme","flaky","gone"]) -> o0,o1,o2.
        reply = graphql_ok(
            {"o0": {"login": "acme", "__typename": "User"}, "o1": None, "o2": None},
            errors=[{"type": "SERVICE_UNAVAILABLE", "path": ["o1"]},
                    {"type": "NOT_FOUND", "path": ["o2"]}])
        with mock.patch.object(repojack, "_http_post_json", return_value=reply):
            out, _ = repojack.lookup_owners(["gone", "acme", "flaky"], "t")
        self.assertTrue(out["acme"]["found"])
        self.assertIsNone(out["flaky"])                  # unknown, not missing
        self.assertEqual(out["gone"]["found"], False)

    def test_null_without_error_counts_as_missing(self):
        with mock.patch.object(repojack, "_http_post_json", return_value=graphql_ok({"o0": None})):
            out, _ = repojack.lookup_owners(["gone"], "t")
        self.assertEqual(out["gone"]["found"], False)

    def test_pathless_error_makes_nulls_unknown(self):
        reply = graphql_ok({"o0": {"login": "a", "__typename": "User"}, "o1": None},
                           errors=[{"type": "INTERNAL", "message": "timeout"}])
        with mock.patch.object(repojack, "_http_post_json", return_value=reply):
            out, _ = repojack.lookup_owners(["a", "b"], "t")
        self.assertTrue(out["a"]["found"])
        self.assertIsNone(out["b"])

    def test_whole_query_failure_is_unknown_not_missing(self):
        with mock.patch.object(repojack, "_http_post_json", return_value=(502, {}, None)):
            out, _ = repojack.lookup_owners(["a", "b"], "t")
        self.assertEqual(out, {"a": None, "b": None})

    def test_retries_then_succeeds(self):
        replies = [(502, {}, None), (403, {"Retry-After": "1"}, None),
                   graphql_ok({"o0": {"login": "a", "__typename": "User"}})]
        with mock.patch.object(repojack, "_http_post_json", side_effect=replies) as post:
            out, _ = repojack.lookup_owners(["a"], "t")
        self.assertEqual(post.call_count, 3)
        self.assertTrue(out["a"]["found"])

    def test_network_error_is_retried(self):
        import urllib.error
        replies = [urllib.error.URLError("down"),
                   graphql_ok({"o0": {"login": "a", "__typename": "User"}})]
        with mock.patch.object(repojack, "_http_post_json", side_effect=replies):
            out, _ = repojack.lookup_owners(["a"], "t")
        self.assertTrue(out["a"]["found"])

    def test_bad_token_stops_retrying(self):
        with mock.patch.object(repojack, "_http_post_json",
                               return_value=(401, {}, None)) as post:
            out, _ = repojack.lookup_owners(["a"], "t")
        self.assertEqual(post.call_count, 1)
        self.assertIsNone(out["a"])

    def test_batches_of_batch_size(self):
        logins = [f"user{i}" for i in range(repojack.BATCH + 3)]

        def reply(url, payload, headers):
            return graphql_ok({a: None for a in payload["variables"]})

        with mock.patch.object(repojack, "_http_post_json", side_effect=reply):
            out, queries = repojack.lookup_owners(logins, "t")
        self.assertEqual(queries, 2)
        self.assertEqual(len(out), len(logins))

    def test_owner_case_duplicates_asked_once(self):
        with mock.patch.object(repojack, "_http_post_json",
                               return_value=graphql_ok({"o0": None})) as post:
            out, _ = repojack.lookup_owners(["Acme", "acme", "ACME"], "t")
        self.assertEqual(len(post.call_args[0][1]["variables"]), 1)
        self.assertEqual(list(out), ["acme"])

    def test_names_travel_as_variables_not_in_query_text(self):
        evil = 'x") { viewer { login } } #'
        with mock.patch.object(repojack, "_http_post_json",
                               return_value=graphql_ok({"o0": None})) as post:
            repojack.lookup_owners([evil], "t")
        payload = post.call_args[0][1]
        self.assertNotIn(evil, payload["query"])
        self.assertEqual(payload["variables"], {"o0": evil})

    def test_repo_lookup(self):
        reply = graphql_ok({"r0": {"nameWithOwner": "new/tool"}, "r1": None},
                           errors=[{"type": "NOT_FOUND", "path": ["r1"]}])
        with mock.patch.object(repojack, "_http_post_json", return_value=reply):
            out, _ = repojack.lookup_repos([("old", "tool"), ("x", "y")], "t")
        self.assertEqual(out["old/tool"], {"found": True, "name_with_owner": "new/tool"})
        self.assertEqual(out["x/y"], {"found": False, "name_with_owner": None})

    def test_low_rate_limit_waits(self):
        body = {"data": {"o0": None, "rateLimit": {"remaining": 3,
                                                   "resetAt": "2000-01-01T00:00:00Z"}}}
        waits = []
        with mock.patch.object(repojack, "_http_post_json", return_value=(200, {}, body)), \
             mock.patch.object(repojack.time, "sleep", side_effect=waits.append):
            repojack.lookup_owners(["a"], "t")
        self.assertIn(5, waits)          # reset already passed: waits the 5s margin


class PlumbingPublication(unittest.TestCase):
    """Per-entry rows are a target list. They must never land in data/."""

    def test_rows_out_under_data_is_refused(self):
        with self.assertRaises(SystemExit) as ctx:
            repojack.main(["--rows-out", "data/repojack/rows.jsonl", "--rest-smoke"])
        self.assertIn("data/", str(ctx.exception))

    def test_smoke_never_writes_totals_to_data(self):
        with self.assertRaises(SystemExit):
            repojack.main(["--rest-smoke", "--out-dir", "data/repojack-x"])

    def test_summary_names_nobody(self):
        rows = [
            {"owner": "secret-owner", "repo": "secret-repo", "name": "io.secret/srv",
             "repository_url": "https://github.com/secret-owner/secret-repo",
             "tier2_reason": "not_found", "classification": "owner_missing"},
            {"owner": "Secret-Owner", "repo": "other", "name": "io.secret/two",
             "repository_url": "https://github.com/Secret-Owner/other",
             "tier2_reason": "auth_wanted", "classification": "owner_missing"},
        ]
        text = json.dumps(repojack.summarise(rows)).lower()
        self.assertNotIn("secret", text)
        summary = repojack.summarise(rows)
        self.assertEqual(summary["counts"]["owner_missing"], 2)
        self.assertEqual(summary["owner_missing_unique_owners"], 1)
        self.assertEqual(set(summary["counts"]), set(CLASSIFICATIONS))

    @mock.patch.object(repojack.time, "sleep", lambda s: None)
    def test_too_many_errors_writes_no_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp, "repos-x.jsonl")
            state.write_text(json.dumps({
                "observed_at": "2026-01-01T00:00:00+00:00", "name": "n",
                "repository_url": "https://github.com/a/b", "reachable": False,
                "error": "not found"}) + "\n", encoding="utf-8")
            out_dir = Path(tmp, "out")
            with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "t"}), \
                 mock.patch.object(repojack, "_http_post_json", return_value=(502, {}, None)), \
                 mock.patch.object(repojack, "classify_entry", return_value=("error", None)):
                code = repojack.main(["--state-file", str(state), "--out-dir", str(out_dir)])
            self.assertEqual(code, 1)
            self.assertFalse(out_dir.exists())


if __name__ == "__main__":
    unittest.main()
