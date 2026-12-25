"""RC1 regressions: the approval boundary is enforced at runtime.

Each test maps to a finding from the source review:

  A01 approval helper formatted a card but enforced nothing
  A02 low-level publishing methods trusted their caller
  A03 --approved accepted an assertion with no approval record behind it
  A04 approval was not bound to the exact account, content and schedule
  A05 scheduling history was written only after the provider succeeded
  A06 a crash after provider acceptance could lose the delivery evidence
  A07 the scheduler had no durable deduplication
  A08 a missing provider id fell back to serialised response text
  A09 concurrent log writes had no transactional protection
  A10 raw provider responses were printed without redaction
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib import approval_store  # noqa: E402
from lib.approval_store import (  # noqa: E402
    ApprovalRequired,
    DuplicateDispatch,
    action_for,
    action_hash,
    begin_dispatch,
    complete_dispatch,
    list_dispatches,
    reconcile,
    request_approval,
    revoke_approval,
    verify_ledger,
)
from lib.redact import extract_provider_id, redact  # noqa: E402

PUBLORA_ENV = {"PUBLORA_API_KEY": "test-key", "LINKEDIN_PLATFORM_ID": "linkedin-test"}


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class StoreCase(unittest.TestCase):
    """Every test gets its own approval database."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = Path(self._tmp.name) / "approvals.db"
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(self.db)}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def approve(self, action, **kwargs):
        return request_approval(action, **kwargs)["approval_id"]

    def env(self):
        return {**PUBLORA_ENV, "LINKEDIN_MANAGER_APPROVAL_DB": str(self.db)}

    def post_action(self, text="Approved text.", account="linkedin-test", **extra):
        return action_for("post", text=text, account=account, **extra)


class PublishRequiresApproval(StoreCase):
    """A01/A02: nothing reaches the provider without a usable approval."""

    def publish(self, **kwargs):
        from lib import backend_selector

        client = mock.Mock()
        client.create_post.return_value = {"postGroupId": "pg-1"}
        with mock.patch.dict(os.environ, self.env(), clear=True), \
             mock.patch("lib.publora_client.PubloraClient", return_value=client):
            result = backend_selector.publish("post", "Approved text.", "https://www.linkedin.com/feed/", **kwargs)
        return result, client

    def test_publish_without_an_approval_id_sends_nothing(self):
        with self.assertRaises(ApprovalRequired) as caught:
            self.publish()
        self.assertIn("approval", str(caught.exception).lower())
        self.assertEqual(list_dispatches(), [])

    def test_unknown_approval_id_is_refused(self):
        with self.assertRaises(ApprovalRequired):
            self.publish(approval_id="apr_does_not_exist")

    def test_a_valid_approval_publishes_once(self):
        action = self.post_action()
        approval_id = self.approve(action)
        result, client = self.publish(approval_id=approval_id)
        self.assertEqual(client.create_post.call_count, 1)
        self.assertEqual(result["postGroupId"], "pg-1")
        self.assertEqual(result["receipt"]["provider_id"], "pg-1")
        self.assertEqual(result["receipt"]["approval_id"], approval_id)
        self.assertEqual([d["state"] for d in list_dispatches()], ["accepted"])

    def test_the_same_approval_cannot_be_used_twice(self):
        approval_id = self.approve(self.post_action())
        self.publish(approval_id=approval_id)
        with self.assertRaises(ApprovalRequired) as caught:
            self.publish(approval_id=approval_id)
        self.assertIn("consumed", str(caught.exception))

    def test_client_write_without_authorization_is_refused(self):
        from lib.publora_client import PubloraClient

        client = PubloraClient.__new__(PubloraClient)
        client.timeout = 30
        client._session = mock.Mock()
        with self.assertRaises(ApprovalRequired):
            client.create_post(content="Approved text.", platforms=["linkedin-test"])
        with self.assertRaises(ApprovalRequired):
            client.create_comment(post_urn="urn:li:activity:1", message="hi", platform_id="linkedin-test")
        with self.assertRaises(ApprovalRequired):
            client.create_reaction(post_urn="urn:li:activity:1", platform_id="linkedin-test")
        with self.assertRaises(ApprovalRequired):
            client.create_reshare(parent="urn:li:share:1", platform_id="linkedin-test")
        self.assertEqual(client._session.post.call_count, 0)

    def test_client_refuses_a_payload_the_approval_does_not_cover(self):
        from lib.publora_client import PubloraClient

        action = self.post_action()
        auth = begin_dispatch(self.approve(action), action)
        client = PubloraClient.__new__(PubloraClient)
        client.timeout = 30
        client._session = mock.Mock()
        client._session.post.return_value = mock.Mock(status_code=201, json=lambda: {"postGroupId": "pg"})
        with self.assertRaises(ApprovalRequired):
            client.create_post(content="A different text.", platforms=["linkedin-test"], authorization=auth)
        self.assertEqual(client._session.post.call_count, 0)
        client.create_post(content="Approved text.", platforms=["linkedin-test"], authorization=auth)
        self.assertEqual(client._session.post.call_count, 1)


