#!/usr/bin/env python3
"""Human approval CLI for publishing actions.

This is the only supported way to create an approval record. It renders the
exact action, asks the person at the keyboard to type the first 8 characters
of the action's SHA-256, and only then writes a single-use approval bound to
that payload. `lib.publish()` refuses to send anything without one.

Usage:
  python3 scripts/approve.py request --kind post --file draft.txt [--account linkedin-xxx]
  python3 scripts/approve.py request --kind comment --file reply.txt --post-urn urn:li:activity:1
  python3 scripts/approve.py list [--state pending]
  python3 scripts/approve.py status <approval-id>
  python3 scripts/approve.py revoke <approval-id>
  python3 scripts/approve.py reconcile
  python3 scripts/approve.py receipt <dispatch-id>
  python3 scripts/approve.py public-key

What the confirmation does and does not prove
---------------------------------------------
The typed hash is a human gate: it makes sure the approver saw the payload
that is about to be authorised, and it cannot be satisfied by a caller that
never rendered the payload. It is not a defence against a host that is already
fully compromised - anything that can run commands as this user can also type
eight characters.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402
from lib.approval import render_approval_card  # noqa: E402

KINDS = ("post", "comment", "reply", "reshare")


def _normalize_reaction(value: str) -> str:
    try:
        from lib.publora_client import normalize_reaction

        return normalize_reaction(value)
    except Exception:  # requests missing: the alias table is a convenience only
        return value.upper()


def _read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def _action_from_args(args: argparse.Namespace, text: str) -> dict:
    account = args.account or os.getenv("LINKEDIN_PLATFORM_ID") or "unresolved"
    reaction_type = _normalize_reaction(args.reaction_type) if args.reaction_type else None
    reaction_target = None
    if reaction_type:
        reaction_target = args.parent_comment or args.post_urn
    return approval_store.action_for(
        args.kind,
        text=text,
        account=account,
        scheduled_time=args.scheduled_time,
        media_urls=args.media_url or None,
        platforms=args.platform or None,
        post_urn=args.post_urn,
        parent_comment=args.parent_comment,
        reaction_type=reaction_type,
        reaction_target=reaction_target,
        parent=args.parent,
        visibility=(args.visibility or ("PUBLIC" if args.kind == "reshare" else "")).upper() or None,
    )


def cmd_request(args: argparse.Namespace) -> int:
    text = _read_text(args.file)
    if not text.strip():
        print("refusing: the draft is empty", file=sys.stderr)
        return 2
    if len(text) > 3000 and args.kind == "post":
        print(f"refusing: {len(text)} chars, LinkedIn caps posts at 3000", file=sys.stderr)
        return 2

    action = _action_from_args(args, text)
    digest = approval_store.action_hash(action)

    print(render_approval_card(
        kind=args.kind,
        preview_text=text,
        target_url=args.target,
        reaction_type=action.get("reaction_type"),
        extra_context={
            "account": action["account"],
            "scheduled_time": action.get("scheduled_time", "(not scheduled)"),
            "action sha256": digest,
            "expires in": f"{args.ttl} seconds",
        },
    ))
    print()
    try:
        typed = input(
            f"Approve this exact action? Type the first 8 characters of its sha256 ({digest[:8]}): "
        ).strip()
    except (EOFError, OSError):
        print("refusing: no confirmation on stdin, nothing approved", file=sys.stderr)
        return 2
    if typed != digest[:8]:
        print("cancelled: the confirmation did not match. Nothing approved.", file=sys.stderr)
        return 1

    record = approval_store.request_approval(action, ttl_seconds=args.ttl, created_by=args.created_by)
    print(f"approval_id: {record['approval_id']}")
    print(f"expires_at:  {record['expires_at']}")
    print()
    print("Use it once, for this exact payload:")
    print(f"  python3 scripts/schedule_post.py --file {args.file} --approval-id {record['approval_id']}")
    print(f"  or  lib.publish(kind={args.kind!r}, draft_text=<same text>, target_url=<url>, "
          f"approval_id={record['approval_id']!r}, ...)")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    rows = approval_store.list_approvals(args.state)
    if not rows:
        print("no approvals")
        return 0
    print("| approval_id | state | kind | account | expires_at | action sha256 |")
    print("|---|---|---|---|---|---|")
    for row in rows:
        print(f"| {row['approval_id']} | {row['state']} | {row['kind']} | {row['account']} "
              f"| {row['expires_at']} | {row['action_hash'][:16]} |")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    row = approval_store.get_approval(args.approval_id)
    if row is None:
        print(f"unknown approval {args.approval_id}", file=sys.stderr)
        return 1
    print(json.dumps(row, indent=2))
    return 0


def cmd_revoke(args: argparse.Namespace) -> int:
    if approval_store.revoke_approval(args.approval_id):
        print(f"revoked {args.approval_id}")
        return 0
    print(f"{args.approval_id} was not pending: nothing revoked", file=sys.stderr)
    return 1


def cmd_reconcile(_: argparse.Namespace) -> int:
    print(json.dumps(approval_store.reconcile(), indent=2))
    return 0


def cmd_receipt(args: argparse.Namespace) -> int:
    from lib import receipts

    try:
        receipt = receipts.receipt_for(args.dispatch_id)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(receipt, indent=2))
    if receipt.get("signature_alg") == "ed25519":
        print(f"signature: {'valid' if receipts.verify_receipt(receipt) else 'INVALID'}")
    else:
        print("signature: none (install `cryptography` to sign receipts)")
    return 0


def cmd_public_key(_: argparse.Namespace) -> int:
    from lib import receipts

    key = receipts.public_key_b64()
    if key is None:
        print("receipt signing unavailable: install `cryptography`", file=sys.stderr)
        return 1
    print(key)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Human approval CLI for publishing actions")
    sub = parser.add_subparsers(dest="command", required=True)

    request = sub.add_parser("request", help="approve one exact action")
    request.add_argument("--kind", required=True, choices=KINDS)
    request.add_argument("--file", required=True, help="draft file, or - for stdin")
    request.add_argument("--account", help="platform id this is bound to (default: LINKEDIN_PLATFORM_ID)")
    request.add_argument("--target", help="target URL, shown to the approver only")
    request.add_argument("--scheduled-time", help="ISO 8601 UTC schedule the approval is bound to")
    request.add_argument("--post-urn", help="post URN for comment/reply")
    request.add_argument("--parent-comment", help="parent comment URN for reply/reaction")
    request.add_argument("--reaction-type", help="reaction to send with the comment/reply")
    request.add_argument("--parent", help="original post URN for reshare")
    request.add_argument("--visibility", help="reshare visibility: PUBLIC or CONNECTIONS")
    request.add_argument("--media-url", action="append", help="media URL (repeatable)")
    request.add_argument("--platform", action="append", help="platform id for a post (repeatable)")
    request.add_argument("--ttl", type=int, default=approval_store.DEFAULT_TTL_SECONDS,
                         help="seconds until the approval expires (default 900)")
    request.add_argument("--created-by", default="human", help="label recorded with the approval")
    request.set_defaults(func=cmd_request)

    listing = sub.add_parser("list", help="list approvals")
    listing.add_argument("--state", choices=("pending", "consumed", "expired", "revoked"))
    listing.set_defaults(func=cmd_list)

    status = sub.add_parser("status", help="show one approval")
    status.add_argument("approval_id")
    status.set_defaults(func=cmd_status)

    revoke = sub.add_parser("revoke", help="withdraw an unused approval")
    revoke.add_argument("approval_id")
    revoke.set_defaults(func=cmd_revoke)

    reconcile = sub.add_parser("reconcile", help="expire stale approvals and orphaned dispatches")
    reconcile.set_defaults(func=cmd_reconcile)

    receipt = sub.add_parser("receipt", help="print and check the receipt for a dispatch")
    receipt.add_argument("dispatch_id")
    receipt.set_defaults(func=cmd_receipt)

    public_key = sub.add_parser("public-key", help="print the receipt-signing public key")
    public_key.set_defaults(func=cmd_public_key)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
