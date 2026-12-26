#!/usr/bin/env python3
"""Reconcile dispatches whose outcome the provider never confirmed.

A dispatch becomes `unknown` when the request may or may not have reached the
provider: a timeout, a 5xx, or a worker whose lease expired before it recorded
the result. Nothing in the bundle can tell which happened - the account can.
This CLI lists those dispatches and records your decision, so the action is
either confirmed (accepted) or released for a new approval (failed).

Usage:
  python3 scripts/reconcile.py
  python3 scripts/reconcile.py --json
  python3 scripts/reconcile.py --dispatch dsp_123 --outcome accepted --provider-id pg-9
  python3 scripts/reconcile.py --dispatch dsp_123 --outcome failed --note "not in dashboard"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402


def list_unknown(as_json: bool) -> int:
    rows = approval_store.list_dispatches("unknown")
    if as_json:
        print(json.dumps([{**{k: r[k] for k in ("dispatch_id", "approval_id", "created_at",
                                                "error", "provider_id")},
                           "kind": json.loads(r["action_json"]).get("kind")} for r in rows], indent=2))
        return 0
    if not rows:
        print("no dispatches need reconciliation")
        return 0
    print("| dispatch | created | kind | error |")
    print("|---|---|---|---|")
    for row in rows:
        action = json.loads(row["action_json"])
        print(f"| {row['dispatch_id']} | {row['created_at']} | {action.get('kind')} | {row['error']} |")
    print()
    print("Check the account, then record the answer:")
    print("  python3 scripts/reconcile.py --dispatch <id> --outcome accepted --provider-id <id>")
    print("  python3 scripts/reconcile.py --dispatch <id> --outcome failed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reconcile unknown dispatches")
    parser.add_argument("--dispatch", help="dispatch id to resolve")
    parser.add_argument("--outcome", choices=("accepted", "failed"),
                        help="what the provider actually shows for it")
    parser.add_argument("--provider-id", help="provider id for an accepted dispatch")
    parser.add_argument("--note", default="", help="what you checked")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--housekeep", action="store_true",
                        help="also expire stale approvals and orphan dead leases first")
    args = parser.parse_args(argv)

    if args.housekeep:
        print(json.dumps(approval_store.reconcile(), indent=2))

    if args.dispatch:
        if not args.outcome:
            parser.error("--dispatch needs --outcome accepted|failed")
        try:
            result = approval_store.resolve_dispatch(
                args.dispatch, outcome=args.outcome,
                provider_id=args.provider_id, note=args.note,
            )
        except (KeyError, approval_store.ApprovalError) as exc:
            print(f"✗ {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2))
        return 0

    return list_unknown(args.json)


if __name__ == "__main__":
    sys.exit(main())
