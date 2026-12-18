import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.services.payment_recovery_service import (
    resume_existing_payment
)


def setup_database(db_path):
    conn = sqlite3.connect(db_path)

    try:
        conn.executescript("""
            CREATE TABLE carts (
                cart_id INTEGER PRIMARY KEY,
                customer_id TEXT NOT NULL,
                status TEXT NOT NULL
            );

            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY,
                cart_id INTEGER NOT NULL,
                customer_id TEXT NOT NULL,
                order_status TEXT NOT NULL,
                total_amount REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE payment_reconciliation_holds (
                cart_id INTEGER PRIMARY KEY REFERENCES carts(cart_id),
                order_id INTEGER NOT NULL REFERENCES orders(order_id),
                reason TEXT NOT NULL
            );


            CREATE TABLE prescription_policies (
    product_id INTEGER PRIMARY KEY,
    prescription_required TEXT NOT NULL DEFAULT 'UNKNOWN'
        CHECK (
            prescription_required IN (
                'TRUE',
                'FALSE',
                'UNKNOWN'
            )
        ),
    verification_source TEXT,
    last_verified TIMESTAMP
);

            CREATE TABLE payment_transactions (
                payment_record_id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL,
                razorpay_order_id TEXT NOT NULL UNIQUE,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL,
                payment_status TEXT NOT NULL
            );

            CREATE TABLE order_items (
    order_item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    product_name TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL
);

CREATE TABLE order_prescriptions (
    order_id INTEGER NOT NULL,
    submission_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL
);

CREATE TABLE prescription_submissions (
    submission_id INTEGER PRIMARY KEY,
    customer_id TEXT NOT NULL,
    product_id INTEGER NOT NULL,
    cart_id INTEGER,
    verification_status TEXT NOT NULL,
    valid_until TEXT,
    authorized_quantity INTEGER,
    used_quantity INTEGER DEFAULT 0
);

            INSERT INTO carts VALUES (
                10, 'CUSTOMER_1', 'CHECKED_OUT'
            );

            INSERT INTO orders (
                order_id, cart_id, customer_id,
                order_status, total_amount
            )
            VALUES (
                25, 10, 'CUSTOMER_1',
                'PENDING', 250
            );

            INSERT INTO order_items (
    order_item_id,
    order_id,
    product_id,
    product_name,
    quantity,
    unit_price
)
VALUES (
    1,
    25,
    1001,
    'Test Non-Prescription Medicine',
    2,
    125.0
);

INSERT INTO prescription_policies (
    product_id,
    prescription_required,
    verification_source
)
VALUES (
    1001,
    'FALSE',
    'TEST_FIXTURE'
);

            INSERT INTO payment_transactions (
                payment_record_id, order_id,
                razorpay_order_id, amount,
                currency, payment_status
            )
            VALUES (
                1, 25, 'order_test123',
                25000, 'INR', 'PENDING'
            );
        """)

        conn.commit()
    finally:
        conn.close()


