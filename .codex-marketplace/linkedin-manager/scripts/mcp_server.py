#!/usr/bin/env python3
"""MCP server: the approval store, the ledger and the publishing gate as tools.

Two transports, both standard library only:

  python3 scripts/mcp_server.py            # STDIO (what Claude Code / Codex launch)
  python3 scripts/mcp_server.py --http 127.0.0.1:8765   # Streamable HTTP (POST /mcp)

Tools are read-mostly on purpose. The one tool that writes to LinkedIn,
`publish`, needs an `approval_id` created by a human with `scripts/approve.py`
and refuses without one - the server cannot mint an approval, only report the
action hash for a person to confirm. No tool runs a shell command.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402

SERVER_NAME = "linkedin-manager"
SERVER_VERSION = "2.0.0-rc1"
PROTOCOL_VERSION = "2024-11-05"

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "ledger_verify": {
        "description": "Recompute the approval ledger hash chain and report whether it is intact.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "approvals_list": {
        "description": "List approval records, optionally filtered by state.",
        "inputSchema": {
            "type": "object",
            "properties": {"state": {"type": "string",
                                     "enum": ["pending", "consumed", "expired", "revoked"]}},
            "additionalProperties": False,
        },
    },
    "dispatch_status": {
        "description": "Show one dispatch and its receipt, or list dispatches by state.",
        "inputSchema": {
            "type": "object",
            "properties": {"dispatch_id": {"type": "string"}, "state": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    "approval_prepare": {
        "description": ("Compute the action hash for a draft and return the exact scripts/approve.py "
                        "command a human must run. It does NOT create an approval: only a person at "
                        "a terminal can."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["post", "comment", "reply", "reshare"]},
                "text": {"type": "string"},
                "account": {"type": "string"},
                "scheduled_time": {"type": "string"},
                "post_urn": {"type": "string"},
                "parent_comment": {"type": "string"},
                "reaction_type": {"type": "string"},
                "parent": {"type": "string"},
                "visibility": {"type": "string"},
            },
            "required": ["kind", "text"],
            "additionalProperties": False,
        },
    },
    "publish": {
        "description": ("Send an approved draft through the active backend. Requires approval_id "
                        "from scripts/approve.py; refuses without one, and refuses to send the "
                        "same exact action twice."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["post", "comment", "reply", "reshare"]},
                "text": {"type": "string"},
                "target_url": {"type": "string"},
                "approval_id": {"type": "string"},
                "platform_id": {"type": "string"},
                "post_urn": {"type": "string"},
                "parent_comment": {"type": "string"},
                "reaction_type": {"type": "string"},
                "parent": {"type": "string"},
                "visibility": {"type": "string"},
                "scheduled_time": {"type": "string"},
                "media_urls": {"type": "array", "items": {"type": "string"}},
                "platforms": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["kind", "text", "target_url", "approval_id"],
            "additionalProperties": False,
        },
    },
    "draft_gate": {
        "description": "Run the pre-publish gate (length, hook, filler, em dashes, secrets, links) on a draft.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "format": {"type": "string", "default": "post"},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    "github_evidence": {
        "description": "Collect measured GitHub evidence for a repository (counts from API responses).",
        "inputSchema": {
            "type": "object",
            "properties": {"repo": {"type": "string"}, "days": {"type": "integer", "default": 30}},
            "required": ["repo"],
            "additionalProperties": False,
        },
    },
    "reconcile_list": {
        "description": "List dispatches whose provider outcome is unknown and needs reconciliation.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "weekly_report": {
        "description": "Publishing report for the last N days from the local approval store.",
        "inputSchema": {
            "type": "object",
            "properties": {"days": {"type": "integer", "default": 7}},
            "additionalProperties": False,
        },
    },
}


class ToolError(Exception):
    pass


def _args(arguments: Optional[dict], allowed: set[str]) -> dict:
    arguments = arguments or {}
    unknown = set(arguments) - allowed
    if unknown:
        raise ToolError(f"unknown argument(s): {', '.join(sorted(unknown))}")
    return arguments


def tool_ledger_verify(arguments: Optional[dict]) -> str:
    _args(arguments, set())
    return json.dumps(approval_store.verify_ledger(), indent=2)


def tool_approvals_list(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"state"})
    rows = approval_store.list_approvals(args.get("state"))
    return json.dumps([
        {k: row[k] for k in ("approval_id", "state", "kind", "account", "created_at", "expires_at",
                             "action_hash")}
        for row in rows
    ], indent=2)


def tool_dispatch_status(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"dispatch_id", "state"})
    if args.get("dispatch_id"):
        row = approval_store.get_dispatch(args["dispatch_id"])
        if row is None:
            raise ToolError(f"unknown dispatch {args['dispatch_id']}")
        return json.dumps(approval_store.build_receipt(args["dispatch_id"]), indent=2)
    rows = approval_store.list_dispatches(args.get("state"))
    return json.dumps([
        {k: row[k] for k in ("dispatch_id", "state", "provider_id", "created_at", "error")}
        for row in rows
    ], indent=2)


def tool_approval_prepare(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"kind", "text", "account", "scheduled_time", "post_urn",
                             "parent_comment", "reaction_type", "parent", "visibility"})
    kind = args.get("kind")
    if kind not in ("post", "comment", "reply", "reshare"):
        raise ToolError("kind must be post, comment, reply or reshare")
    text = args.get("text") or ""
    account = args.get("account") or "unresolved"
    reaction = args.get("reaction_type")
    reaction_target = (args.get("parent_comment") or args.get("post_urn")) if reaction else None
    action = approval_store.action_for(
        kind, text=text, account=account, scheduled_time=args.get("scheduled_time"),
        post_urn=args.get("post_urn"), parent_comment=args.get("parent_comment"),
        reaction_type=reaction.upper() if reaction else None,
        reaction_target=reaction_target, parent=args.get("parent"),
        visibility=(args.get("visibility") or ("PUBLIC" if kind == "reshare" else None)),
    )
    digest = approval_store.action_hash(action)
    return json.dumps({
        "action_hash": digest,
        "confirm_prefix": digest[:8],
        "how_to_approve": ("A human must run this at their own terminal and type the 8 characters "
                           "shown: python3 scripts/approve.py request --kind <kind> --file <draft.txt> "
                           f"--account {account}"),
        "note": "No approval was created. The server cannot approve on a human's behalf.",
    }, indent=2)


def tool_publish(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"kind", "text", "target_url", "approval_id", "platform_id", "post_urn",
                             "parent_comment", "reaction_type", "parent", "visibility",
                             "scheduled_time", "media_urls", "platforms"})
    from lib import publish as lib_publish

    kind = args.get("kind")
    if kind not in ("post", "comment", "reply", "reshare"):
        raise ToolError("kind must be post, comment, reply or reshare")
    if not args.get("approval_id"):
        raise ToolError("approval_id is required: a human creates one with scripts/approve.py")
    record = approval_store.get_approval(args["approval_id"])
    if record is None:
        raise ToolError(f"refused: unknown approval id {args['approval_id']!r}")
    if record["state"] != "pending":
        raise ToolError(f"refused: approval {args['approval_id']} is {record['state']}, not pending")
    kwargs = {k: v for k, v in args.items() if k not in ("kind", "text", "target_url")}
    try:
        result = lib_publish(kind, args.get("text") or "", args.get("target_url") or "", **kwargs)
    except approval_store.ApprovalError as exc:
        raise ToolError(f"refused: {exc}") from exc
    return json.dumps(result, indent=2, default=str)


def tool_draft_gate(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"text", "format"})
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "approval_gate.py"), "--format",
         args.get("format") or "post", "-"],
        input=args.get("text") or "", capture_output=True, text=True, timeout=60,
    )
    return proc.stdout.strip() or proc.stderr.strip()


def tool_github_evidence(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"repo", "days"})
    from lib import github_evidence

    evidence = github_evidence.collect(args.get("repo") or "", since_days=int(args.get("days") or 30))
    return json.dumps({"facts": github_evidence.facts(evidence), "sources": evidence["sources"]}, indent=2)


def tool_reconcile_list(arguments: Optional[dict]) -> str:
    _args(arguments, set())
    rows = approval_store.list_dispatches("unknown")
    return json.dumps([{k: r[k] for k in ("dispatch_id", "approval_id", "created_at", "error")}
                       for r in rows], indent=2)


def tool_weekly_report(arguments: Optional[dict]) -> str:
    args = _args(arguments, {"days"})
    from lib import analytics

    return analytics.weekly_report_markdown(analytics.summarise(days=int(args.get("days") or 7)))


TOOLS: dict[str, Callable[[Optional[dict]], str]] = {
    "ledger_verify": tool_ledger_verify,
    "approvals_list": tool_approvals_list,
    "dispatch_status": tool_dispatch_status,
    "approval_prepare": tool_approval_prepare,
    "publish": tool_publish,
    "draft_gate": tool_draft_gate,
    "github_evidence": tool_github_evidence,
    "reconcile_list": tool_reconcile_list,
    "weekly_report": tool_weekly_report,
}


def _text_result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle(message: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Handle one JSON-RPC message. Returns None for notifications."""
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") or {}

    if method == "notifications/initialized" or (request_id is None and method and method.startswith("notifications/")):
        return None

    if method == "initialize":
        result: dict[str, Any] = {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id,
                "result": {"tools": [{"name": name, **schema} for name, schema in TOOL_SCHEMAS.items()]}}

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        handler = TOOLS.get(name)
        if handler is None:
            return {"jsonrpc": "2.0", "id": request_id,
                    "result": _text_result(f"unknown tool: {name}", is_error=True)}
        try:
            return {"jsonrpc": "2.0", "id": request_id,
                    "result": _text_result(handler(arguments))}
        except (ToolError, ValueError, KeyError) as exc:
            return {"jsonrpc": "2.0", "id": request_id, "result": _text_result(str(exc), is_error=True)}
        except Exception as exc:  # a failing tool must not kill the server
            return {"jsonrpc": "2.0", "id": request_id,
                    "result": _text_result(f"{type(exc).__name__}: {exc}", is_error=True)}

    if method in ("resources/list", "prompts/list"):
        return {"jsonrpc": "2.0", "id": request_id, "result": {method.split("/")[0]: []}}

    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32601, "message": f"method not found: {method}"}}


