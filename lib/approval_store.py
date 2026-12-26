"""Zero-trust approval store: single-use, payload-bound, expiring approvals.

Until now the approval "gate" was a formatting helper plus an instruction to
the agent: `render_approval_card()` printed a card and trusted the caller to
wait, and `publish()` sent whatever it was given. This module is the runtime
authorization boundary that replaces that convention.

How it works
------------
1. A human confirms one exact action through `scripts/approve.py` (or the
   interactive prompt in `scripts/schedule_post.py`). That writes an
   **approval** row bound by SHA-256 to the canonical action: kind, text,
   account, schedule, target. Approvals expire (15 minutes by default).
2. `publish()` calls `begin_dispatch()`, which in one transaction verifies the
   approval, refuses a duplicate of an action already in flight or delivered,
   **consumes** the approval (single use), and writes a **dispatch** row
   *before* the provider is called. A crash after provider acceptance
   therefore still leaves evidence locally.
3. `complete_dispatch()` marks the dispatch accepted under a lease fence: a
   worker that lost its lease cannot overwrite a newer worker's result.
   `fail_dispatch()` records a failure, and an ambiguous one (timeout, 5xx,
   lost lease) as `unknown` - never as "retry me".
4. Every state change appends to a hash-chained **ledger**. `verify_ledger()`
   and the standalone `scripts/verify_ledger.py` recompute the chain, so any
   edit, deletion or reorder of history is detectable without trusting this
   process.

State lives in `testing/approvals.db` (gitignored). Override the file with
`LINKEDIN_MANAGER_APPROVAL_DB`, or its directory with
`LINKEDIN_MANAGER_STATE_DIR`.

Scope of the guarantee
----------------------
This stops accidental, unapproved and prompt-injected publishing. It is not a
defence against a host that is already fully compromised: anything that can
run arbitrary commands as the user can also answer the confirmation prompt.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from .redact import redact

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_TTL_SECONDS = 900          # an approval is good for 15 minutes
DEFAULT_LEASE_SECONDS = 120        # a worker may hold a dispatch for 2 minutes
GENESIS_HASH = "0" * 64
ACTION_VERSION = 1

#: Fields that make up a canonical action. Anything a provider request carries
#: that changes what gets sent belongs here; `target_url` does not, because it
#: is only ever shown to the human and never reaches the provider.
ACTION_FIELDS = (
    "text",
    "account",
    "scheduled_time",
    "media_urls",
    "platforms",
    "post_urn",
    "parent_comment",
    "reaction_type",
    "reaction_target",
    "parent",
    "visibility",
)

#: Dispatch states. `pending` = written ahead of the provider call and not yet
#: resolved; `unknown` = the provider may or may not have accepted it.
IN_FLIGHT_STATES = ("pending",)
DELIVERED_STATES = ("accepted",)
BLOCKING_STATES = ("pending", "accepted", "unknown")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ApprovalError(RuntimeError):
    """Base class for every refusal from the approval boundary."""


class ApprovalRequired(ApprovalError):
    """No usable approval: missing, unknown, expired, used, or a mismatch."""


class DuplicateDispatch(ApprovalError):
    """This exact action is already in flight, delivered, or unresolved."""


class LeaseLost(ApprovalError):
    """A worker tried to finish a dispatch whose lease it no longer holds."""


# ---------------------------------------------------------------------------
# Time and canonical actions
# ---------------------------------------------------------------------------


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _platform_id(entry: Any) -> str:
    """Normalise a platform entry the way PubloraClient.create_post does."""
    if isinstance(entry, str):
        return entry
    if isinstance(entry, Mapping):
        return str(entry.get("platformId") or entry.get("platform") or "")
    return str(entry)


def action_for(kind: str, **fields: Any) -> dict[str, Any]:
    """Build the canonical action a provider request stands for.

    Two calls describing the same request must produce the same dict, because
    the approval is bound to its SHA-256. Absent fields are omitted rather
    than set to null, so "no scheduled_time" and "scheduled_time=None" hash
    alike.
    """
    unknown = set(fields) - set(ACTION_FIELDS)
    if unknown:
        raise ValueError(f"unknown action field(s): {', '.join(sorted(unknown))}")
    action: dict[str, Any] = {"v": ACTION_VERSION, "kind": kind}
    for name in ACTION_FIELDS:
        value = fields.get(name)
        if name == "account":
            action["account"] = str(value or "unresolved")
            continue
        if value is None:
            continue
        if name == "platforms":
            value = [_platform_id(entry) for entry in value]
        elif name == "media_urls":
            value = [str(url) for url in value]
        action[name] = value
    if kind == "post" and "platforms" not in action:
        action["platforms"] = [action["account"]]
    return action


def action_hash(action: Mapping[str, Any]) -> str:
    """SHA-256 over the canonical JSON form of an action."""
    blob = json.dumps(action, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def normalize_schedule(value: Optional[str]) -> Optional[str]:
    """Validate an ISO 8601 scheduled time before it is bound into an action.

    A schedule without a timezone is ambiguous (the host's zone is not the
    user's), and a schedule in the past is a surprise publish. Both are
    refused here rather than discovered on the provider side.
    """
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"scheduled_time is not ISO 8601: {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError("scheduled_time must carry a timezone offset (use Z for UTC)")
    if parsed <= utcnow():
        raise ValueError(f"scheduled_time {value} is in the past")
    return str(value)


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


def db_path() -> Path:
    override = os.getenv("LINKEDIN_MANAGER_APPROVAL_DB")
    if override:
        return Path(override)
    state_dir = os.getenv("LINKEDIN_MANAGER_STATE_DIR")
    base = Path(state_dir) if state_dir else ROOT / "testing"
    return base / "approvals.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals (
  approval_id   TEXT PRIMARY KEY,
  action_hash   TEXT NOT NULL,
  action_json   TEXT NOT NULL,
  kind          TEXT NOT NULL,
  account       TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  created_by    TEXT NOT NULL,
  expires_at    TEXT NOT NULL,
  state         TEXT NOT NULL DEFAULT 'pending',
  consumed_at   TEXT,
  dispatch_id   TEXT
);
CREATE TABLE IF NOT EXISTS dispatches (
  dispatch_id       TEXT PRIMARY KEY,
  approval_id       TEXT NOT NULL,
  action_hash       TEXT NOT NULL,
  action_json       TEXT NOT NULL,
  state             TEXT NOT NULL,
  lease_owner       TEXT NOT NULL,
  lease_expires_at  TEXT NOT NULL,
  attempts          INTEGER NOT NULL DEFAULT 1,
  provider_id       TEXT,
  response_json     TEXT,
  error             TEXT,
  ledger_seq        INTEGER,
  ledger_hash       TEXT,
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dispatches_action_hash ON dispatches(action_hash);
CREATE TABLE IF NOT EXISTS ledger (
  seq         INTEGER PRIMARY KEY AUTOINCREMENT,
  ts          TEXT NOT NULL,
  event       TEXT NOT NULL,
  detail_json TEXT NOT NULL,
  prev_hash   TEXT NOT NULL,
  entry_hash  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routine_log (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  ts          TEXT NOT NULL,
  date        TEXT NOT NULL,
  angle       TEXT,
  sources_json TEXT,
  dispatch_id TEXT,
  post_id     TEXT,
  chars       INTEGER
);
"""


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    """Open the store with WAL, a busy timeout and autocommit transactions."""
    target = Path(path) if path is not None else db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.executescript(_SCHEMA)
    return conn


def _begin(conn: sqlite3.Connection) -> None:
    """Start a write transaction, retrying briefly while another writer holds it."""
    deadline = utcnow() + timedelta(seconds=10)
    while True:
        try:
            conn.execute("BEGIN IMMEDIATE")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or utcnow() > deadline:
                raise
            continue


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass


def _ledger_append(conn: sqlite3.Connection, event: str, detail: Mapping[str, Any]) -> tuple[int, str]:
    """Append one hash-chained ledger entry; returns (seq, entry_hash)."""
    row = conn.execute("SELECT entry_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
    prev = row["entry_hash"] if row else GENESIS_HASH
    ts = _iso(utcnow())
    detail_json = json.dumps(redact(dict(detail)), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    entry_hash = hashlib.sha256(
        f"{prev}|{ts}|{event}|{detail_json}".encode("utf-8")
    ).hexdigest()
    cur = conn.execute(
        "INSERT INTO ledger (ts, event, detail_json, prev_hash, entry_hash) VALUES (?,?,?,?,?)",
        (ts, event, detail_json, prev, entry_hash),
    )
    return int(cur.lastrowid), entry_hash


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------


def request_approval(
    action: Mapping[str, Any],
    *,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    created_by: str = "human",
    conn: Optional[sqlite3.Connection] = None,
) -> dict[str, Any]:
    """Record a human's approval of one exact action. Returns the record.

    Only `scripts/approve.py` and the interactive scheduler prompt should call
    this, and only after a human confirmed the rendered payload. Nothing here
    checks that a human really typed it; the confirmation step is the gate.
    """
    own = conn is None
    conn = conn or connect()
    digest = action_hash(action)
    now = utcnow()
    approval_id = "apr_" + secrets.token_hex(8)
    expires = now + timedelta(seconds=int(ttl_seconds))
    try:
        _begin(conn)
        conn.execute(
            "INSERT INTO approvals (approval_id, action_hash, action_json, kind, account,"
            " created_at, created_by, expires_at, state) VALUES (?,?,?,?,?,?,?,?,'pending')",
            (
                approval_id,
                digest,
                json.dumps(action, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
                str(action.get("kind", "")),
                str(action.get("account", "unresolved")),
                _iso(now),
                created_by,
                _iso(expires),
            ),
        )
        _ledger_append(conn, "approval.created", {
            "approval_id": approval_id,
            "action_hash": digest,
            "kind": action.get("kind"),
            "account": action.get("account"),
            "expires_at": _iso(expires),
            "created_by": created_by,
        })
        conn.execute("COMMIT")
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()
    return {
        "approval_id": approval_id,
        "action_hash": digest,
        "expires_at": _iso(expires),
        "state": "pending",
    }


def get_approval(approval_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[dict[str, Any]]:
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def list_approvals(state: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> list[dict[str, Any]]:
    own = conn is None
    conn = conn or connect()
    try:
        if state:
            rows = conn.execute("SELECT * FROM approvals WHERE state = ? ORDER BY created_at", (state,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM approvals ORDER BY created_at").fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def revoke_approval(approval_id: str, conn: Optional[sqlite3.Connection] = None) -> bool:
    """Withdraw an unused approval. Returns False if it was not pending."""
    own = conn is None
    conn = conn or connect()
    try:
        _begin(conn)
        cur = conn.execute(
            "UPDATE approvals SET state = 'revoked' WHERE approval_id = ? AND state = 'pending'",
            (approval_id,),
        )
        if cur.rowcount == 1:
            _ledger_append(conn, "approval.revoked", {"approval_id": approval_id})
        conn.execute("COMMIT")
        return cur.rowcount == 1
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()


def _approval_rejection(
    row: Optional[sqlite3.Row], approval_id: Optional[str], digest: str, now: datetime
) -> Optional[str]:
    """Why this approval cannot authorise this action, or None if it can."""
    if not approval_id:
        return ("no approval id given: create one with `python3 scripts/approve.py request ...` "
                "after the user approves the exact draft")
    if row is None:
        return f"unknown approval id {approval_id!r}"
    if row["state"] != "pending":
        return f"approval {approval_id} is {row['state']}, not pending (approvals are single-use)"
    if _parse(row["expires_at"]) <= now:
        return f"approval {approval_id} expired at {row['expires_at']}"
    if row["action_hash"] != digest:
        return (f"action does not match the approved payload: approved sha256 {row['action_hash'][:16]}..., "
                f"this action sha256 {digest[:16]}...")
    return None


# ---------------------------------------------------------------------------
# Dispatches
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DispatchAuthorization:
    """Proof that one specific action may be sent to a provider, once.

    Handed to the HTTP client by `publish()`. The client checks the fields it
    is about to send against `action` before it makes the call, so a client
    method cannot be pointed at a payload nobody approved.
    """

    dispatch_id: str
    approval_id: str
    action_hash: str
    action: Mapping[str, Any]
    lease_owner: str

    def permits(self, **fields: Any) -> bool:
        """True when every field this call will send equals the approved one."""
        for name, value in fields.items():
            approved = self.action.get(name)
            if value is None:
                if approved is not None:
                    return False
            elif approved != value:
                return False
        return True

    def require(self, **fields: Any) -> None:
        if not self.permits(**fields):
            raise ApprovalRequired(
                f"dispatch {self.dispatch_id}: this request does not match the approved action"
            )

    def authorizes_reaction(self, *, reaction_type: str, target: str) -> bool:
        approved_target = self.action.get("reaction_target") or self.action.get("post_urn")
        return self.action.get("reaction_type") == reaction_type and approved_target == target


def begin_dispatch(
    approval_id: Optional[str],
    action: Mapping[str, Any],
    *,
    owner: Optional[str] = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    conn: Optional[sqlite3.Connection] = None,
) -> DispatchAuthorization:
    """Verify, consume and record: the one call that opens a dispatch.

    Raises `ApprovalRequired` (no usable approval) or `DuplicateDispatch`
    (this exact action is already in flight, delivered, or unresolved).
    """
    own = conn is None
    conn = conn or connect()
    digest = action_hash(action)
    now = utcnow()
    owner = owner or f"pid{os.getpid()}-{secrets.token_hex(4)}"
    dispatch_id = "dsp_" + secrets.token_hex(8)
    try:
        _begin(conn)
        row = conn.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
        reason = _approval_rejection(row, approval_id, digest, now)
        if reason:
            if row is not None and row["state"] == "pending" and _parse(row["expires_at"]) <= now:
                conn.execute("UPDATE approvals SET state = 'expired' WHERE approval_id = ? AND state = 'pending'",
                             (approval_id,))
                _ledger_append(conn, "approval.expired", {"approval_id": approval_id})
            conn.execute("COMMIT")
            raise ApprovalRequired(reason)

        duplicate = conn.execute(
            "SELECT dispatch_id, state FROM dispatches WHERE action_hash = ? AND state IN (%s) ORDER BY created_at"
            % ",".join("?" * len(BLOCKING_STATES)),
            (digest, *BLOCKING_STATES),
        ).fetchone()
        if duplicate is not None:
            conn.execute("ROLLBACK")
            raise DuplicateDispatch(
                f"this exact action was already dispatched as {duplicate['dispatch_id']} "
                f"(state {duplicate['state']}); reconcile that dispatch instead of sending it again"
            )

        cur = conn.execute(
            "UPDATE approvals SET state = 'consumed', consumed_at = ?, dispatch_id = ?"
            " WHERE approval_id = ? AND state = 'pending'",
            (_iso(now), dispatch_id, approval_id),
        )
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            raise ApprovalRequired(f"approval {approval_id} was consumed concurrently")

        conn.execute(
            "INSERT INTO dispatches (dispatch_id, approval_id, action_hash, action_json, state,"
            " lease_owner, lease_expires_at, attempts, created_at, updated_at)"
            " VALUES (?,?,?,?,'pending',?,?,1,?,?)",
            (
                dispatch_id,
                approval_id,
                digest,
                json.dumps(action, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
                owner,
                _iso(now + timedelta(seconds=int(lease_seconds))),
                _iso(now),
                _iso(now),
            ),
        )
        _ledger_append(conn, "dispatch.started", {
            "dispatch_id": dispatch_id,
            "approval_id": approval_id,
            "action_hash": digest,
            "kind": action.get("kind"),
            "account": action.get("account"),
            "lease_owner": owner,
        })
        conn.execute("COMMIT")
    except (ApprovalRequired, DuplicateDispatch):
        raise
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()

    return DispatchAuthorization(
        dispatch_id=dispatch_id,
        approval_id=str(approval_id),
        action_hash=digest,
        action=dict(action),
        lease_owner=owner,
    )


def _fenced_update(conn: sqlite3.Connection, auth: DispatchAuthorization, sql: str, params: tuple) -> None:
    cur = conn.execute(sql + " WHERE dispatch_id = ? AND lease_owner = ? AND state = 'pending'",
                       (*params, auth.dispatch_id, auth.lease_owner))
    if cur.rowcount != 1:
        raise LeaseLost(
            f"dispatch {auth.dispatch_id} is no longer leased to {auth.lease_owner}; "
            "another worker owns it, or it was already resolved"
        )


def complete_dispatch(
    auth: DispatchAuthorization,
    *,
    provider_id: Optional[str] = None,
    response: Any = None,
    conn: Optional[sqlite3.Connection] = None,
) -> dict[str, Any]:
    """Mark a dispatch delivered. Fenced by lease, so only the current owner wins."""
    own = conn is None
    conn = conn or connect()
    try:
        _begin(conn)
        _fenced_update(
            conn, auth,
            "UPDATE dispatches SET state = 'accepted', provider_id = ?, response_json = ?, updated_at = ?",
            (provider_id, json.dumps(redact(response), ensure_ascii=False), _iso(utcnow())),
        )
        seq, entry_hash = _ledger_append(conn, "dispatch.accepted", {
            "dispatch_id": auth.dispatch_id,
            "approval_id": auth.approval_id,
            "action_hash": auth.action_hash,
            "provider_id": provider_id,
        })
        conn.execute("UPDATE dispatches SET ledger_seq = ?, ledger_hash = ? WHERE dispatch_id = ?",
                     (seq, entry_hash, auth.dispatch_id))
        conn.execute("COMMIT")
    except LeaseLost:
        _rollback(conn)
        raise
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()
    return {"dispatch_id": auth.dispatch_id, "provider_id": provider_id,
            "ledger_seq": seq, "ledger_hash": entry_hash, "state": "accepted"}


def fail_dispatch(
    auth: DispatchAuthorization,
    *,
    error: str = "",
    ambiguous: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> dict[str, Any]:
    """Record a failed dispatch.

    `ambiguous=True` means the provider may have accepted the request (a
    timeout, a 5xx, a dropped connection). That is recorded as `unknown`, not
    `failed`: the action stays blocked from resending until someone
    reconciles it against the provider.
    """
    state = "unknown" if ambiguous else "failed"
    own = conn is None
    conn = conn or connect()
    try:
        _begin(conn)
        _fenced_update(
            conn, auth,
            "UPDATE dispatches SET state = ?, error = ?, updated_at = ?",
            (state, str(error)[:500], _iso(utcnow())),
        )
        _ledger_append(conn, f"dispatch.{state}", {
            "dispatch_id": auth.dispatch_id,
            "approval_id": auth.approval_id,
            "error": str(error)[:500],
        })
        conn.execute("COMMIT")
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()
    return {"dispatch_id": auth.dispatch_id, "state": state}


def get_dispatch(dispatch_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[dict[str, Any]]:
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM dispatches WHERE dispatch_id = ?", (dispatch_id,)).fetchone()
        return dict(row) if row else None
    finally:
        if own:
            conn.close()


def list_dispatches(state: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> list[dict[str, Any]]:
    own = conn is None
    conn = conn or connect()
    try:
        if state:
            rows = conn.execute("SELECT * FROM dispatches WHERE state = ? ORDER BY created_at", (state,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM dispatches ORDER BY created_at").fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def reconcile(conn: Optional[sqlite3.Connection] = None) -> dict[str, Any]:
    """Housekeeping for anything a crash or a lost worker left behind.

    * pending approvals past their expiry become `expired`;
    * pending dispatches whose lease ran out become `unknown` - the worker is
      gone and the provider may already have the content, so this is never
      turned into a retry.

    Returns what it changed. Run it before a new dispatch, or from
    `scripts/approve.py reconcile`.
    """
    own = conn is None
    conn = conn or connect()
    now = utcnow()
    report: dict[str, Any] = {"expired_approvals": 0, "orphaned_dispatches": [], "unknown_dispatches": []}
    try:
        _begin(conn)
        cur = conn.execute(
            "UPDATE approvals SET state = 'expired' WHERE state = 'pending' AND expires_at <= ?",
            (_iso(now),),
        )
        report["expired_approvals"] = cur.rowcount

        rows = conn.execute(
            "SELECT dispatch_id, lease_owner FROM dispatches WHERE state = 'pending' AND lease_expires_at <= ?",
            (_iso(now),),
        ).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE dispatches SET state = 'unknown', error = ?, updated_at = ?"
                " WHERE dispatch_id = ? AND state = 'pending'",
                ("lease expired before the outcome was recorded", _iso(now), row["dispatch_id"]),
            )
            _ledger_append(conn, "dispatch.unknown", {
                "dispatch_id": row["dispatch_id"],
                "reason": "lease expired before the outcome was recorded",
            })
            report["orphaned_dispatches"].append(row["dispatch_id"])
        report["unknown_dispatches"] = [
            row["dispatch_id"]
            for row in conn.execute("SELECT dispatch_id FROM dispatches WHERE state = 'unknown'").fetchall()
        ]
        conn.execute("COMMIT")
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()
    return report


# ---------------------------------------------------------------------------
# Ledger and receipts
# ---------------------------------------------------------------------------


def _entry_hash(prev: str, ts: str, event: str, detail_json: str) -> str:
    return hashlib.sha256(f"{prev}|{ts}|{event}|{detail_json}".encode("utf-8")).hexdigest()


def verify_ledger(conn: Optional[sqlite3.Connection] = None) -> dict[str, Any]:
    """Recompute the hash chain. Any edit, deletion or reorder breaks it."""
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT seq, ts, event, detail_json, prev_hash, entry_hash FROM ledger ORDER BY seq").fetchall()
    finally:
        if own:
            conn.close()
    prev = GENESIS_HASH
    for row in rows:
        expected = _entry_hash(prev, row["ts"], row["event"], row["detail_json"])
        if row["prev_hash"] != prev or row["entry_hash"] != expected:
            return {
                "ok": False,
                "entries": len(rows),
                "first_bad_seq": row["seq"],
                "message": f"ledger entry {row['seq']} does not match the hash chain",
            }
        prev = row["entry_hash"]
    return {"ok": True, "entries": len(rows), "first_bad_seq": None,
            "head": prev, "message": "ledger intact"}


def build_receipt(dispatch_id: str, conn: Optional[sqlite3.Connection] = None) -> dict[str, Any]:
    """A portable receipt for one delivery: what was approved, what was sent,
    what the provider called it, and the ledger position that ties it down."""
    own = conn is None
    conn = conn or connect()
    try:
        row = conn.execute("SELECT * FROM dispatches WHERE dispatch_id = ?", (dispatch_id,)).fetchone()
    finally:
        if own:
            conn.close()
    if row is None:
        raise KeyError(f"unknown dispatch {dispatch_id!r}")
    action = json.loads(row["action_json"])
    return {
        "receipt_version": 1,
        "dispatch_id": row["dispatch_id"],
        "approval_id": row["approval_id"],
        "action_hash": row["action_hash"],
        "kind": action.get("kind"),
        "account": action.get("account"),
        "state": row["state"],
        "provider_id": row["provider_id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "ledger_seq": row["ledger_seq"],
        "ledger_hash": row["ledger_hash"],
    }


def log_event(event: str, detail: Mapping[str, Any]) -> int:
    """Append one ledger entry for an event with no state change (a cancel,
    an export, a reconciliation note). Returns the ledger sequence number."""
    conn = connect()
    try:
        _begin(conn)
        seq, _ = _ledger_append(conn, event, detail)
        conn.execute("COMMIT")
        return seq
    except BaseException:
        _rollback(conn)
        raise
    finally:
        conn.close()


def ledger_entries(limit: Optional[int] = None, conn: Optional[sqlite3.Connection] = None) -> list[dict[str, Any]]:
    """Ledger entries in order, newest last. `limit` keeps the last N."""
    own = conn is None
    conn = conn or connect()
    try:
        if limit:
            rows = conn.execute(
                "SELECT * FROM ledger ORDER BY seq DESC LIMIT ?", (int(limit),)
            ).fetchall()[::-1]
        else:
            rows = conn.execute("SELECT * FROM ledger ORDER BY seq").fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def resolve_dispatch(
    dispatch_id: str,
    *,
    outcome: str,
    provider_id: Optional[str] = None,
    note: str = "",
    conn: Optional[sqlite3.Connection] = None,
) -> dict[str, Any]:
    """Close an `unknown` dispatch with a decision made against the provider.

    `unknown` means the request may or may not have landed. Nothing in the
    bundle can tell which; a person checking the account can. They record the
    answer here, and it is written to the ledger so the dispatch cannot be
    re-opened into a silent resend.

    outcome: "accepted" (it is live / queued on the provider) or "failed"
    (it is not there, so a new approval may send it again).
    """
    if outcome not in ("accepted", "failed"):
        raise ValueError("outcome must be 'accepted' or 'failed'")
    own = conn is None
    conn = conn or connect()
    now = _iso(utcnow())
    try:
        _begin(conn)
        row = conn.execute("SELECT state, provider_id FROM dispatches WHERE dispatch_id = ?",
                           (dispatch_id,)).fetchone()
        if row is None:
            conn.execute("ROLLBACK")
            raise KeyError(f"unknown dispatch {dispatch_id!r}")
        if row["state"] != "unknown":
            conn.execute("ROLLBACK")
            raise ApprovalError(
                f"dispatch {dispatch_id} is {row['state']}, not unknown: nothing to reconcile"
            )
        conn.execute(
            "UPDATE dispatches SET state = ?, provider_id = COALESCE(?, provider_id), error = ?, updated_at = ?"
            " WHERE dispatch_id = ? AND state = 'unknown'",
            (outcome, provider_id, note[:500] or None, now, dispatch_id),
        )
        _ledger_append(conn, "dispatch.reconciled", {
            "dispatch_id": dispatch_id,
            "outcome": outcome,
            "provider_id": provider_id or row["provider_id"],
            "note": note,
        })
        conn.execute("COMMIT")
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()
    return {"dispatch_id": dispatch_id, "state": outcome, "provider_id": provider_id}


# ---------------------------------------------------------------------------
# Routine log (replaces the append-after-success JSONL file)
# ---------------------------------------------------------------------------


def log_routine(
    *,
    date: str,
    angle: str = "",
    sources: Optional[list[str]] = None,
    dispatch_id: Optional[str] = None,
    post_id: Optional[str] = None,
    chars: int = 0,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    own = conn is None
    conn = conn or connect()
    try:
        _begin(conn)
        cur = conn.execute(
            "INSERT INTO routine_log (ts, date, angle, sources_json, dispatch_id, post_id, chars)"
            " VALUES (?,?,?,?,?,?,?)",
            (_iso(utcnow()), date, angle, json.dumps(sources or [], ensure_ascii=False),
             dispatch_id, post_id, int(chars)),
        )
        _ledger_append(conn, "routine.logged", {
            "date": date, "angle": angle, "dispatch_id": dispatch_id, "post_id": post_id, "chars": int(chars),
        })
        conn.execute("COMMIT")
        return int(cur.lastrowid)
    except BaseException:
        _rollback(conn)
        raise
    finally:
        if own:
            conn.close()


def routine_entries(conn: Optional[sqlite3.Connection] = None) -> list[dict[str, Any]]:
    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute("SELECT * FROM routine_log ORDER BY id").fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()