def connection_factory(db_path):
    def get_test_connection():
        conn = sqlite3.connect(db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    return get_test_connection


def run_tests():
    with tempfile.TemporaryDirectory() as directory:
        db_path = Path(directory) / "payment_resume_test.db"
        setup_database(db_path)

        external_order = {
            "razorpay_order_id": "order_test123",
            "amount": 25000,
            "amount_paid": 0,
            "amount_due": 25000,
            "currency": "INR",
            "status": "created",
            "receipt": "PA-ORDER-25"
        }

        with (
            patch(
                "app.services.payment_recovery_service.get_connection",
                side_effect=connection_factory(db_path)
            ),
            patch(
                "app.services.payment_recovery_service.fetch_razorpay_order",
                return_value=external_order
            )
        ):
            result = resume_existing_payment(
                cart_id=10,
                customer_id="CUSTOMER_1"
            )

            assert result["order_id"] == 25
            assert result["razorpay_order_id"] == "order_test123"
            assert result["amount"] == 25000
            assert result["reused"] is True

            print("PASS: Existing payment resumed")

            # Reject mismatched receipt
            with patch(
                "app.services.payment_recovery_service.fetch_razorpay_order",
                return_value={
                    **external_order,
                    "receipt": "WRONG-RECEIPT"
                }
            ):
                try:
                    resume_existing_payment(
                        cart_id=10,
                        customer_id="CUSTOMER_1"
                    )
                except ValueError:
                    print("PASS: Receipt mismatch blocked")
                else:
                    raise AssertionError(
                        "Receipt mismatch was accepted."
                    )

            # Reject an already-paid Razorpay order
            with patch(
                "app.services.payment_recovery_service.fetch_razorpay_order",
                return_value={
                    **external_order,
                    "status": "paid",
                    "amount_paid": 25000,
                    "amount_due": 0
                }
            ):
                try:
                    resume_existing_payment(
                        cart_id=10,
                        customer_id="CUSTOMER_1"
                    )
                except ValueError:
                    print("PASS: Already-paid Razorpay order blocked")
                else:
                    raise AssertionError(
                        "Paid Razorpay order was reused."
                    )

            # Reject mismatched amount
            with patch(
                "app.services.payment_recovery_service.fetch_razorpay_order",
                return_value={
                    **external_order,
                    "amount": 30000
                }
            ):
                try:
                    resume_existing_payment(
                        cart_id=10,
                        customer_id="CUSTOMER_1"
                    )
                except ValueError:
                    print("PASS: Amount mismatch blocked")
                else:
                    raise AssertionError(
                        "Incorrect payment amount was accepted."
                    )

            # Reject another customer's request
            try:
                resume_existing_payment(
                    cart_id=10,
                    customer_id="OTHER_CUSTOMER"
                )
            except ValueError:
                print("PASS: Cross-customer access blocked")
            else:
                raise AssertionError(
                    "Cross-customer payment access was allowed."
                )

            def add_reconciliation_hold():
                with closing(sqlite3.connect(db_path)) as conn, conn:
                    conn.execute("""
                        INSERT INTO payment_reconciliation_holds (cart_id, order_id, reason)
                        VALUES (10, 25, 'Test reconciliation hold')
                    """)

            def remove_reconciliation_hold():
                with closing(sqlite3.connect(db_path)) as conn, conn:
                    conn.execute("DELETE FROM payment_reconciliation_holds WHERE cart_id = 10")

            def assert_reconciliation_blocked():
                try:
                    resume_existing_payment(cart_id=10, customer_id="CUSTOMER_1")
                except ValueError as error:
                    assert "reconciliation" in str(error).lower()
                else:
                    raise AssertionError("Payment resumed despite a reconciliation hold.")

            add_reconciliation_hold()
            with patch("app.services.payment_recovery_service.fetch_razorpay_order") as fetch:
                assert_reconciliation_blocked()
                fetch.assert_not_called()
            remove_reconciliation_hold()

            def hold_added_during_gateway_fetch(razorpay_order_id):
                assert razorpay_order_id == "order_test123"
                add_reconciliation_hold()
                return external_order

            with patch(
                "app.services.payment_recovery_service.fetch_razorpay_order",
                side_effect=hold_added_during_gateway_fetch,
            ):
                assert_reconciliation_blocked()
            remove_reconciliation_hold()
            print("PASS: Reconciliation holds block resumption before and after gateway verification")

            # Reject payment resumption when local state changes
            # during the Razorpay API request.

            def simulate_payment_completed(razorpay_order_id):

                assert razorpay_order_id == "order_test123"

                conn = sqlite3.connect(db_path)

                try:
                    conn.execute("""
                        UPDATE payment_transactions
                        SET payment_status = 'SUCCESS'
                        WHERE order_id = 25
                    """)

                    conn.execute("""
                        UPDATE orders
                        SET order_status = 'PAID'
                        WHERE order_id = 25
                    """)

                    conn.commit()

                finally:
                    conn.close()

                return external_order

            with patch(
                "app.services.payment_recovery_service.fetch_razorpay_order",
                side_effect=simulate_payment_completed
            ):

                try:
                    resume_existing_payment(
                        cart_id=10,
                        customer_id="CUSTOMER_1"
                    )

                except ValueError:
                    print(
                        "PASS: Payment state change detected"
                    )

                else:
                    raise AssertionError(
                        "Payment was resumed after its state changed."
                    )

    print("\nPAYMENT RESUMPTION TESTS PASSED")


if __name__ == "__main__":
    run_tests()