def serve_stdio(stdin=None, stdout=None) -> int:
    """Newline-delimited JSON-RPC on stdin/stdout (the MCP stdio transport)."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32700, "message": "parse error"}}) + "\n")
            stdout.flush()
            continue
        response = handle(message)
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()
    return 0


def make_http_handler():
    class Handler(BaseHTTPRequestHandler):
        server_version = f"{SERVER_NAME}/{SERVER_VERSION}"

        def log_message(self, *args):  # keep stdout clean for the stdio transport
            return

        def _send(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send({"name": SERVER_NAME, "version": SERVER_VERSION,
                        "transport": "http", "endpoint": "/mcp",
                        "tools": sorted(TOOLS)})

        def do_POST(self):
            if self.path.rstrip("/") not in ("/mcp", ""):
                self._send({"error": "POST /mcp"}, status=404)
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                message = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send({"jsonrpc": "2.0", "id": None,
                            "error": {"code": -32700, "message": "parse error"}}, status=400)
                return
            response = handle(message)
            if response is None:
                self._send({}, status=202)
            else:
                self._send(response)

    return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LinkedIn Manager MCP server")
    parser.add_argument("--http", help="serve Streamable HTTP on host:port instead of stdio")
    args = parser.parse_args(argv)
    if args.http:
        host, _, port = args.http.partition(":")
        server = ThreadingHTTPServer((host or "127.0.0.1", int(port or 8765)), make_http_handler())
        print(f"listening on http://{host or '127.0.0.1'}:{port or 8765}/mcp", file=sys.stderr)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    return serve_stdio()


if __name__ == "__main__":
    sys.exit(main())
