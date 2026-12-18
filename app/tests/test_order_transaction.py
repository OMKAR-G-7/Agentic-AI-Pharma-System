import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

from app.services.order_service import create_order_from_cart


def setup_database(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    conn.executescript("""
        CREATE TABLE carts (
            cart_id INTEGER PRIMARY KEY,
            customer_id TEXT NOT NULL,
            cart_name TEXT NOT NULL DEFAULT 'My Cart',
            status TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE medicines (
            product_id INTEGER PRIMARY KEY,
            product_name TEXT NOT NULL,
            price_inr REAL NOT NULL
        );

        CREATE TABLE cart_items (
            cart_item_id INTEGER PRIMARY KEY,
            cart_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL
        );


            CREATE TABLE payment_reconciliation_holds (
                cart_id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                reason TEXT NOT NULL
            );

            CREATE TABLE orders (

            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            cart_id INTEGER NOT NULL,
            customer_id TEXT NOT NULL,
            order_status TEXT NOT NULL,
            total_amount REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE order_items (
            order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL
        );

        INSERT INTO carts
            (cart_id, customer_id, status)
        VALUES
            (1, 'CUSTOMER_1', 'ACTIVE');

        INSERT INTO medicines
            (product_id, product_name, price_inr)
        VALUES
            (100, 'TEST Paracetamol 500 mg', 25);

        INSERT INTO cart_items
            (cart_item_id, cart_id, product_id, quantity)
        VALUES
            (1, 1, 100, 2);
    """)

    conn.commit()
    conn.close()


from contextlib import contextmanager


def get_connection_factory(db_path):

    def test_connection():

        conn = sqlite3.connect(
            db_path,
            timeout=10
        )

        conn.row_factory = sqlite3.Row

        return conn

    return test_connection


def inspect_database(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    orders = conn.execute(
        "SELECT COUNT(*) AS total FROM orders"
    ).fetchone()["total"]

    cart = conn.execute("""
        SELECT status
        FROM carts
        WHERE cart_id = 1
    """).fetchone()

    conn.close()

    return orders, cart["status"]


def test_successful_checkout(db_path):
    with (
        patch(
            "app.services.order_service.get_connection",
            side_effect=get_connection_factory(db_path)
        ),
        patch(
            "app.services.order_service.validate_payment_eligibility",
            return_value={
                "payment_decision": "PAYMENT_ALLOWED",
                "pending_prescription_review": False,
                "items": [{"product_id": 100, "prescription_status": "FALSE"}]
            }
        )
    ):
        result = create_order_from_cart(
            cart_id=1,
            customer_id="CUSTOMER_1",
                expected_snapshot={
                    "cart_id": 1,
                    "items": [[100, 2, "25.00"]],
                    "total_amount": "50.00"
                }
        )

    assert result["order_status"] == "PENDING"

    orders, cart_status = inspect_database(db_path)

    assert orders == 1
    assert cart_status == "CHECKED_OUT"

    print("PASS: Successful checkout")


def test_duplicate_checkout(db_path):
    with (
        patch(
            "app.services.order_service.get_connection",
            side_effect=get_connection_factory(db_path)
        ),
        patch(
            "app.services.order_service.validate_payment_eligibility",
            return_value={
                "payment_decision": "PAYMENT_ALLOWED",
                "pending_prescription_review": False,
                "items": [{"product_id": 100, "prescription_status": "FALSE"}]
            }
        )
    ):
        try:
            create_order_from_cart(
                cart_id=1,
                customer_id="CUSTOMER_1",
                expected_snapshot={
                    "cart_id": 1,
                    "items": [[100, 2, "25.00"]],
                    "total_amount": "50.00"
                }
            )
        except ValueError:
            pass
        else:
            raise AssertionError(
                "Duplicate checkout was allowed."
            )

    orders, cart_status = inspect_database(db_path)

    assert orders == 1
    assert cart_status == "CHECKED_OUT"

    print("PASS: Duplicate checkout blocked")


def test_wrong_customer(db_path):
    with (
        patch(
            "app.services.order_service.get_connection",
            side_effect=get_connection_factory(db_path)
        ),
        patch(
            "app.services.order_service.validate_payment_eligibility",
            return_value={
                "payment_decision": "PAYMENT_ALLOWED",
                "pending_prescription_review": False,
                "items": [{"product_id": 100, "prescription_status": "FALSE"}]
            }
        )
    ):
        try:
            create_order_from_cart(
                cart_id=1,
                customer_id="OTHER_CUSTOMER",
                expected_snapshot={
                    "cart_id": 1,
                    "items": [[100, 2, "25.00"]],
                    "total_amount": "50.00"
                }
            )
        except ValueError:
            pass
        else:
            raise AssertionError(
                "Wrong customer checkout was allowed."
            )

    orders, cart_status = inspect_database(db_path)

    assert orders == 1
    assert cart_status == "CHECKED_OUT"

    print("PASS: Wrong customer blocked")


def test_prescription_hold(db_path):
    # Reactivate the test cart.
    conn = sqlite3.connect(db_path)
    conn.execute("""
        UPDATE carts
        SET status = 'ACTIVE'
        WHERE cart_id = 1
    """)
    conn.commit()
    conn.close()

    with (
        patch(
            "app.services.order_service.get_connection",
            side_effect=get_connection_factory(db_path)
        ),
        patch(
            "app.services.order_service.validate_payment_eligibility",
            return_value={
    "payment_decision": "HOLD",
    "payment_message": "Prescription review required.",
    "pending_prescription_review": False,
    "items": []
}
        )
    ):
        try:
            create_order_from_cart(
                cart_id=1,
                customer_id="CUSTOMER_1",
                expected_snapshot={
                    "cart_id": 1,
                    "items": [[100, 2, "25.00"]],
                    "total_amount": "50.00"
                }
            )
        except ValueError:
            pass
        else:
            raise AssertionError(
                "Prescription HOLD was bypassed."
            )

    orders, cart_status = inspect_database(db_path)

    assert orders == 1
    assert cart_status == "ACTIVE"

    print("PASS: Prescription HOLD respected")


def run_tests():
    with tempfile.TemporaryDirectory() as directory:
        db_path = Path(directory) / "order_test.db"

        setup_database(db_path)

        test_successful_checkout(db_path)
        test_duplicate_checkout(db_path)
        test_wrong_customer(db_path)
        test_prescription_hold(db_path)

    print("\nORDER TRANSACTION TEST PASSED")


if __name__ == "__main__":
    run_tests()
