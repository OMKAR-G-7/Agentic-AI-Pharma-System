from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from app.database import db
from app.services import recovery_service as recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(directory) / "recovery.db"))
        self.enterContext(patch.object(recovery, "RECOVERY_MAX_ATTEMPTS", 3))
        db.init_db()

    def open_outage(self):
        with patch.object(recovery, "time", return_value=100):
            recovery.report_ollama_unavailable()
            recovery.report_ollama_unavailable()
        self.assertTrue(recovery.ollama_circuit_open())
        self.assertEqual(recovery.recovery_overview()["counts"], {"PENDING": 1})

    @staticmethod
    def outage():
        raise httpx.ConnectError("sensitive value")

    def test_backoff_and_recovery_are_audited(self):
        self.open_outage()
        self.assertEqual(recovery.process_recovery_job(probe=self.outage, now=100), "RETRY_SCHEDULED")
        first = recovery.recovery_overview()["jobs"][0]
        self.assertGreaterEqual(first["next_attempt"], 105)
        self.assertLessEqual(first["next_attempt"], 107)
        self.assertIsNone(recovery.process_recovery_job(probe=self.outage, now=104))
        self.assertEqual(recovery.process_recovery_job(probe=lambda: None, now=108), "RECOVERED")
        self.assertFalse(recovery.ollama_circuit_open())
        self.assertEqual([event["event"] for event in recovery.job_history(first["job_id"])],
                         ["PENDING", "RUNNING", "RETRY_SCHEDULED", "RUNNING", "RECOVERED"])

    def test_attempts_and_non_retryable_authorization(self):
        self.open_outage()
        for now, expected in [(100, "RETRY_SCHEDULED"), (120, "RETRY_SCHEDULED"), (140, "MANUAL_REVIEW")]:
            self.assertEqual(recovery.process_recovery_job(probe=self.outage, now=now), expected)
        job = recovery.recovery_overview()["jobs"][0]
        self.assertFalse(recovery.update_job(job["job_id"], "retry"))
        self.assertTrue(recovery.update_job(job["job_id"], "acknowledge"))
        self.assertTrue(recovery.update_job(job["job_id"], "cancel"))
        self.open_outage_after_cancel()

    def open_outage_after_cancel(self):
        with patch.object(recovery, "time", return_value=100):
            recovery.report_ollama_unavailable()
        def denied():
            httpx.Response(401, request=httpx.Request("GET", "http://example.invalid")).raise_for_status()
        self.assertEqual(recovery.process_recovery_job(probe=denied, now=100), "MANUAL_REVIEW")
        job = recovery.recovery_overview()["jobs"][0]
        self.assertEqual(job["result"], "AUTHORIZATION_ERROR")
        self.assertEqual(job["attempts"], 1)
        self.assertFalse(recovery.update_job(job["job_id"], "retry"))

    def test_atomic_claim_and_restart_reclaims_stale_lease(self):
        self.open_outage()
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = [row for row in pool.map(recovery._claim, [100] * 4) if row]
        self.assertEqual(len(claims), 1)
        self.assertIsNone(recovery._claim(159))
        self.assertEqual(recovery.process_recovery_job(probe=lambda: None, now=161), "RECOVERED")
        self.assertEqual(recovery.recovery_overview()["jobs"][0]["attempts"], 2)

    @staticmethod
    def create_checkout(conn, status):
        customer_id = "RECOVERY_TEST_CUSTOMER"
        conn.execute("""
            INSERT INTO customers (customer_id, full_name, email, phone)
            VALUES (?, 'Recovery Test Customer', 'recovery@example.org', '')
        """, (customer_id,))
        cart_id = conn.execute("""
            INSERT INTO carts (customer_id, status) VALUES (?, 'CHECKED_OUT')
        """, (customer_id,)).lastrowid
        order_id = conn.execute("""
            INSERT INTO orders (cart_id, customer_id, order_status, total_amount)
            VALUES (?, ?, ?, 1)
        """, (cart_id, customer_id, status)).lastrowid
        return cart_id, order_id

    def test_native_failures_reported_without_replaying_external_operations(self):
        with closing(db.get_connection()) as conn, conn:
            cart_id, order_id = self.create_checkout(conn, "PAYMENT_INIT_FAILED")
            conn.execute("""
                INSERT INTO payment_reconciliation_holds (cart_id, order_id, reason)
                VALUES (?, ?, 'Test payment initialization failure')
            """, (cart_id, order_id))
        recovery.review_native_failures()
        recovery.review_native_failures()
        job, = recovery.recovery_overview()["jobs"]
        self.assertEqual(job["category"], "PAYMENT_RECONCILIATION_REQUIRED")
        self.assertEqual(job["operation_key"], f"PaymentReconciliation:{cart_id}")
        self.assertFalse(recovery.update_job(job["job_id"], "retry"))
        self.assertIsNone(recovery.process_recovery_job(probe=lambda: self.fail("External operation was attempted")))

    def test_uncertain_refund_is_visible_without_retry(self):
        with closing(db.get_connection()) as conn, conn:
            _, order_id = self.create_checkout(conn, "REFUND_PENDING")
            payment_id = conn.execute("""
                INSERT INTO payment_transactions
                    (order_id, razorpay_order_id, razorpay_payment_id, amount, payment_status)
                VALUES (?, 'order_test_uncertain', 'pay_test_uncertain', 100, 'SUCCESS')
            """, (order_id,)).lastrowid
            refund_id = conn.execute("""
                INSERT INTO refunds
                    (order_id, payment_record_id, razorpay_payment_id, amount, reason, refund_status)
                VALUES (?, ?, 'pay_test_uncertain', 100, 'Test refund', 'RECONCILIATION_REQUIRED')
            """, (order_id, payment_id)).lastrowid

        recovery.review_native_failures()
        recovery.review_native_failures()
        job, = recovery.recovery_overview()["jobs"]
        self.assertEqual(job["operation_key"], f"RefundWorker:{refund_id}")
        self.assertEqual(job["status"], "MANUAL_REVIEW")
        self.assertEqual(job["category"], "PAYMENT_RECONCILIATION_REQUIRED")
        self.assertFalse(recovery.update_job(job["job_id"], "retry"))
        self.assertIsNone(recovery.process_recovery_job(probe=lambda: self.fail("External operation was attempted")))

    def test_admin_routes_require_authentication_and_same_origin(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)
        self.addCleanup(client.close)
        self.assertEqual(client.get("/admin/api/recovery").status_code, 401)
        self.assertEqual(client.post("/admin/api/recovery/1/cancel", headers={
            "origin": "https://other.example.org"
        }).status_code, 403)
        self.assertEqual(client.post("/admin/api/recovery/1/cancel").status_code, 401)


if __name__ == "__main__":
    unittest.main()
