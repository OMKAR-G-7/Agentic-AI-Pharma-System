from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from app.database import db
from app.services import managed_backup_service


class SQLiteMigrationTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(db, "DB_PATH", folder / "data" / "pharmacy.db"))

    def test_fresh_schema_is_complete_and_idempotent(self):
        db.init_db()
        with closing(db.get_connection()) as conn:
            schema_cookie = conn.execute("PRAGMA schema_version").fetchone()[0]
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")
            }
            self.assertTrue({
                "order_prescriptions", "prescription_usage", "payment_init_audit",
                "payment_reconciliation_holds", "order_item_costs", "refunds",
                "order_automation", "invoice_jobs", "notifications", "refill_preferences",
                "restock_proposals", "agent_activity", "database_backup_history",
                "customer_sessions",
            }.issubset(tables))
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

            db.init_db()
            self.assertEqual(conn.execute("PRAGMA schema_version").fetchone()[0], schema_cookie)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO inventory (product_id, stock_quantity) VALUES (100, 1)")

    def test_upgrade_of_a_snapshot_preserves_historical_rows(self):
        with closing(sqlite3.connect(db.DB_PATH.parents[1] / "pre-v6.db")) as original:
            self._create_original_schema(original)
            db.DB_PATH.parent.mkdir()
            with closing(sqlite3.connect(db.DB_PATH)) as copy:
                original.backup(copy)

            db.init_db()

            self.assertEqual(original.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(original.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 1)

        with closing(db.get_connection()) as upgraded:
            self.assertEqual(upgraded.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(upgraded.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(upgraded.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertEqual(
                tuple(upgraded.execute(
                    "SELECT full_name, role FROM customers WHERE customer_id = 'legacy-customer'"
                ).fetchone()),
                ("Synthetic Customer", "CUSTOMER"),
            )
            self.assertEqual(
                tuple(upgraded.execute("SELECT stock_quantity, inventory_source FROM inventory").fetchone()),
                (17, "UNKNOWN"),
            )
            self.assertEqual(
                tuple(upgraded.execute(
                    "SELECT order_id, total_amount FROM orders WHERE order_status = 'PAID'"
                ).fetchone()),
                (1, 23.45),
            )
            self.assertEqual(
                tuple(upgraded.execute("SELECT order_id, amount FROM payment_transactions").fetchone()),
                (1, 2345),
            )
            self.assertEqual(
                [tuple(row) for row in upgraded.execute("SELECT cart_id, status FROM carts ORDER BY cart_id")],
                [(1, "CHECKED_OUT"), (2, "ABANDONED"), (3, "ACTIVE")],
            )
            self.assertEqual(upgraded.execute("SELECT COUNT(*) FROM order_prescriptions").fetchone()[0], 0)

    def test_unsafe_legacy_data_rolls_back_the_entire_migration(self):
        db.DB_PATH.parent.mkdir()
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            self._create_original_schema(conn)
            conn.execute("""
                INSERT INTO orders(order_id, cart_id, customer_id, order_status, total_amount)
                VALUES (2, 1, 'legacy-customer', 'PENDING', 23.45)
            """)

        with self.assertRaisesRegex(RuntimeError, "Duplicate non-failed orders"):
            db.init_db()

        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT status FROM carts WHERE cart_id = 2").fetchone()[0], "ACTIVE")
            self.assertEqual(
                conn.execute("SELECT name FROM sqlite_schema WHERE name = 'order_prescriptions'").fetchall(),
                [],
            )
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(customers)")}
            self.assertNotIn("role", columns)

    def test_concurrent_initialization_and_order_payment_constraints(self):
        starting = Barrier(4)

        def initialize():
            starting.wait(timeout=10)
            db.init_db()

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: initialize(), range(4)))

        with closing(db.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            conn.execute("INSERT INTO carts(cart_id, customer_id) VALUES (1, 'shopper')")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO carts(customer_id) VALUES ('shopper')")

            conn.execute("""
                INSERT INTO orders(cart_id, customer_id, order_status)
                VALUES (1, 'shopper', 'PAYMENT_INIT_FAILED')
            """)
            order_id = conn.execute("""
                INSERT INTO orders(cart_id, customer_id)
                VALUES (1, 'shopper') RETURNING order_id
            """).fetchone()[0]
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO orders(cart_id, customer_id) VALUES (1, 'shopper')")

            conn.execute("""
                INSERT INTO payment_transactions(order_id, razorpay_order_id, amount, payment_status)
                VALUES (?, 'order_test_one', 2345, 'SUCCESS')
            """, (order_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO payment_transactions(order_id, razorpay_order_id, amount, payment_status)
                    VALUES (?, 'order_test_two', 2345, 'REFUNDED')
                """, (order_id,))

    def test_newer_schema_refuses_to_start(self):
        db.DB_PATH.parent.mkdir()
        with closing(sqlite3.connect(db.DB_PATH)) as conn:
            conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
        with self.assertRaisesRegex(RuntimeError, "newer than this application supports"):
            db.init_db()

    def test_existing_version_two_adds_expiring_customer_sessions(self):
        with patch.object(db, "SCHEMA_MIGRATIONS", db.SCHEMA_MIGRATIONS[:2]):
            db.init_db()
        with closing(db.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 2)
            conn.execute("""
                INSERT INTO customers(customer_id, full_name, email, phone)
                VALUES ('known-shopper', 'Synthetic Customer', 'session@example.org', '')
            """)
        db.init_db()
        with closing(db.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            indexes = {row["name"] for row in conn.execute("PRAGMA index_list(customer_sessions)")}
            self.assertIn("idx_customer_sessions_expires", indexes)
            conn.execute("""
                INSERT INTO customer_sessions VALUES ('test-hash', 'known-shopper', '2030-01-01')
            """)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO customer_sessions VALUES ('orphan-hash', 'unknown-shopper', '2030-01-01')
                """)

    def test_managed_backup_restores_into_a_disposable_database(self):
        db.init_db()
        with closing(db.get_connection()) as conn, conn:
            conn.execute("INSERT INTO medicines(product_id, product_name) VALUES (1, 'Snapshot product')")
        backup_dir = db.DB_PATH.parent / "backups"
        with patch.object(managed_backup_service, "BACKUP_DIRECTORY", backup_dir):
            backup = managed_backup_service.create_backup(None)
        with closing(db.get_connection()) as conn, conn:
            conn.execute("UPDATE medicines SET product_name = 'Updated product' WHERE product_id = 1")

        restored = db.DB_PATH.parent / "restored.db"
        snapshot = backup_dir / backup["filename"]
        with closing(sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(restored)) as destination:
                source.backup(destination)
                self.assertEqual(destination.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(destination.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(destination.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
                self.assertEqual(
                    destination.execute("SELECT product_name FROM medicines WHERE product_id = 1").fetchone()[0],
                    "Snapshot product",
                )
        with closing(db.get_connection()) as conn:
            self.assertEqual(
                conn.execute("SELECT product_name FROM medicines WHERE product_id = 1").fetchone()[0],
                "Updated product",
            )

    @staticmethod
    def _create_original_schema(conn):
        conn.executescript("""
            CREATE TABLE customers (
                customer_id TEXT PRIMARY KEY, full_name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL, address TEXT
            );
            CREATE TABLE medicines (
                product_id INTEGER PRIMARY KEY, product_name TEXT NOT NULL, price REAL
            );
            CREATE TABLE inventory (
                product_id INTEGER PRIMARY KEY REFERENCES medicines(product_id),
                stock_quantity INTEGER NOT NULL
            );
            CREATE TABLE carts (
                cart_id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, status TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY, cart_id INTEGER NOT NULL REFERENCES carts(cart_id),
                customer_id TEXT NOT NULL, order_status TEXT NOT NULL, total_amount REAL
            );
            CREATE TABLE payment_transactions (
                payment_record_id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(order_id),
                razorpay_order_id TEXT NOT NULL UNIQUE, amount INTEGER NOT NULL, payment_status TEXT NOT NULL
            );
            INSERT INTO customers VALUES (
                'legacy-customer', 'Synthetic Customer', 'fixture@example.org', '0000000000', NULL
            );
            INSERT INTO medicines VALUES (1, 'Synthetic Product', 23.45);
            INSERT INTO inventory VALUES (1, 17);
            INSERT INTO carts(cart_id, customer_id, status) VALUES
                (1, 'legacy-customer', 'CHECKED_OUT'),
                (2, 'legacy-customer', 'ACTIVE'),
                (3, 'legacy-customer', 'ACTIVE');
            INSERT INTO orders VALUES (1, 1, 'legacy-customer', 'PAID', 23.45);
            INSERT INTO payment_transactions VALUES (1, 1, 'order_test_legacy', 2345, 'SUCCESS');
        """)


if __name__ == "__main__":
    unittest.main()
