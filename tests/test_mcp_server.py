"""RC5: the MCP server speaks JSON-RPC over stdio and HTTP, and cannot approve."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402

SERVER = ROOT / "scripts" / "mcp_server.py"


def rpc(request_id, method, params=None):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return json.dumps(message)


class McpStdio(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.env = {**os.environ, "LINKEDIN_MANAGER_APPROVAL_DB": str(Path(self._tmp.name) / "a.db")}
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": self.env["LINKEDIN_MANAGER_APPROVAL_DB"]})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_server(self, *messages):
        proc = subprocess.run(
            [sys.executable, str(SERVER)],
            input="\n".join(messages) + "\n",
            capture_output=True, text=True, timeout=60, env=self.env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def test_initialize_tools_list_and_a_call(self):
        responses = self.run_server(
            rpc(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "1"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            rpc(2, "tools/list"),
            rpc(3, "tools/call", {"name": "ledger_verify", "arguments": {}}),
        )
        self.assertEqual(len(responses), 3)  # the notification gets no reply
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "linkedin-manager")
        names = [tool["name"] for tool in responses[1]["result"]["tools"]]
        self.assertIn("publish", names)
        self.assertIn("approval_prepare", names)
        payload = json.loads(responses[2]["result"]["content"][0]["text"])
        self.assertTrue(payload["ok"])

    def test_the_server_cannot_create_an_approval(self):
        responses = self.run_server(
            rpc(1, "tools/call", {"name": "approval_prepare",
                                  "arguments": {"kind": "post", "text": "Hello", "account": "linkedin-x"}}),
        )
        payload = json.loads(responses[0]["result"]["content"][0]["text"])
        self.assertIn("confirm_prefix", payload)
        self.assertIn("No approval was created", payload["note"])
        self.assertEqual(approval_store.list_approvals(), [])

    def test_publish_without_an_approval_id_is_an_error_result(self):
        responses = self.run_server(
            rpc(1, "tools/call", {"name": "publish",
                                  "arguments": {"kind": "post", "text": "x", "target_url": "u",
                                                "approval_id": "apr_missing"}}),
        )
        result = responses[0]["result"]
        self.assertTrue(result["isError"])
        self.assertIn("approval", result["content"][0]["text"].lower())

    def test_unknown_tool_and_unknown_method_are_reported(self):
        responses = self.run_server(
            rpc(1, "tools/call", {"name": "rm_rf", "arguments": {}}),
            rpc(2, "tools/call", {"name": "ledger_verify", "arguments": {"shell": "ls"}}),
            rpc(3, "no/such/method"),
        )
        self.assertTrue(responses[0]["result"]["isError"])
        self.assertTrue(responses[1]["result"]["isError"])
        self.assertIn("unknown argument", responses[1]["result"]["content"][0]["text"])
        self.assertEqual(responses[2]["error"]["code"], -32601)

    def test_publish_with_a_real_approval_uses_the_store(self):
        action = approval_store.action_for("post", text="Hello", account="linkedin-x")
        approval_id = approval_store.request_approval(action)["approval_id"]
        responses = self.run_server(
            rpc(1, "tools/call", {"name": "publish",
                                  "arguments": {"kind": "post", "text": "Hello", "target_url": "u",
                                                "approval_id": approval_id}}),
        )
        # No Publora credentials in the test env: the manual tier formats the block and
        # does not consume the approval, which is the documented manual-tier behaviour.
        self.assertFalse(responses[0]["result"]["isError"])
        self.assertIn("manual", responses[0]["result"]["content"][0]["text"])

    def test_a_malformed_line_does_not_kill_the_server(self):
        responses = self.run_server("not json", rpc(2, "ping"))
        self.assertEqual(responses[0]["error"]["code"], -32700)
        self.assertEqual(responses[1]["result"], {})


class McpHttp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(Path(self._tmp.name) / "a.db")})
        patcher.start()
        self.addCleanup(patcher.stop)
        import importlib.util

        spec = importlib.util.spec_from_file_location("mcp_server", SERVER)
        module = importlib.util.module_from_spec(spec)
        sys.modules["mcp_server"] = module
        spec.loader.exec_module(module)
        from http.server import ThreadingHTTPServer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), module.make_http_handler())
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, body):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/mcp",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_http_transport_answers_tools_list(self):
        response = self.post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [tool["name"] for tool in response["result"]["tools"]]
        self.assertIn("weekly_report", names)

    def test_http_transport_runs_a_tool(self):
        response = self.post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                              "params": {"name": "weekly_report", "arguments": {"days": 7}}})
        self.assertFalse(response["result"]["isError"])
        self.assertIn("# Publishing report", response["result"]["content"][0]["text"])

    def test_get_returns_server_info_only(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=10) as response:
            info = json.loads(response.read().decode("utf-8"))
        self.assertEqual(info["name"], "linkedin-manager")
        self.assertIn("ledger_verify", info["tools"])


if __name__ == "__main__":
    unittest.main()
