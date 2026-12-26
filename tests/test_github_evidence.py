"""RC4: GitHub evidence is measured, never invented."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import github_evidence  # noqa: E402


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fake_api(path):
    if path.endswith("/languages"):
        return {"Python": 8000, "JavaScript": 2000}
    if "/releases" in path:
        return [{"tag_name": "v1.2.0", "name": "v1.2.0", "published_at": "2026-12-01T10:00:00Z",
                 "html_url": "https://github.com/acme/demo/releases/tag/v1.2.0"}]
    if "/commits" in path:
        return [{"sha": "abcdef1234567", "html_url": "https://github.com/acme/demo/commit/abcdef1",
                 "commit": {"author": {"date": "2026-12-20T10:00:00Z"}, "message": "Fix the retry loop\n\nbody"}}] * 3
    if "/pulls" in path:
        return [{"merged_at": "2026-12-02T10:00:00Z"}, {"merged_at": None}]
    return {"full_name": "acme/demo", "html_url": "https://github.com/acme/demo", "description": "A demo",
            "stargazers_count": 42, "forks_count": 3, "open_issues_count": 1, "language": "Python",
            "topics": ["cli", "agents"], "created_at": "2026-01-01T00:00:00Z", "pushed_at": "2026-12-20T00:00:00Z"}


class EvidenceCollection(unittest.TestCase):
    def collect(self):
        return github_evidence.collect("acme/demo", since_days=30, api=fake_api)

    def test_counts_come_from_the_api_responses(self):
        evidence = self.collect()
        self.assertEqual(evidence["repo"], "acme/demo")
        self.assertEqual(evidence["stars"], 42)
        self.assertEqual(evidence["commits_in_window"], 3)
        self.assertEqual(evidence["merged_pull_requests_sampled"], 1)
        self.assertEqual(evidence["latest_releases"][0]["tag"], "v1.2.0")
        self.assertEqual(evidence["languages"][0], {"language": "Python", "share": 0.8})
        self.assertEqual(len(evidence["sources"]), 5)

    def test_every_fact_comes_with_its_source(self):
        evidence = self.collect()
        self.assertTrue(all(s.startswith("https://api.github.com/repos/acme/demo") for s in evidence["sources"]))

    def test_a_missing_count_is_none_not_zero(self):
        def sparse(path):
            if path.endswith("/languages"):
                return {}
            if "/releases" in path or "/commits" in path or "/pulls" in path:
                return []
            return {"full_name": "acme/demo", "html_url": "https://github.com/acme/demo"}

        evidence = github_evidence.collect("acme/demo", api=sparse)
        self.assertIsNone(evidence["stars"])
        self.assertEqual(evidence["commits_in_window"], 0)
        self.assertEqual(github_evidence.facts(evidence), [])

    def test_post_states_only_measured_facts(self):
        text = github_evidence.evidence_post(self.collect())
        self.assertIn("3 commits in the last 30 days", text)
        self.assertIn("42 stars on GitHub", text)
        self.assertIn("latest release v1.2.0", text)
        self.assertIn("https://github.com/acme/demo", text)
        self.assertNotIn("None", text)

    def test_sample_flag_is_stated_when_the_window_was_capped(self):
        evidence = github_evidence.collect("acme/demo", since_days=30, max_commits=2,
                                           api=lambda p: fake_api(p) if "/commits" not in p
                                           else fake_api(p) * 2)
        self.assertTrue(evidence["commits_sampled"])
        self.assertIn("+ commits", github_evidence.evidence_post(evidence))

    def test_bad_repo_argument_is_refused(self):
        with self.assertRaises(github_evidence.GitHubEvidenceError):
            github_evidence.collect("not-a-repo", api=fake_api)

    def test_cli_prints_json_and_post(self):
        tool = script("github_evidence")
        with mock.patch.object(github_evidence, "collect", return_value=self.collect()):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(tool.main(["--repo", "acme/demo", "--json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["repo"], "acme/demo")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(tool.main(["--repo", "acme/demo", "--post"]), 0)
            self.assertIn("commits in the last 30 days", out.getvalue())

    def test_cli_reports_a_lookup_failure_without_a_traceback(self):
        tool = script("github_evidence")
        with mock.patch.object(github_evidence, "collect",
                                        side_effect=github_evidence.GitHubEvidenceError("no token")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(tool.main(["--repo", "acme/demo"]), 1)
            self.assertIn("no token", err.getvalue())


if __name__ == "__main__":
    unittest.main()
