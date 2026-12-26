#!/usr/bin/env python3
"""Run the release gates and write the evidence file.

Usage:
  python3 scripts/release_check.py            # run everything, print a table
  python3 scripts/release_check.py --json     # machine-readable
  python3 scripts/release_check.py --out docs/release-evidence.json

Every gate is a real command run in this checkout; the result recorded is the
one it produced. Gates that need something this machine does not have (a live
provider account, a browser matrix) are recorded as `not_run` with the reason,
never as a pass.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GATES: list[tuple[str, list[str], int]] = [
    ("byte-compile", [sys.executable, "-m", "compileall", "-q", "lib", "scripts", "tests"], 300),
    ("no tracked secrets", [sys.executable, "scripts/check_no_secrets.py"], 120),
    ("skill frontmatter", [sys.executable, "scripts/check_frontmatter.py"], 120),
    ("catalog freshness", [sys.executable, "scripts/build_catalog.py", "--check"], 120),
    ("markdown references", [sys.executable, "scripts/check_markdown_references.py"], 120),
    ("offline test suite", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], 600),
    ("selftest offline", [sys.executable, "scripts/selftest.py", "--offline"], 600),
    ("marketplace package drift", [sys.executable, "scripts/sync_codex_marketplace.py"], 120),
]


def run_gate(name: str, argv: list[str], timeout: int) -> dict:
    try:
        proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        output = (proc.stdout or "") + (proc.stderr or "")
        status = "passed" if proc.returncode == 0 else "failed"
    except subprocess.TimeoutExpired:
        output, status = f"timed out after {timeout}s", "failed"
    except FileNotFoundError as exc:
        output, status = str(exc), "failed"
    tail = "\n".join(output.strip().splitlines()[-4:])
    return {"name": name, "command": " ".join(argv), "status": status, "tail": tail[:800]}


def tests_count(checks: list[dict]) -> int | None:
    for check in checks:
        if check["name"] == "offline test suite":
            match = re.search(r"Ran (\d+) tests", check["tail"])
            if match:
                return int(match.group(1))
    return None


def not_run() -> list[dict]:
    items = [
        {"name": "live provider integration", "reason": "no Publora, Apify or Pixfaro account in this environment"},
    ]
    if not shutil.which("chromium") and not shutil.which("google-chrome"):
        items.append({"name": "browser smoke (Studio PWA)", "reason": "no Chromium binary on this machine"})
    if not shutil.which("node"):
        items.append({"name": "Studio JS unit checks", "reason": "node is not installed"})
    return items


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the release gates and write evidence")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=str(ROOT / "docs" / "release-evidence.json"))
    parser.add_argument("--skip-tests", action="store_true", help="skip the slow gates (tests, selftest)")
    args = parser.parse_args(argv)

    gates = [g for g in GATES if not (args.skip_tests and g[0] in ("offline test suite", "selftest offline"))]
    checks = [run_gate(*gate) for gate in gates]
    failed = [c for c in checks if c["status"] == "failed"]
    evidence = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": git("rev-parse", "--short", "HEAD") or "unknown",
        "branch": git("rev-parse", "--abbrev-ref", "HEAD") or "unknown",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "checks": checks,
        "not_run": not_run(),
        "summary": {
            "passed": sum(1 for c in checks if c["status"] == "passed"),
            "failed": len(failed),
            "tests": tests_count(checks),
        },
    }

    target = Path(args.out)
    target.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(evidence, indent=2))
    else:
        print(f"commit {evidence['commit']} on {evidence['branch']}")
        for check in checks:
            print(f"  [{check['status']}] {check['name']}")
        for item in evidence["not_run"]:
            print(f"  [not_run] {item['name']} - {item['reason']}")
        print(f"\n{evidence['summary']['passed']} passed, {evidence['summary']['failed']} failed, "
              f"{evidence['summary']['tests']} tests")
        print(f"evidence: {target}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
