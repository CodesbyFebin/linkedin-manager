"""RC2 + RC6: reconciliation, schedule validation, analytics and the weekly report."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import analytics, approval_store  # noqa: E402
from lib.approval_store import (  # noqa: E402
    ApprovalError,
    action_for,
    begin_dispatch,
    complete_dispatch,
    fail_dispatch,
    list_dispatches,
    normalize_schedule,
    reconcile,
    request_approval,
    resolve_dispatch,
    verify_ledger,
)


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class StoreCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(Path(self._tmp.name) / "a.db")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, text="Approved text."):
        return action_for("post", text=text, account="linkedin-test")

    def approve(self, action):
        return request_approval(action)["approval_id"]


class Reconciliation(StoreCase):
    def test_unknown_dispatch_can_be_resolved_accepted(self):
        action = self.post()
        auth = begin_dispatch(self.approve(action), action, lease_seconds=-1)
        reconcile()
        self.assertEqual(list_dispatches()[0]["state"], "unknown")
        result = resolve_dispatch(auth.dispatch_id, outcome="accepted", provider_id="pg-7", note="seen in dashboard")
        self.assertEqual(result["state"], "accepted")
        self.assertEqual(list_dispatches()[0]["provider_id"], "pg-7")
        self.assertTrue(verify_ledger()["ok"])

    def test_resolving_as_failed_allows_a_new_approval_to_send(self):
        action = self.post()
        auth = begin_dispatch(self.approve(action), action, lease_seconds=-1)
        reconcile()
        resolve_dispatch(auth.dispatch_id, outcome="failed", note="not on LinkedIn")
        fresh = begin_dispatch(self.approve(action), action)
        complete_dispatch(fresh, provider_id="pg-8")
        self.assertEqual([d["state"] for d in list_dispatches()], ["failed", "accepted"])

    def test_only_unknown_dispatches_can_be_resolved(self):
        action = self.post()
        auth = begin_dispatch(self.approve(action), action)
        complete_dispatch(auth, provider_id="pg-1")
        with self.assertRaises(ApprovalError):
            resolve_dispatch(auth.dispatch_id, outcome="failed")
        with self.assertRaises(KeyError):
            resolve_dispatch("dsp_missing", outcome="failed")
        with self.assertRaises(ValueError):
            resolve_dispatch(auth.dispatch_id, outcome="maybe")

    def test_reconcile_cli_lists_and_resolves(self):
        tool = script("reconcile")
        action = self.post()
        auth = begin_dispatch(self.approve(action), action, lease_seconds=-1)
        reconcile()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(tool.main(["--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())[0]["dispatch_id"], auth.dispatch_id)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tool.main(["--dispatch", auth.dispatch_id, "--outcome", "accepted", "--provider-id", "pg-2"])
        self.assertEqual(code, 0)
        self.assertEqual(list_dispatches()[0]["state"], "accepted")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(tool.main(["--dispatch", auth.dispatch_id, "--outcome", "failed"]), 1)

    def test_a_failed_send_is_not_unknown(self):
        action = self.post()
        auth = begin_dispatch(self.approve(action), action)
        fail_dispatch(auth, error="HTTP 400: bad request", ambiguous=False)
        self.assertEqual(list_dispatches()[0]["state"], "failed")
        with self.assertRaises(ApprovalError):
            resolve_dispatch(auth.dispatch_id, outcome="accepted")


class ScheduleValidation(unittest.TestCase):
    def test_valid_future_schedule_passes(self):
        self.assertEqual(normalize_schedule("2099-01-01T00:00:00Z"), "2099-01-01T00:00:00Z")

    def test_none_passes_through(self):
        self.assertIsNone(normalize_schedule(None))

    def test_past_schedule_is_refused(self):
        with self.assertRaises(ValueError):
            normalize_schedule("2001-01-01T00:00:00Z")

    def test_timezone_less_schedule_is_refused(self):
        with self.assertRaises(ValueError):
            normalize_schedule("2099-01-01T00:00:00")

    def test_garbage_is_refused(self):
        with self.assertRaises(ValueError):
            normalize_schedule("next tuesday")


class Analytics(StoreCase):
    def seed(self):
        first = self.post("First approved post.")
        auth = begin_dispatch(self.approve(first), first)
        complete_dispatch(auth, provider_id="pg-1")
        second = self.post("Second post, unknown.")
        begin_dispatch(self.approve(second), second, lease_seconds=-1)
        reconcile()
        third = self.post("Third post, never sent.")
        request_approval(third)
        approval_store.log_routine(date="2026-12-25", angle="ledger", dispatch_id=auth.dispatch_id,
                                   post_id="pg-1", chars=20)

    def test_summary_counts_states(self):
        self.seed()
        summary = analytics.summarise(days=1)
        self.assertEqual(summary["approvals"]["created"], 3)
        self.assertEqual(summary["approvals"]["by_state"].get("consumed"), 2)
        self.assertEqual(summary["approvals"]["by_state"].get("pending"), 1)
        self.assertEqual(summary["dispatches"]["by_state"].get("accepted"), 1)
        self.assertEqual(summary["dispatches"]["needs_reconciliation"], 1)
        self.assertEqual(summary["routine"]["by_angle"], {"ledger": 1})
        self.assertTrue(summary["ledger"]["ok"])
        self.assertIn("not LinkedIn engagement", summary["note"])

    def test_window_excludes_old_rows(self):
        self.seed()
        summary = analytics.summarise(days=0)
        self.assertEqual(summary["approvals"]["created"], 3)
        with mock.patch.object(approval_store, "utcnow") as now:
            from datetime import datetime, timedelta, timezone

            now.return_value = datetime.now(timezone.utc) + timedelta(days=30)
            later = analytics.summarise(days=7)
        self.assertEqual(later["approvals"]["created"], 0)
        self.assertEqual(later["dispatches"]["total"], 0)

    def test_report_markdown_has_every_section(self):
        self.seed()
        text = analytics.weekly_report_markdown(analytics.summarise(days=7))
        for heading in ("## Approvals", "## Deliveries", "## Routine", "## Ledger"):
            self.assertIn(heading, text)
        self.assertIn("Waiting for reconciliation: 1", text)

    def test_weekly_report_cli_writes_a_file(self):
        self.seed()
        tool = script("weekly_report")
        target = Path(self._tmp.name) / "report.md"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(tool.main(["--days", "7", "--out", str(target)]), 0)
        self.assertIn("# Publishing report", target.read_text())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tool.main(["--json"])
        self.assertIn("dispatches", json.loads(out.getvalue()))


if __name__ == "__main__":
    unittest.main()
