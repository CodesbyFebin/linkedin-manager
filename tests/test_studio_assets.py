"""RC3: the Studio PWA's data export and its browser-side ledger verification."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402

STUDIO = ROOT / "studio"


class ExportTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(Path(self._tmp.name) / "a.db")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def seed(self):
        action = approval_store.action_for("post", text="Studio demo post.", account="linkedin-demo")
        auth = approval_store.begin_dispatch(approval_store.request_approval(action)["approval_id"], action)
        approval_store.complete_dispatch(auth, provider_id="pg-1", response={"postGroupId": "pg-1"})
        pending = approval_store.action_for("post", text="Awaiting approval.", account="linkedin-demo")
        approval_store.request_approval(pending)
        return auth

    def test_export_contains_everything_the_dashboard_reads(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("export_studio", ROOT / "scripts" / "export_studio.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["export_studio"] = module
        spec.loader.exec_module(module)

        self.seed()
        target = Path(self._tmp.name) / "data.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(module.main(["--out", str(target)]), 0)
        data = json.loads(target.read_text())
        self.assertEqual(data["export_version"], 1)
        self.assertEqual(len(data["approvals"]), 2)
        self.assertEqual(data["dispatches"][0]["state"], "accepted")
        self.assertEqual(data["dispatches"][0]["provider_id"], "pg-1")
        self.assertGreaterEqual(len(data["ledger"]), 3)
        self.assertEqual(data["approvals"][0]["action"]["text"], "Studio demo post.")
        self.assertEqual(oct(target.stat().st_mode)[-3:], "600")


class StudioAssets(unittest.TestCase):
    def test_shell_files_exist_and_are_wired(self):
        html = (STUDIO / "index.html").read_text()
        for needle in ('src="app.js"', 'rel="manifest"', 'name="viewport"', "aria-live"):
            self.assertIn(needle, html)
        manifest = json.loads((STUDIO / "manifest.webmanifest").read_text())
        self.assertEqual(manifest["display"], "standalone")
        sw = (STUDIO / "sw.js").read_text()
        self.assertIn("caches.open", sw)
        self.assertIn("data.json", sw)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_app_js_verifies_a_real_ledger_and_encrypts_drafts(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "a.db"
            with mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(db)}):
                action = approval_store.action_for("post", text="Verify me.", account="linkedin-demo")
                auth = approval_store.begin_dispatch(approval_store.request_approval(action)["approval_id"], action)
                approval_store.complete_dispatch(auth, provider_id="pg-1", response={"postGroupId": "pg-1"})
                ledger = [
                    {k: row[k] for k in ("seq", "ts", "event", "detail_json", "prev_hash", "entry_hash")}
                    for row in approval_store.ledger_entries()
                ]
            ledger_file = Path(directory) / "ledger.json"
            ledger_file.write_text(json.dumps(ledger))

            script = f"""
const studio = require({json.dumps(str(STUDIO / "app.js"))});
const fs = require("fs");
(async () => {{
  const ledger = JSON.parse(fs.readFileSync({json.dumps(str(ledger_file))}, "utf8"));
  const good = await studio.verifyLedger(ledger);
  const tampered = ledger.map((r) => ({{ ...r }}));
  const target = tampered.findIndex((r) => r.event === "dispatch.accepted");
  tampered[target].detail_json = tampered[target].detail_json.replace("pg-1", "pg-9");
  const bad = await studio.verifyLedger(tampered);
  const drafts = [{{ id: "d1", title: "T", body: "hello" }}];
  const blob = await studio.encryptDrafts(drafts, "correct horse");
  const back = await studio.decryptDrafts(blob, "correct horse");
  const plain = await studio.encryptDrafts(drafts, "");
  const plainBack = await studio.decryptDrafts(plain, "");
  const totals = studio.summarise({{ approvals: [{{state: "pending"}}], dispatches: [{{state: "accepted"}}], ledger: ledger }});
  console.log(JSON.stringify({{ good, bad, blobAlg: blob.alg, roundTrip: back[0].body, plainRoundTrip: plainBack[0].body, totals }}));
}})().catch((err) => {{ console.error(err); process.exit(1); }});
"""
            proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            result = json.loads(proc.stdout)
            self.assertTrue(result["good"]["ok"])
            self.assertFalse(result["bad"]["ok"])
            self.assertIsNotNone(result["bad"]["first_bad_seq"])
            self.assertEqual(result["blobAlg"], "AES-GCM")
            self.assertEqual(result["roundTrip"], "hello")
            self.assertEqual(result["plainRoundTrip"], "hello")
            self.assertEqual(result["totals"]["pendingApprovals"], 1)
            self.assertEqual(result["totals"]["accepted"], 1)


if __name__ == "__main__":
    unittest.main()
