"""Analytics over the local approval store.

What this measures, exactly: what was approved, what was sent, and what the
provider confirmed - all from this machine's own records. It is not LinkedIn
engagement analytics: the bundle has no permission to read impressions or
reactions for a published post, and nothing here pretends otherwise.

The numbers come from three tables (`approvals`, `dispatches`, `ledger`), so a
report is reproducible from `testing/approvals.db` alone.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from . import approval_store


def _parse(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _within(ts: Optional[str], since: datetime) -> bool:
    moment = _parse(ts)
    return moment is not None and moment >= since


def summarise(days: Optional[int] = 7, conn: Optional[sqlite3.Connection] = None) -> dict[str, Any]:
    """Counts for the last `days` days (or everything when days is None)."""
    own = conn is None
    conn = conn or approval_store.connect()
    try:
        since = approval_store.utcnow() - timedelta(days=days) if days else datetime(1970, 1, 1, tzinfo=timezone.utc)
        approvals = [dict(r) for r in conn.execute("SELECT * FROM approvals").fetchall()]
        dispatches = [dict(r) for r in conn.execute("SELECT * FROM dispatches").fetchall()]
        routine = [dict(r) for r in conn.execute("SELECT * FROM routine_log").fetchall()]
        ledger_count = conn.execute("SELECT COUNT(*) AS n FROM ledger").fetchone()["n"]
    finally:
        if own:
            conn.close()

    approvals = [a for a in approvals if _within(a["created_at"], since)]
    dispatches = [d for d in dispatches if _within(d["created_at"], since)]

    approval_states = Counter(a["state"] for a in approvals)
    dispatch_states = Counter(d["state"] for d in dispatches)
    kinds = Counter(json.loads(d["action_json"]).get("kind", "?") for d in dispatches)
    resolved = dispatch_states["accepted"] + dispatch_states["failed"]
    by_angle = Counter(r["angle"] or "(none)" for r in routine if _within(r["ts"], since))

    return {
        "window_days": days,
        "generated_at": approval_store._iso(approval_store.utcnow()),
        "approvals": {
            "created": len(approvals),
            "by_state": dict(approval_states),
            "consumed_rate": round(approval_states["consumed"] / len(approvals), 3) if approvals else None,
        },
        "dispatches": {
            "total": len(dispatches),
            "by_state": dict(dispatch_states),
            "by_kind": dict(kinds),
            "accepted_rate": round(dispatch_states["accepted"] / resolved, 3) if resolved else None,
            "needs_reconciliation": dispatch_states["unknown"],
        },
        "routine": {"entries": len(routine), "by_angle": dict(by_angle)},
        "ledger": {"entries": ledger_count, **{k: v for k, v in approval_store.verify_ledger().items()
                                               if k in ("ok", "message")}},
        "note": "Local approval and delivery records only; not LinkedIn engagement metrics.",
    }


def weekly_report_markdown(summary: dict[str, Any]) -> str:
    """Render a summary as a short Markdown report."""
    approvals = summary["approvals"]
    dispatches = summary["dispatches"]
    lines = [
        f"# Publishing report - last {summary['window_days']} days",
        "",
        f"Generated {summary['generated_at']}",
        "",
        "## Approvals",
        "",
        f"- Created: **{approvals['created']}**",
        f"- Consumed: {approvals['by_state'].get('consumed', 0)} "
        f"({_pct(approvals['consumed_rate'])})",
        f"- Expired unused: {approvals['by_state'].get('expired', 0)}",
        f"- Revoked: {approvals['by_state'].get('revoked', 0)}",
        "",
        "## Deliveries",
        "",
        f"- Dispatched: **{dispatches['total']}**",
        f"- Accepted: {dispatches['by_state'].get('accepted', 0)} "
        f"({_pct(dispatches['accepted_rate'])} of resolved)",
        f"- Failed: {dispatches['by_state'].get('failed', 0)}",
        f"- Waiting for reconciliation: {dispatches['needs_reconciliation']}",
        f"- By kind: {_kv(dispatches['by_kind'])}",
        "",
        "## Routine",
        "",
        f"- Scheduled runs: {summary['routine']['entries']}",
        f"- By angle: {_kv(summary['routine']['by_angle'])}",
        "",
        "## Ledger",
        "",
        f"- Entries: {summary['ledger']['entries']} - {summary['ledger']['message']}",
        "",
        f"_{summary['note']}_",
        "",
    ]
    return "\n".join(lines)


def _pct(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{round(value * 100)}%"


def _kv(counts: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"
