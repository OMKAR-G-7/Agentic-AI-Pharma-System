from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.database import db
from app.services import refund_service as refunds
from app.tests.test_utils import create_test_customer


class RefundExecutionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(directory) / "refunds.db"))
        db.init_db()
        customer_id = create_test_customer()

        with closing(db.get_connection()) as conn, conn:
            cart_id = conn.execute("""
                INSERT INTO carts (customer_id, status) VALUES (?, 'CHECKED_OUT')
            """, (customer_id,)).lastrowid
            self.order_id = conn.execute("""
                INSERT INTO orders (cart_id, customer_id, order_status, total_amount)
                VALUES (?, ?, 'PENDING_PRESCRIPTION_REVIEW', 5)
            """, (cart_id, customer_id)).lastrowid
            conn.execute("""
                INSERT INTO payment_transactions
                    (order_id, razorpay_order_id, razorpay_payment_id, amount, payment_status)
                VALUES (?, 'order_test_refund', 'pay_test_refund', 500, 'SUCCESS')
            """, (self.order_id,))
            queued = refunds.queue_refund(conn, self.order_id, "Synthetic pharmacist rejection")
            self.refund_id = queued["refund_id"]
            self.assertEqual(refunds.queue_refund(conn, self.order_id, "Duplicate request"), queued)

    def test_pending_refund_is_sent_once_and_reconciled_once(self):
        provider_refund = {
            "id": "rfnd_test_once",
            "payment_id": "pay_test_refund",
            "amount": 500,
            "currency": "INR",
            "status": "pending",
        }
        with patch.object(refunds.client.payment, "refund", return_value=provider_refund) as send:
            self.assertEqual(refunds.execute_refund(self.refund_id)["refund_status"], "INITIATED")
            self.assertEqual(refunds.execute_refund(self.refund_id)["refund_status"], "INITIATED")
        send.assert_called_once_with("pay_test_refund", {
            "amount": 500, "speed": "normal", "receipt": f"PA-REFUND-{self.refund_id}",
        })

        with patch.object(refunds.client.refund, "fetch", return_value={**provider_refund, "status": "processed"}) as fetch:
            self.assertEqual(refunds.reconcile_refund(self.refund_id)["refund_status"], "PROCESSED")
            self.assertEqual(refunds.reconcile_refund(self.refund_id)["refund_status"], "PROCESSED")
        fetch.assert_called_once_with("rfnd_test_once")

        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute("SELECT order_status FROM orders").fetchone()[0], "REFUNDED")
            self.assertEqual(conn.execute("SELECT payment_status FROM payment_transactions").fetchone()[0], "REFUNDED")
            notifications = conn.execute("SELECT event_type FROM notifications ORDER BY notification_id").fetchall()
            self.assertEqual([row[0] for row in notifications], ["REFUND_INITIATED", "REFUND_COMPLETED"])

    def test_uncertain_refund_remains_held_for_reconciliation(self):
        with patch.object(refunds.client.payment, "refund", side_effect=TimeoutError) as send:
            with self.assertRaises(TimeoutError):
                refunds.execute_refund(self.refund_id)
            result = refunds.execute_refund(self.refund_id)
        self.assertEqual(result["refund_status"], "RECONCILIATION_REQUIRED")
        send.assert_called_once()
        self.assertEqual(refunds.get_pending_refunds(), [])
        with patch.object(refunds.client.refund, "fetch") as fetch:
            with self.assertRaisesRegex(ValueError, "Manual reconciliation required"):
                refunds.reconcile_refund(self.refund_id)
        fetch.assert_not_called()

    def test_interrupted_refund_is_recovered_without_execution(self):
        with closing(db.get_connection()) as conn, conn:
            conn.execute("""
                UPDATE refunds SET refund_status = 'PROCESSING', updated_at = datetime('now', '-31 minutes')
                WHERE refund_id = ?
            """, (self.refund_id,))

        self.assertEqual(refunds.recover_interrupted_refunds()["recovered_count"], 1)
        self.assertEqual(refunds.recover_interrupted_refunds()["recovered_count"], 0)
        self.assertEqual(refunds.get_pending_refunds(), [])
        self.assertEqual(refunds.get_refund_by_order(self.order_id)["refund_status"], "RECONCILIATION_REQUIRED")


if __name__ == "__main__":
    unittest.main()
