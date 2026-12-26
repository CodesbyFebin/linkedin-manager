"""GitHub evidence: measured facts about a repository, for evidence-backed posts.

Every number this module returns is counted from a GitHub API response, and
every item carries the endpoint it came from. Nothing is inferred, estimated
or embellished: if a count could not be read, it is `None` and the generated
draft leaves it out instead of guessing.

Read-only. It uses `GITHUB_TOKEN`/`GH_TOKEN` when set, otherwise the `gh` CLI
when it is installed and signed in.
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

API = "https://api.github.com"


class GitHubEvidenceError(RuntimeError):
    pass


def _default_get(path: str) -> Any:
    """GET one API path as JSON, via a token or the gh CLI."""
    token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if token:
        request = urllib.request.Request(
            f"{API}{path}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "User-Agent": "linkedin-manager-github-evidence",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise GitHubEvidenceError(f"GitHub API {path} -> HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise GitHubEvidenceError(f"GitHub API {path} unreachable: {exc.reason}") from exc
    try:
        proc = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=30)
    except FileNotFoundError as exc:
        raise GitHubEvidenceError(
            "no GITHUB_TOKEN and no gh CLI: set GITHUB_TOKEN to read repository evidence"
        ) from exc
    if proc.returncode != 0:
        raise GitHubEvidenceError(f"gh api {path} failed: {proc.stderr.strip()[:200]}")
    return json.loads(proc.stdout)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def collect(
    repo: str,
    *,
    since_days: int = 30,
    max_commits: int = 100,
    api: Optional[Callable[[str], Any]] = None,
) -> dict[str, Any]:
    """Collect measured evidence for `owner/name`."""
    get = api or _default_get
    if "/" not in repo:
        raise GitHubEvidenceError(f"expected owner/name, got {repo!r}")
    since = _iso(datetime.now(timezone.utc) - timedelta(days=since_days))

    meta = get(f"/repos/{repo}")
    languages = get(f"/repos/{repo}/languages")
    releases = get(f"/repos/{repo}/releases?per_page=5")
    commits = get(f"/repos/{repo}/commits?per_page={max_commits}&since={urllib.parse.quote(since)}")
    pulls = get(f"/repos/{repo}/pulls?state=closed&per_page=100")

    commit_rows = commits if isinstance(commits, list) else []
    release_rows = releases if isinstance(releases, list) else []
    merged = [p for p in (pulls if isinstance(pulls, list) else []) if p.get("merged_at")]

    total_bytes = sum(languages.values()) if isinstance(languages, dict) else 0
    top_languages = [
        {"language": name, "share": round(count / total_bytes, 3)}
        for name, count in sorted((languages or {}).items(), key=lambda kv: -kv[1])[:5]
    ] if total_bytes else []

    return {
        "repo": meta.get("full_name") or repo,
        "url": meta.get("html_url") or f"https://github.com/{repo}",
        "description": meta.get("description"),
        "stars": meta.get("stargazers_count"),
        "forks": meta.get("forks_count"),
        "open_issues": meta.get("open_issues_count"),
        "language": meta.get("language"),
        "languages": top_languages,
        "topics": meta.get("topics") or [],
        "created_at": meta.get("created_at"),
        "pushed_at": meta.get("pushed_at"),
        "window_days": since_days,
        "commits_in_window": len(commit_rows),
        "commits_sampled": len(commit_rows) >= max_commits,
        "recent_commits": [
            {
                "sha": (row.get("sha") or "")[:7],
                "date": (row.get("commit", {}).get("author", {}) or {}).get("date"),
                "message": (row.get("commit", {}).get("message") or "").splitlines()[0][:120],
                "url": row.get("html_url"),
            }
            for row in commit_rows[:10]
        ],
        "latest_releases": [
            {"tag": row.get("tag_name"), "name": row.get("name"),
             "published_at": row.get("published_at"), "url": row.get("html_url")}
            for row in release_rows
        ],
        "merged_pull_requests_sampled": len(merged),
        "sources": [
            f"{API}/repos/{repo}",
            f"{API}/repos/{repo}/languages",
            f"{API}/repos/{repo}/releases",
            f"{API}/repos/{repo}/commits?since={since}",
            f"{API}/repos/{repo}/pulls?state=closed",
        ],
        "collected_at": _iso(datetime.now(timezone.utc)),
    }


def facts(evidence: dict[str, Any]) -> list[str]:
    """The lines a post may state, each one read straight off `evidence`."""
    lines: list[str] = []
    if evidence.get("commits_in_window"):
        more = "+" if evidence.get("commits_sampled") else ""
        lines.append(f"{evidence['commits_in_window']}{more} commits in the last {evidence['window_days']} days")
    if evidence.get("latest_releases"):
        latest = evidence["latest_releases"][0]
        lines.append(f"latest release {latest['tag']}"
                     + (f" ({latest['published_at'][:10]})" if latest.get("published_at") else ""))
    if evidence.get("stars") is not None:
        lines.append(f"{evidence['stars']} stars on GitHub")
    if evidence.get("merged_pull_requests_sampled"):
        lines.append(f"{evidence['merged_pull_requests_sampled']} merged pull requests (recent sample)")
    if evidence.get("language"):
        lines.append(f"primary language: {evidence['language']}")
    if evidence.get("topics"):
        lines.append("topics: " + ", ".join(evidence["topics"][:6]))
    return lines


def evidence_post(evidence: dict[str, Any]) -> str:
    """A draft post that only states what `evidence` measured.

    It is a starting point for a human to edit: the numbers are real, the
    sentences are the author's to write. Anything not measured is left out.
    """
    lines = facts(evidence)
    head = f"{evidence['repo']} - the last {evidence['window_days']} days"
    body = [
        head,
        "",
        evidence.get("description") or "",
        "",
        "What actually shipped:",
        *[f"- {line}" for line in lines],
        "",
        f"Repo: {evidence['url']}",
        "",
        "#buildinpublic",
    ]
    return "\n".join(line for line in body if line is not None).replace("\n\n\n", "\n\n").strip()
