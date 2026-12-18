import sqlite3
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import closing

from app.database import db
from app.services import order_fulfillment_service as fulfillment
from app.services import admin_order_service as admin


class TestReconciliationIntegration(unittest.TestCase):

    def setUp(self):

        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.database = (
            Path(self.directory.name) / "integration.db"
        )

        with closing(self.connect()) as conn:

            conn.executescript("""
                CREATE TABLE customers (
                    customer_id TEXT PRIMARY KEY,
                    role TEXT,
                    password_hash TEXT
                );

                CREATE TABLE orders (
                    order_id INTEGER PRIMARY KEY,
                    customer_id TEXT,
                    cart_id INTEGER,
                    order_status TEXT
                );

                CREATE TABLE payment_reconciliation_holds (
                    cart_id INTEGER PRIMARY KEY,
                    order_id INTEGER NOT NULL,
                    reason TEXT NOT NULL
                );

                CREATE TABLE order_automation (
                    order_id INTEGER PRIMARY KEY,
                    automation_status TEXT,
                    next_action_at TEXT
                );

                INSERT INTO customers VALUES
                    ('TEST_ADMIN', 'ADMIN', NULL),
                    ('SYSTEM_ORDER_AGENT', 'SYSTEM', NULL);

                INSERT INTO orders VALUES
                    (1, 'TEST_CUSTOMER', 10,
                     'READY_FOR_FULFILLMENT');

                INSERT INTO payment_reconciliation_holds
                VALUES (10, 1, 'TEST HOLD');

                INSERT INTO order_automation VALUES
                    (1, 'ACTIVE', '2000-01-01');
            """)

            conn.commit()

    def connect(self):

        conn = sqlite3.connect(self.database)
        conn.row_factory = sqlite3.Row

        return conn

    def set_status(self, status):

        with closing(self.connect()) as conn:

            with conn:

                conn.execute("""
                    UPDATE orders
                    SET order_status = ?
                    WHERE order_id = 1
                """, (status,))

    def assert_status(self, expected):

        with closing(self.connect()) as conn:

            status = conn.execute("""
                SELECT order_status
                FROM orders
                WHERE order_id = 1
            """).fetchone()[0]

            self.assertEqual(status, expected)

    def test_fulfillment_blocked(self):

        with patch.object(
            fulfillment, "DB_PATH", self.database
        ):

            with self.assertRaisesRegex(
                ValueError, "reconciliation"
            ):

                fulfillment.fulfill_order(
                    order_id=1,
                    customer_id="TEST_CUSTOMER"
                )

        self.assert_status("READY_FOR_FULFILLMENT")

    def test_manual_progression_blocked(self):

        self.set_status("PROCESSING")

        with patch.object(
            admin, "get_connection", self.connect
        ):

            with self.assertRaisesRegex(
                ValueError, "reconciliation"
            ):

                admin.update_admin_order_status(
                    order_id=1,
                    admin_id="TEST_ADMIN",
                    new_status="PACKED",
                    notes="Integration test"
                )

        self.assert_status("PROCESSING")

    def test_automatic_progression_blocked(self):

        self.set_status("PROCESSING")

        with (
            patch.object(
                admin, "get_connection", self.connect
            ),
            patch.object(
                admin, "INVENTORY_MODE", "DEMO"
            ),
            patch.object(
                admin,
                "ORDER_MANAGEMENT_MODE",
                "AUTOMATIC_DEMO"
            )
        ):

            with self.assertRaisesRegex(
                ValueError, "reconciliation"
            ):

                admin.update_admin_order_status(
                    order_id=1,
                    admin_id="SYSTEM_ORDER_AGENT",
                    new_status="PACKED",
                    notes="Integration test",
                    automated=True,
                    expected_status="PROCESSING"
                )

        self.assert_status("PROCESSING")

    def test_invalid_system_identity_blocked(self):

        with closing(self.connect()) as conn:

            with conn:

                conn.execute("""
                    UPDATE customers
                    SET password_hash = 'INVALID'
                    WHERE customer_id = 'SYSTEM_ORDER_AGENT'
                """)

        self.set_status("PROCESSING")

        with (
            patch.object(
                admin, "get_connection", self.connect
            ),
            patch.object(
                admin, "INVENTORY_MODE", "DEMO"
            ),
            patch.object(
                admin,
                "ORDER_MANAGEMENT_MODE",
                "AUTOMATIC_DEMO"
            )
        ):

            with self.assertRaisesRegex(
                PermissionError, "system agent"
            ):

                admin.update_admin_order_status(
                    order_id=1,
                    admin_id="SYSTEM_ORDER_AGENT",
                    new_status="PACKED",
                    notes="Integration test",
                    automated=True,
                    expected_status="PROCESSING"
                )

        self.assert_status("PROCESSING")


class TestLegacyFulfillmentAmounts(unittest.TestCase):
    def test_valid_paise_amount_fulfills_historical_float_total(self):
        directory = self.enterContext(TemporaryDirectory())
        database = Path(directory) / "historical-order.db"
        self.enterContext(patch.object(db, "DB_PATH", database))
        self.enterContext(patch.object(fulfillment, "DB_PATH", database))
        self.enterContext(patch.object(fulfillment, "INVENTORY_MODE", "DEMO"))
        db.init_db()

        with closing(db.get_connection()) as conn, conn:
            conn.execute("""
                INSERT INTO customers (customer_id, role, email, full_name, phone)
                VALUES ('CUSTOMER_1', 'CUSTOMER', 'legacy-test@example.org', 'Legacy Test', '')
            """)
            conn.execute("""
                INSERT INTO carts (cart_id, customer_id, status)
                VALUES (1, 'CUSTOMER_1', 'CHECKED_OUT')
            """)
            conn.execute("""
                INSERT INTO medicines (product_id, product_name, price_inr)
                VALUES (100, 'DEMO Test', 0.10)
            """)
            conn.execute("""
                INSERT INTO prescription_policies (product_id, prescription_required)
                VALUES (100, 'FALSE')
            """)
            conn.execute("""
                INSERT INTO inventory (product_id, stock_quantity, inventory_source)
                VALUES (100, 10, 'SIMULATED')
            """)
            conn.execute("""
                INSERT INTO orders (order_id, cart_id, customer_id, order_status, total_amount)
                VALUES (1, 1, 'CUSTOMER_1', 'READY_FOR_FULFILLMENT', ?)
            """, (0.10 * 3,))
            conn.execute("""
                INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price)
                VALUES (1, 100, 'DEMO Test', 3, 0.10)
            """)
            conn.execute("""
                INSERT INTO payment_transactions
                    (order_id, razorpay_order_id, razorpay_payment_id, amount, payment_status)
                VALUES (1, 'order_test_legacy', 'pay_test_legacy', 31, 'SUCCESS')
            """)

        with self.assertRaisesRegex(ValueError, "Payment amount mismatch"):
            fulfillment.fulfill_order(1, "CUSTOMER_1")

        with closing(db.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("SELECT stock_quantity FROM inventory").fetchone()[0], 10)
            conn.execute("UPDATE payment_transactions SET amount = 30 WHERE order_id = 1")

        self.assertEqual(fulfillment.fulfill_order(1, "CUSTOMER_1")["decision"], "FULFILLED")
        self.assertEqual(fulfillment.fulfill_order(1, "CUSTOMER_1")["decision"], "ALREADY_FULFILLED")
        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute("SELECT stock_quantity FROM inventory").fetchone()[0], 7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