class ApprovalIsBoundToThePayload(StoreCase):
    """A04: the approval covers one exact account, text and schedule."""

    def test_edited_text_does_not_match(self):
        approval_id = self.approve(self.post_action("Original text."))
        with self.assertRaises(ApprovalRequired) as caught:
            begin_dispatch(approval_id, self.post_action("Edited text."))
        self.assertIn("does not match", str(caught.exception))

    def test_a_different_schedule_does_not_match(self):
        approval_id = self.approve(self.post_action(scheduled_time="2026-12-26T04:30:00Z"))
        with self.assertRaises(ApprovalRequired):
            begin_dispatch(approval_id, self.post_action(scheduled_time="2026-12-27T04:30:00Z"))

    def test_a_different_account_does_not_match(self):
        approval_id = self.approve(self.post_action(account="linkedin-test"))
        with self.assertRaises(ApprovalRequired):
            begin_dispatch(approval_id, self.post_action(account="linkedin-other"))

    def test_a_different_reaction_does_not_match(self):
        approved = action_for("comment", text="Nice post", account="linkedin-test",
                              post_urn="urn:li:activity:1", reaction_type="LIKE",
                              reaction_target="urn:li:activity:1")
        approval_id = self.approve(approved)
        other = action_for("comment", text="Nice post", account="linkedin-test",
                           post_urn="urn:li:activity:1", reaction_type="INTEREST",
                           reaction_target="urn:li:activity:1")
        with self.assertRaises(ApprovalRequired):
            begin_dispatch(approval_id, other)

    def test_an_expired_approval_is_refused(self):
        approval_id = self.approve(self.post_action(), ttl_seconds=-1)
        with self.assertRaises(ApprovalRequired) as caught:
            begin_dispatch(approval_id, self.post_action())
        self.assertIn("expired", str(caught.exception))

    def test_a_revoked_approval_is_refused(self):
        approval_id = self.approve(self.post_action())
        self.assertTrue(revoke_approval(approval_id))
        with self.assertRaises(ApprovalRequired):
            begin_dispatch(approval_id, self.post_action())

    def test_hash_is_stable_and_key_order_independent(self):
        one = action_for("post", text="x", account="linkedin-test", scheduled_time="2026-12-26T04:30:00Z")
        two = action_for("post", scheduled_time="2026-12-26T04:30:00Z", account="linkedin-test", text="x")
        self.assertEqual(action_hash(one), action_hash(two))
        self.assertEqual(len(action_hash(one)), 64)


