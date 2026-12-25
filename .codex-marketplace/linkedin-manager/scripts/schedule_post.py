#!/usr/bin/env python3
"""CLI: schedule an approved LinkedIn post via Publora at 10:00 local time.

Usage:
    python3 scripts/schedule_post.py --file draft.txt --angle <slug> [--source URL ...]
                                     [--timezone Asia/Kolkata] [--approval-id apr_...] [--dry-run]
    python3 scripts/schedule_post.py --selftest

Schedule rule: today at 10:00 local. If it is already past 10:00, now + 5 min
(Publora treats a missing scheduledTime as "save as draft", so there is no
true "post immediately" call, so the nearest thing is a schedule a few minutes out).

Approval
--------
Scheduling is a write, so it needs a single-use approval record bound to this
exact text, account and schedule:

  * interactive run: the prompt is the approval. Answering `yes` writes the
    record and uses it for this one call;
  * unattended run: pass `--approval-id` from `scripts/approve.py request ...`,
    which a human confirmed. `--approved` on its own is refused: an assertion
    is not an approval record.

The dispatch is written to the approval store before the provider call, and
marked accepted (with the provider's id) after it, so a crash in between
leaves evidence. The same exact action is never scheduled twice.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402
from lib.redact import redact  # noqa: E402

POST_HOUR = 10
LEAD_MINUTES = 5
FEED_URL = "https://www.linkedin.com/feed/"


def slot(now: datetime) -> datetime:
    """Today's 10:00 slot in `now`'s timezone, or now+5min if that has passed."""
    ten = now.replace(hour=POST_HOUR, minute=0, second=0, microsecond=0)
    return ten if now < ten else now + timedelta(minutes=LEAD_MINUTES)


def selftest() -> int:
    tz = timezone(timedelta(hours=-6))
    early = datetime(2026, 9, 7, 8, 30, tzinfo=tz)
    assert slot(early) == datetime(2026, 9, 7, 10, 0, tzinfo=tz)
    late = datetime(2026, 9, 7, 14, 20, tzinfo=tz)
    assert slot(late) == datetime(2026, 9, 7, 14, 25, tzinfo=tz)
    # 10:00 exactly counts as passed -> nudged forward, never scheduled in the past
    assert slot(datetime(2026, 9, 7, 10, 0, tzinfo=tz)) > datetime(2026, 9, 7, 10, 0, tzinfo=tz)
    assert slot(early).astimezone(timezone.utc).isoformat() == "2026-09-07T16:00:00+00:00"
    print("selftest OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", help="path to the final post text (UTF-8)")
    ap.add_argument("--angle", default="", help="sub-topic slug used, for rotation logging")
    ap.add_argument("--source", action="append", default=[], help="source URL/title (repeatable)")
    ap.add_argument("--timezone", default="Asia/Kolkata", help="IANA timezone for the 10:00 slot (default: Asia/Kolkata)")
    ap.add_argument("--approval-id", help="single-use approval id from scripts/approve.py")
    ap.add_argument("--approved", action="store_true",
                    help="deprecated assertion flag; refused unless --approval-id is also given")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if not args.file:
        ap.error("--file is required")

    text = Path(args.file).read_text(encoding="utf-8").strip()
    if not text:
        print("✗ draft file is empty", file=sys.stderr)
        return 2
    if len(text) > 3000:
        print(f"✗ draft is {len(text)} chars, LinkedIn caps posts at 3000", file=sys.stderr)
        return 2

    try:
        tz = ZoneInfo(args.timezone)
    except ZoneInfoNotFoundError:
        ap.error(f"unknown timezone: {args.timezone}")
    when = slot(datetime.now(tz))
    scheduled_utc = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    account = os.getenv("LINKEDIN_PLATFORM_ID") or "unresolved"
    action = approval_store.action_for(
        "post", text=text, account=account, scheduled_time=scheduled_utc
    )
    digest = approval_store.action_hash(action)

    from lib.approval import render_approval_card

    print(render_approval_card(kind="scheduled post", preview_text=text,
        target_url=FEED_URL,
        extra_context={"schedule": when.isoformat(), "UTC": scheduled_utc,
                       "account": account, "action sha256": digest}))

    if args.dry_run:
        print("(dry-run, nothing scheduled)")
        return 0

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")

    from lib import active_backend, publish

    backend = active_backend()
    if backend != "publora":
        print(f"✗ backend is {backend!r}, expected 'publora'. Check PUBLORA_API_KEY "
              f"and LINKEDIN_PLATFORM_ID in .env", file=sys.stderr)
        return 2

    print(f"Account: {account}")

    approval_id = args.approval_id
    if not approval_id:
        if args.approved:
            print("✗ refusing: --approved is an assertion, not an approval record. "
                  "Create a single-use approval with scripts/approve.py request, or run "
                  "interactively and answer the prompt.", file=sys.stderr)
            return 2
        try:
            answer = input("Schedule this exact draft? [yes/no]: ").strip().lower()
        except (EOFError, OSError):
            print("Approval required: rerun interactively, or pass --approval-id from "
                  "scripts/approve.py after explicit approval.", file=sys.stderr)
            return 2
        if answer not in {"yes", "y", "post"}:
            print("Cancelled. Nothing scheduled.")
            return 0
        # The human just confirmed this exact payload: record it as the approval.
        approval_id = approval_store.request_approval(
            action, created_by="schedule_post interactive prompt"
        )["approval_id"]

    try:
        resp = publish(
            "post",
            text,
            FEED_URL,
            scheduled_time=scheduled_utc,
            approval_id=approval_id,
        )
    except approval_store.ApprovalError as exc:
        print(f"✗ refused: {exc}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"✗ publora schedule failed: {e}", file=sys.stderr)
        return 1

    resp = resp or {}
    receipt = resp.get("receipt") or {}
    post_id = receipt.get("provider_id")
    if post_id:
        print(f"✓ scheduled. publora post id: {post_id}")
    else:
        print("✓ provider accepted, but the response named no delivery id. "
              "Recorded as accepted; check the Publora dashboard before resending.")
    print(f"  dispatch: {receipt.get('dispatch_id')}  ledger: #{receipt.get('ledger_seq')}")

    approval_store.log_routine(
        date=when.date().isoformat(),
        angle=args.angle,
        sources=args.source,
        dispatch_id=receipt.get("dispatch_id"),
        post_id=post_id,
        chars=len(text),
    )
    print(f"  response: {json.dumps(redact(resp), ensure_ascii=False)[:400]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
