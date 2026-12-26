#!/usr/bin/env python3
"""Export the approval store to studio/data.json for the offline Studio PWA.

Usage:
  python3 scripts/export_studio.py [--out studio/data.json]

The export contains approval records, dispatches, receipts, the routine log and
the full ledger, so the Studio can render the dashboard and re-verify the hash
chain in the browser without a backend. It is written with 0600 permissions
because it includes draft text and provider responses (already redacted).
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


def build_export() -> dict:
    approvals = approval_store.list_approvals()
    dispatches = approval_store.list_dispatches()
    ledger = approval_store.ledger_entries()
    return {
        "export_version": 1,
        "generated_at": approval_store._iso(approval_store.utcnow()),
        "approvals": [
            {
                "approval_id": row["approval_id"],
                "state": row["state"],
                "kind": row["kind"],
                "account": row["account"],
                "created_at": row["created_at"],
                "expires_at": row["expires_at"],
                "action_hash": row["action_hash"],
                "action": json.loads(row["action_json"]),
            }
            for row in approvals
        ],
        "dispatches": [
            {
                "dispatch_id": row["dispatch_id"],
                "approval_id": row["approval_id"],
                "state": row["state"],
                "provider_id": row["provider_id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "error": row["error"],
                "kind": json.loads(row["action_json"]).get("kind"),
                "account": json.loads(row["action_json"]).get("account"),
                "action_hash": row["action_hash"],
                "ledger_seq": row["ledger_seq"],
                "ledger_hash": row["ledger_hash"],
            }
            for row in dispatches
        ],
        "routine": approval_store.routine_entries(),
        "ledger": [
            {"seq": row["seq"], "ts": row["ts"], "event": row["event"],
             "detail_json": row["detail_json"], "prev_hash": row["prev_hash"],
             "entry_hash": row["entry_hash"]}
            for row in ledger
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the approval store for the Studio PWA")
    parser.add_argument("--out", default=str(ROOT / "studio" / "data.json"))
    args = parser.parse_args(argv)

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = build_export()
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    print(f"wrote {target} ({len(payload['approvals'])} approvals, "
          f"{len(payload['dispatches'])} dispatches, {len(payload['ledger'])} ledger entries)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