class DurableDispatch(StoreCase):
    """A05/A06/A07: write-ahead evidence, crash recovery, no duplicates."""

    def test_dispatch_row_exists_before_the_provider_is_called(self):
        from lib import backend_selector

        action = self.post_action()
        seen = {}

        def create_post(**kwargs):
            seen["dispatches"] = list_dispatches()
            return {"postGroupId": "pg-1"}

        client = mock.Mock()
        client.create_post.side_effect = create_post
        with mock.patch.dict(os.environ, self.env(), clear=True), \
             mock.patch("lib.publora_client.PubloraClient", return_value=client):
            backend_selector.publish("post", "Approved text.", "https://www.linkedin.com/feed/",
                                     approval_id=self.approve(action))
        self.assertEqual(len(seen["dispatches"]), 1)
        self.assertEqual(seen["dispatches"][0]["state"], "pending")

    def test_a_crash_after_the_call_leaves_a_recorded_failure(self):
        from lib import backend_selector

        action = self.post_action()
        client = mock.Mock()
        client.create_post.side_effect = RuntimeError("connection dropped")
        with mock.patch.dict(os.environ, self.env(), clear=True), \
             mock.patch("lib.publora_client.PubloraClient", return_value=client):
            with self.assertRaises(RuntimeError):
                backend_selector.publish("post", "Approved text.", "https://www.linkedin.com/feed/",
                                         approval_id=self.approve(action))
        dispatch = list_dispatches()[0]
        self.assertEqual(dispatch["state"], "failed")
        self.assertIn("connection dropped", dispatch["error"])

    def test_an_ambiguous_failure_is_unknown_and_blocks_a_resend(self):
        from lib import backend_selector
        from lib.publora_client import PubloraError

        action = self.post_action()
        client = mock.Mock()
        client.create_post.side_effect = PubloraError("HTTP 503: unavailable")
        with mock.patch.dict(os.environ, self.env(), clear=True), \
             mock.patch("lib.publora_client.PubloraClient", return_value=client):
            with self.assertRaises(PubloraError):
                backend_selector.publish("post", "Approved text.", "https://www.linkedin.com/feed/",
                                         approval_id=self.approve(action))
        self.assertEqual(list_dispatches()[0]["state"], "unknown")
        # A fresh approval for the same action is still refused until reconciled.
        client.create_post.side_effect = None
        client.create_post.return_value = {"postGroupId": "pg-2"}
        with mock.patch.dict(os.environ, self.env(), clear=True), \
             mock.patch("lib.publora_client.PubloraClient", return_value=client):
            with self.assertRaises(DuplicateDispatch):
                backend_selector.publish("post", "Approved text.", "https://www.linkedin.com/feed/",
                                         approval_id=self.approve(action))
        self.assertEqual(client.create_post.call_count, 1)

    def test_the_same_action_is_never_dispatched_twice(self):
        action = self.post_action()
        first = begin_dispatch(self.approve(action), action)
        complete_dispatch(first, provider_id="pg-1", response={"postGroupId": "pg-1"})
        with self.assertRaises(DuplicateDispatch):
            begin_dispatch(self.approve(action), action)

    def test_an_in_flight_dispatch_blocks_a_second_one(self):
        action = self.post_action()
        begin_dispatch(self.approve(action), action)
        with self.assertRaises(DuplicateDispatch):
            begin_dispatch(self.approve(action), action)

    def test_a_dead_worker_is_recovered_as_unknown_not_retried(self):
        action = self.post_action()
        begin_dispatch(self.approve(action), action, owner="worker-a", lease_seconds=-1)
        report = reconcile()
        self.assertEqual(len(report["orphaned_dispatches"]), 1)
        self.assertEqual(list_dispatches()[0]["state"], "unknown")

    def test_a_worker_that_lost_its_lease_cannot_complete(self):
        action = self.post_action()
        auth = begin_dispatch(self.approve(action), action, owner="worker-a")
        reconcile()  # lease is still live: nothing changes
        from lib.approval_store import LeaseLost, DispatchAuthorization

        stale = DispatchAuthorization(
            dispatch_id=auth.dispatch_id, approval_id=auth.approval_id,
            action_hash=auth.action_hash, action=auth.action, lease_owner="worker-b",
        )
        with self.assertRaises(LeaseLost):
            complete_dispatch(stale, provider_id="pg-1")
        complete_dispatch(auth, provider_id="pg-1")
        self.assertEqual(list_dispatches()[0]["state"], "accepted")


