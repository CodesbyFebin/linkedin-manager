"""RC3 browser check: the Studio dashboard renders from a seeded store.

Runs headless Chromium when one is installed and skips otherwise, so the
suite stays green on a machine without a browser. It loads the real page over
http from `scripts/studio_server.py`'s handler, with a real export behind it.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402

BROWSER = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")


@unittest.skipUnless(BROWSER, "no Chromium binary on this machine")
class StudioInBrowser(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(Path(self._tmp.name) / "a.db")})
        patcher.start()
        self.addCleanup(patcher.stop)

        action = approval_store.action_for("post", text="Browser check post.", account="linkedin-demo")
        auth = approval_store.begin_dispatch(approval_store.request_approval(action)["approval_id"], action)
        approval_store.complete_dispatch(auth, provider_id="pg-browser", response={"postGroupId": "pg-browser"})
        pending = approval_store.action_for("post", text="Waiting for a human.", account="linkedin-demo")
        approval_store.request_approval(pending)

        import importlib.util

        spec = importlib.util.spec_from_file_location("export_studio", ROOT / "scripts" / "export_studio.py")
        exporter = importlib.util.module_from_spec(spec)
        sys.modules["export_studio"] = exporter
        spec.loader.exec_module(exporter)

        # Serve a copy of studio/ with the fresh export in it, so nothing in the
        # working tree is written by the test.
        self.site = Path(self._tmp.name) / "studio"
        shutil.copytree(ROOT / "studio", self.site)
        with mock.patch("builtins.print"):
            exporter.main(["--out", str(self.site / "data.json")])

        spec2 = importlib.util.spec_from_file_location("studio_server", ROOT / "scripts" / "studio_server.py")
        server_module = importlib.util.module_from_spec(spec2)
        sys.modules["studio_server"] = server_module
        spec2.loader.exec_module(server_module)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(server_module.StudioHandler, directory=str(self.site)))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_dashboard_renders_approvals_dispatches_and_ledger_status(self):
        proc = subprocess.run(
            [BROWSER, "--headless=new", "--no-sandbox", "--disable-gpu",
             "--virtual-time-budget=5000", "--dump-dom", f"http://127.0.0.1:{self.port}/index.html"],
            capture_output=True, text=True, timeout=180,
        )
        dom = proc.stdout
        self.assertIn("LinkedIn Manager Studio", dom)
        self.assertIn("Ledger intact", dom)
        self.assertIn("Waiting for a human.", dom)
        self.assertIn("pg-browser", dom)
        self.assertIn('id="stat-pending">1<', dom)

    def test_a_tampered_export_is_reported_as_broken(self):
        data_path = self.site / "data.json"
        data = json.loads(data_path.read_text())
        for row in data["ledger"]:
            if row["event"] == "dispatch.accepted":
                row["detail_json"] = row["detail_json"].replace("pg-browser", "pg-tampered")
        data_path.write_text(json.dumps(data))

        proc = subprocess.run(
            [BROWSER, "--headless=new", "--no-sandbox", "--disable-gpu",
             "--virtual-time-budget=5000", "--dump-dom", f"http://127.0.0.1:{self.port}/index.html"],
            capture_output=True, text=True, timeout=180,
        )
        self.assertIn("LEDGER BROKEN", proc.stdout)


if __name__ == "__main__":
    unittest.main()
