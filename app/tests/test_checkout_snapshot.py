import sqlite3
import tempfile

from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from app.services.cart_service import get_cart, get_checkout_snapshot
from app.services.order_service import create_order_from_cart
from app.services.payment_service import client as razorpay_client, create_razorpay_order

from app.tests.test_order_transaction import (
    setup_database,
    get_connection_factory,
    inspect_database
)


CUSTOMER_ID = "CUSTOMER_1"


def checkout(snapshot):

    return create_order_from_cart(
        cart_id=1,
        customer_id=CUSTOMER_ID,
        expected_snapshot=snapshot
    )


def valid_snapshot():

    return {
        "cart_id": 1,
        "items": [[100, 2, "25.00"]],
        "total_amount": "50.00"
    }


def assert_rejected(snapshot, expected_message):

    try:

        checkout(snapshot)

    except ValueError as exc:

        assert expected_message.lower() in str(exc).lower(), (
            f"Unexpected rejection: {exc}"
        )

        return

    raise AssertionError(
        "Checkout should have been rejected."
    )


def assert_fractional_paise_checkout(db_path):
    setup_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("UPDATE medicines SET price_inr = 1.005 WHERE product_id = 100")
        conn.execute("UPDATE cart_items SET quantity = 3 WHERE cart_id = 1")

    with (
        patch("app.services.cart_service.get_connection", side_effect=get_connection_factory(db_path)),
        patch("app.services.order_service.get_connection", side_effect=get_connection_factory(db_path)),
        patch("app.services.order_service.validate_payment_eligibility", return_value={
            "payment_decision": "PAYMENT_ALLOWED",
            "items": [{"product_id": 100, "prescription_status": "FALSE"}],
        }),
    ):
        cart = get_cart(1)
        assert cart["items"][0]["subtotal"] == 3.03
        snapshot = get_checkout_snapshot(cart)
        assert snapshot == {"cart_id": 1, "items": [[100, 3, "1.01"]], "total_amount": "3.03"}
        order = checkout(snapshot)

    assert order["total_amount"] == 3.03
    assert order["items"][0]["unit_price"] == 1.01
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT total_amount FROM orders").fetchone()[0] == 3.03
        assert conn.execute("SELECT unit_price FROM order_items").fetchone()[0] == 1.01

    receipt = f"PA-ORDER-{order['order_id']}"
    with patch.object(razorpay_client, "order") as gateway:
        gateway.create.return_value = {
            "id": "order_test_fractional", "amount": 303, "currency": "INR", "status": "created",
        }
        payment = create_razorpay_order(order["total_amount"], receipt=receipt)
    gateway.create.assert_called_once_with({
        "amount": 303, "currency": "INR", "receipt": receipt, "payment_capture": 1,
    })
    assert payment["amount"] == 303
    print("PASS: Cart, order ledger and Razorpay agree on fractional-paise catalogue prices")


def run_tests():

    with tempfile.TemporaryDirectory() as directory:

        db_path = Path(directory) / "snapshot_test.db"

        setup_database(db_path)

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
                    "items": [
                        {
                            "product_id": 100,
                            "prescription_status": "FALSE"
                        }
                    ]
                }
            )
        ):

            # Test 1: Incorrect quantity.

            snapshot = valid_snapshot()

            snapshot["items"][0][1] = 3

            assert_rejected(snapshot, "changed")

            assert inspect_database(db_path) == (0, "ACTIVE")

            print("PASS: Incorrect quantity rejected")

            # Test 2: Incorrect price.

            snapshot = valid_snapshot()

            snapshot["items"][0][2] = "20.00"

            assert_rejected(snapshot, "changed")

            assert inspect_database(db_path) == (0, "ACTIVE")

            print("PASS: Incorrect price rejected")

            # Test 3: Incorrect total.

            snapshot = valid_snapshot()

            snapshot["total_amount"] = "1.00"

            assert_rejected(snapshot, "changed")

            assert inspect_database(db_path) == (0, "ACTIVE")

            print("PASS: Incorrect total rejected")

            # Test 4: Incorrect cart ID.

            snapshot = valid_snapshot()

            snapshot["cart_id"] = 999

            assert_rejected(snapshot, "changed")

            print("PASS: Incorrect cart ID rejected")

            # Test 5: Catalogue price changed after review.

            with closing(sqlite3.connect(db_path)) as conn:

                with conn:

                    conn.execute("""
                        UPDATE medicines
                        SET price_inr = 30
                        WHERE product_id = 100
                    """)

            assert_rejected(
                valid_snapshot(),
                "changed"
            )

            assert inspect_database(db_path) == (0, "ACTIVE")

            print("PASS: Stale catalogue price rejected")

            # Restore test price.

            with closing(sqlite3.connect(db_path)) as conn:

                with conn:

                    conn.execute("""
                        UPDATE medicines
                        SET price_inr = 25
                        WHERE product_id = 100
                    """)

                    conn.execute("""
                        INSERT INTO payment_reconciliation_holds (
                            cart_id,
                            order_id,
                            reason
                        )
                        VALUES (1, 999, 'Test hold')
                    """)

            # Test 6: Reconciliation hold.

            assert_rejected(
                valid_snapshot(),
                "reconciliation"
            )

            assert inspect_database(db_path) == (0, "ACTIVE")

            print("PASS: Reconciliation hold blocks checkout")

            # Remove temporary test hold.

            with closing(sqlite3.connect(db_path)) as conn:

                with conn:

                    conn.execute("""
                        DELETE FROM payment_reconciliation_holds
                        WHERE cart_id = 1
                    """)

            # Test 7: Valid checkout.

            result = checkout(valid_snapshot())

            assert result["order_status"] == "PENDING"

            assert result["total_amount"] == 50.0

            assert inspect_database(db_path) == (1, "CHECKED_OUT")

            print("PASS: Valid snapshot permits checkout")

            # Test 8: Duplicate checkout.

            assert_rejected(
                valid_snapshot(),
                "Active cart"
            )

            assert inspect_database(db_path) == (1, "CHECKED_OUT")

            print("PASS: Duplicate checkout rejected")

        assert_fractional_paise_checkout(Path(directory) / "fractional_price.db")

    print("\nALL CHECKOUT SNAPSHOT TESTS PASSED")


if __name__ == "__main__":

    run_tests()