class ProviderIdAndRedaction(unittest.TestCase):
    """A08/A10: verified delivery ids, redacted responses."""

    def test_missing_id_is_none_not_serialised_response(self):
        self.assertIsNone(extract_provider_id("post", {"success": True, "message": "queued"}))
        self.assertIsNone(extract_provider_id("post", {"postGroupId": {"nested": 1}}))
        self.assertIsNone(extract_provider_id("post", None))
        self.assertEqual(extract_provider_id("post", {"postGroupId": "pg-123"}), "pg-123")
        self.assertEqual(extract_provider_id("comment", {"comment": {"id": "c-9"}}), "c-9")
        self.assertEqual(extract_provider_id("reshare", {"result": {"reshare": {"id": "urn:li:share:9"}}}),
                         "urn:li:share:9")

    def test_credentials_are_redacted(self):
        payload = {"postGroupId": "pg-1", "apiKey": "sk_live_example123456",
                   "headers": {"authorization": "Bearer abcdefghijklmnop"}, "note": "x" * 500}
        cleaned = redact(payload)
        blob = json.dumps(cleaned)
        self.assertNotIn("sk_live_example123456", blob)
        self.assertNotIn("abcdefghijklmnop", blob)
        self.assertEqual(cleaned["postGroupId"], "pg-1")
        self.assertIn("truncated", cleaned["note"])

    def test_token_shaped_string_inside_content_is_redacted(self):
        self.assertNotIn("ghp_example123456", json.dumps(redact({"text": "use ghp_example123456 now"})))

    def test_a_stored_response_never_keeps_a_secret(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.dict(os.environ, {"LINKEDIN_MANAGER_APPROVAL_DB": str(Path(directory) / "a.db")}):
                action = action_for("post", text="t", account="linkedin-test")
                auth = begin_dispatch(request_approval(action)["approval_id"], action)
                complete_dispatch(auth, provider_id="pg-1",
                                  response={"postGroupId": "pg-1", "apiKey": "sk_live_example123456"})
                stored = list_dispatches()[0]["response_json"]
                self.assertNotIn("sk_live_example123456", stored)


class LedgerIntegrity(StoreCase):
    """The hash chain is tamper-evident and independently verifiable."""

    def build_ledger(self):
        action = self.post_action()
        auth = begin_dispatch(self.approve(action), action)
        complete_dispatch(auth, provider_id="pg-1", response={"postGroupId": "pg-1"})
        return auth

    def test_chain_verifies(self):
        self.build_ledger()
        result = verify_ledger()
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["entries"], 3)

    def test_editing_an_entry_breaks_the_chain(self):
        self.build_ledger()
        import sqlite3

        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE ledger SET detail_json = replace(detail_json, 'pg-1', 'pg-9') WHERE event = 'dispatch.accepted'")
        conn.commit()
        conn.close()
        result = verify_ledger()
        self.assertFalse(result["ok"])
        self.assertIsNotNone(result["first_bad_seq"])

    def test_deleting_an_entry_breaks_the_chain(self):
        self.build_ledger()
        import sqlite3

        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM ledger WHERE seq = 2")
        conn.commit()
        conn.close()
        self.assertFalse(verify_ledger()["ok"])

    def test_standalone_verifier_agrees_with_the_library(self):
        self.build_ledger()
        script_path = ROOT / "scripts" / "verify_ledger.py"
        ok = subprocess.run([sys.executable, str(script_path), "--db", str(self.db), "--json"],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertTrue(json.loads(ok.stdout)["ok"])

        import sqlite3

        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE ledger SET event = 'tampered' WHERE seq = 1")
        conn.commit()
        conn.close()
        bad = subprocess.run([sys.executable, str(script_path), "--db", str(self.db)],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("TAMPERED", bad.stdout)
        self.assertFalse(verify_ledger()["ok"])

    def test_receipt_ties_a_dispatch_to_the_ledger(self):
        auth = self.build_ledger()
        receipt = approval_store.build_receipt(auth.dispatch_id)
        self.assertEqual(receipt["provider_id"], "pg-1")
        self.assertEqual(receipt["action_hash"], auth.action_hash)
        self.assertIsNotNone(receipt["ledger_hash"])
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "verify_ledger.py"), "--db", str(self.db),
             "--receipt", auth.dispatch_id, "--json"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(json.loads(result.stdout)["receipt"]["ledger_link_ok"])

    def test_receipt_signature_round_trip(self):
        try:
            from lib import receipts
        except Exception:  # pragma: no cover
            self.skipTest("receipts module unavailable")
        auth = self.build_ledger()
        receipt = receipts.receipt_for(auth.dispatch_id)
        if receipt["signature_alg"] != "ed25519":
            self.skipTest("cryptography not installed: receipts are hash-chain only")
        self.assertTrue(receipts.verify_receipt(receipt))
        forged = dict(receipt, provider_id="pg-forged")
        self.assertFalse(receipts.verify_receipt(forged))


class Concurrency(StoreCase):
    """A09: concurrent writers are serialised by the database, not by luck."""

    def test_only_one_of_many_workers_wins_a_race_for_one_action(self):
        action = self.post_action()
        approvals = [self.approve(action) for _ in range(6)]
        outcomes = []
        lock = threading.Lock()

        def worker(approval_id):
            try:
                begin_dispatch(approval_id, action)
                outcome = "dispatched"
            except (DuplicateDispatch, ApprovalRequired) as exc:
                outcome = type(exc).__name__
            with lock:
                outcomes.append(outcome)

        threads = [threading.Thread(target=worker, args=(a,)) for a in approvals]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("dispatched"), 1)
        self.assertEqual(len(list_dispatches()), 1)
        self.assertTrue(verify_ledger()["ok"])

    def test_concurrent_ledger_writes_keep_the_chain_intact(self):
        action = self.post_action()
        errors = []

        def worker():
            try:
                request_approval(action)
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        result = verify_ledger()
        self.assertTrue(result["ok"])
        self.assertEqual(result["entries"], 12)


