#!/usr/bin/env python3
"""Weekly publishing report from the local approval store.

Usage:
  python3 scripts/weekly_report.py                # last 7 days, Markdown
  python3 scripts/weekly_report.py --days 30 --json
  python3 scripts/weekly_report.py --out report.md

The figures are this machine's own approval, dispatch and ledger records. They
are not LinkedIn engagement metrics: the bundle has no permission to read a
post's impressions or reactions.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import analytics, approval_store  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Weekly publishing report")
    parser.add_argument("--days", type=int, default=7, help="window in days (default 7)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    parser.add_argument("--out", help="write the report to this file")
    args = parser.parse_args(argv)

    summary = analytics.summarise(days=args.days)
    text = json.dumps(summary, indent=2) if args.json else analytics.weekly_report_markdown(summary)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    approval_store.log_event("report.generated", {"days": args.days, "format": "json" if args.json else "md"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
