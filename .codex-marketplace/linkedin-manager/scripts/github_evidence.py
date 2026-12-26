#!/usr/bin/env python3
"""Measured GitHub evidence for a repository, and a draft post built from it.

Usage:
  python3 scripts/github_evidence.py --repo owner/name
  python3 scripts/github_evidence.py --repo owner/name --json
  python3 scripts/github_evidence.py --repo owner/name --post

Reads with `GITHUB_TOKEN` (or the `gh` CLI when it is signed in). Every figure
comes from an API response and carries its endpoint; nothing is estimated, and
a count that could not be read is left out of the draft rather than guessed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import github_evidence  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GitHub evidence for evidence-backed posts")
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--days", type=int, default=30, help="window for the commit count (default 30)")
    parser.add_argument("--json", action="store_true", help="print the evidence as JSON")
    parser.add_argument("--post", action="store_true", help="print a draft post built from the evidence")
    args = parser.parse_args(argv)

    try:
        evidence = github_evidence.collect(args.repo, since_days=args.days)
    except github_evidence.GitHubEvidenceError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(evidence, indent=2))
    elif args.post:
        print(github_evidence.evidence_post(evidence))
    else:
        print(f"{evidence['repo']}  {evidence['url']}")
        for line in github_evidence.facts(evidence):
            print(f"  - {line}")
        print("  sources:")
        for source in evidence["sources"]:
            print(f"    {source}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