class ApprovalCli(StoreCase):
    """The human CLI writes a record only after the exact hash is typed."""

    def run_cli(self, *argv, stdin=""):
        tool = script("approve")
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=[stdin] if stdin else EOFError), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = tool.main(list(argv))
        return code, out.getvalue()

    def draft(self, text="Approved text."):
        path = Path(self._tmp.name) / "draft.txt"
        path.write_text(text)
        return str(path)

    def test_wrong_confirmation_creates_nothing(self):
        code, _ = self.run_cli("request", "--kind", "post", "--file", self.draft(), stdin="wrong")
        self.assertEqual(code, 1)
        self.assertEqual(approval_store.list_approvals(), [])

    def test_no_input_creates_nothing(self):
        code, _ = self.run_cli("request", "--kind", "post", "--file", self.draft())
        self.assertEqual(code, 2)
        self.assertEqual(approval_store.list_approvals(), [])

    def test_typing_the_hash_creates_a_usable_approval(self):
        action = action_for("post", text="Approved text.", account="linkedin-test")
        code, out = self.run_cli("request", "--kind", "post", "--file", self.draft(),
                                 "--account", "linkedin-test", stdin=action_hash(action)[:8])
        self.assertEqual(code, 0, out)
        approvals = approval_store.list_approvals()
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0]["action_hash"], action_hash(action))
        self.assertIn(approvals[0]["approval_id"], out)
        begin_dispatch(approvals[0]["approval_id"], action)  # the record is usable


class ScheduleCliApproval(StoreCase):
    """A03: --approved alone is refused; a real record is accepted once."""

    @classmethod
    def setUpClass(cls):
        cls.tool = script("schedule_post")

    def run_schedule(self, *flags, answer=None):
        with tempfile.TemporaryDirectory() as directory:
            draft = Path(directory) / "draft.txt"
            draft.write_text("The audit passed. The signed evidence is ready for review.")
            argv = ["schedule_post.py", "--file", str(draft), *flags]
            response = {"postGroupId": "test-id",
                        "receipt": {"dispatch_id": "dsp_test", "provider_id": "test-id",
                                    "ledger_seq": 1, "ledger_hash": "h"}}
            out = io.StringIO()
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch.dict(os.environ, {"LINKEDIN_PLATFORM_ID": "linkedin-test"}, clear=False), \
                 mock.patch("lib.active_backend", return_value="publora"), \
                 mock.patch("lib.publish", return_value=response) as publish, \
                 mock.patch("builtins.input", side_effect=EOFError if answer is None else [answer]), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = self.tool.main()
            return code, publish, out.getvalue()

    def test_approved_flag_alone_is_refused(self):
        code, publish, _ = self.run_schedule("--approved")
        self.assertEqual(code, 2)
        publish.assert_not_called()

    def test_interactive_yes_creates_an_approval_record_and_uses_it(self):
        code, publish, _ = self.run_schedule(answer="yes")
        self.assertEqual(code, 0)
        self.assertEqual(publish.call_count, 1)
        approval_id = publish.call_args.kwargs["approval_id"]
        record = approval_store.get_approval(approval_id)
        self.assertIsNotNone(record)
        self.assertEqual(record["state"], "pending")
        self.assertEqual(record["kind"], "post")
        self.assertEqual(record["account"], "linkedin-test")

    def test_a_passed_approval_id_is_forwarded(self):
        action = action_for("post", text="The audit passed. The signed evidence is ready for review.",
                            account="linkedin-test")
        approval_id = self.approve(action)
        code, publish, _ = self.run_schedule("--approval-id", approval_id)
        self.assertEqual(code, 0)
        self.assertEqual(publish.call_args.kwargs["approval_id"], approval_id)

    def test_an_approval_error_is_reported_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            draft = Path(directory) / "draft.txt"
            draft.write_text("The audit passed. The signed evidence is ready for review.")
            err = io.StringIO()
            with mock.patch.object(sys, "argv", ["schedule_post.py", "--file", str(draft),
                                                 "--approval-id", "apr_missing"]), \
                 mock.patch.dict(os.environ, {"LINKEDIN_PLATFORM_ID": "linkedin-test"}, clear=False), \
                 mock.patch("lib.active_backend", return_value="publora"), \
                 mock.patch("lib.publish", side_effect=ApprovalRequired("unknown approval id")), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = self.tool.main()
        self.assertEqual(code, 2)
        self.assertIn("refused", err.getvalue())


if __name__ == "__main__":
    unittest.main()
