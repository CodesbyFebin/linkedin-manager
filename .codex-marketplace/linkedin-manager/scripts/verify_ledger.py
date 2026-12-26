#!/usr/bin/env python3
"""Independently verify the approval ledger.

Deliberately standalone: standard library only, no import of `lib`. It
recomputes the hash chain from the database file, so it can be run against a
copy of the database on a machine that does not trust the process that wrote
it. If it disagrees with `lib.approval_store.verify_ledger()`, one of the two
is wrong - tests/test_approval_enforcement.py pins that they agree.

Usage:
  python3 scripts/verify_ledger.py [--db PATH] [--json]
  python3 scripts/verify_ledger.py --db PATH --receipt <dispatch-id>

Chain rule (must match lib/approval_store._ledger_append):
  entry_hash = sha256(f"{prev_hash}|{ts}|{event}|{detail_json}")
  prev_hash of the first entry is 64 zeros.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

GENESIS = "0" * 64
ROOT = Path(__file__).resolve().parents[1]


def default_db() -> Path:
    override = os.getenv("LINKEDIN_MANAGER_APPROVAL_DB")
    if override:
        return Path(override)
    state_dir = os.getenv("LINKEDIN_MANAGER_STATE_DIR")
    base = Path(state_dir) if state_dir else ROOT / "testing"
    return base / "approvals.db"


def entry_hash(prev: str, ts: str, event: str, detail_json: str) -> str:
    return hashlib.sha256(f"{prev}|{ts}|{event}|{detail_json}".encode("utf-8")).hexdigest()


def verify(db: Path) -> dict:
    if not db.exists():
        return {"ok": False, "entries": 0, "first_bad_seq": None,
                "message": f"no ledger database at {db}"}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT seq, ts, event, detail_json, prev_hash, entry_hash FROM ledger ORDER BY seq"
        ).fetchall()
    finally:
        conn.close()
    prev = GENESIS
    for row in rows:
        expected = entry_hash(prev, row["ts"], row["event"], row["detail_json"])
        if row["prev_hash"] != prev or row["entry_hash"] != expected:
            return {"ok": False, "entries": len(rows), "first_bad_seq": row["seq"],
                    "message": f"ledger entry {row['seq']} does not match the hash chain"}
        prev = row["entry_hash"]
    return {"ok": True, "entries": len(rows), "first_bad_seq": None,
            "head": prev, "message": "ledger intact"}


def verify_receipt(db: Path, dispatch_id: str) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM dispatches WHERE dispatch_id = ?", (dispatch_id,)).fetchone()
        ledger = conn.execute("SELECT entry_hash FROM ledger WHERE seq = ?",
                              (row["ledger_seq"],)).fetchone() if row else None
    finally:
        conn.close()
    if row is None:
        return {"ok": False, "message": f"unknown dispatch {dispatch_id}"}
    linked = bool(ledger and row["ledger_hash"] and ledger["entry_hash"] == row["ledger_hash"])
    return {
        "ok": linked,
        "dispatch_id": row["dispatch_id"],
        "state": row["state"],
        "provider_id": row["provider_id"],
        "action_hash": row["action_hash"],
        "ledger_seq": row["ledger_seq"],
        "ledger_hash": row["ledger_hash"],
        "ledger_link_ok": linked,
        "message": "dispatch is tied to its ledger entry" if linked
                   else "dispatch is not tied to a matching ledger entry",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify the approval ledger hash chain")
    parser.add_argument("--db", help="path to approvals.db (default: testing/approvals.db)")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--receipt", help="also check one dispatch's link to the ledger")
    args = parser.parse_args(argv)
    db = Path(args.db) if args.db else default_db()

    result = verify(db)
    if args.receipt:
        result["receipt"] = verify_receipt(db, args.receipt)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"database: {db}")
        print(f"entries:  {result['entries']}")
        print(f"result:   {'OK' if result['ok'] else 'TAMPERED'} - {result['message']}")
        if "receipt" in result:
            print(f"receipt:  {'OK' if result['receipt']['ok'] else 'BROKEN'} - "
                  f"{result['receipt']['message']}")
    return 0 if result["ok"] and result.get("receipt", {}).get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
