import sqlite3
from contextlib import closing
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.database.db import get_connection
from app.tests.session_fixture import customer_session_cookie
from app.tests.test_utils import create_test_customer
from app.services.cart_service import (
    create_cart, add_to_cart, get_cart, get_checkout_snapshot
)


def run_tests():
    customer_id = create_test_customer()
    other_customer_id = create_test_customer()
    cart_id = create_cart(customer_id)
    product_id = 1435155
    provider_order_id = f"order_test_{uuid4().hex}"

    # Existing order fixture. No external payment is created.
    with closing(get_connection()) as conn, conn:
        cursor = conn.execute("""
            INSERT INTO orders (cart_id, customer_id, order_status, total_amount)
            VALUES (?, ?, 'PENDING', 250.00)
        """, (cart_id, customer_id))
        order_id = cursor.lastrowid
        conn.execute("""
            INSERT INTO order_items
                (order_id, product_id, product_name, quantity, unit_price)
            VALUES (?, ?, ?, 2, 125.00)
        """, (order_id, product_id, "Test Paracetamol"))
        conn.execute("""
            UPDATE carts SET status = 'CHECKED_OUT' WHERE cart_id = ?
        """, (cart_id,))

    checkout_snapshot = get_checkout_snapshot({
        "cart_id": cart_id,
        "items": [{"product_id": product_id, "quantity": 2, "price": 125.00}],
        "total_amount": 250.00
    })
    payload = {
        "cart_id": cart_id,
        "customer_id": customer_id,
        "checkout_snapshot": checkout_snapshot
    }
    recovery = {
        "decision": "EXISTING_PAYMENT_FOUND",
        "cart_id": cart_id,
        "order_id": order_id,
        "razorpay_order_id": provider_order_id,
        "amount": 25000,
        "currency": "INR"
    }
    resumed = {
        "order_id": order_id,
        "razorpay_order_id": provider_order_id,
        "amount": 25000,
        "currency": "INR",
        "key_id": "rzp_test_example",
        "reused": True
    }

    # Separate active cart for new-checkout failure scenarios.
    active_cart_id = create_cart(customer_id)
    add_to_cart(active_cart_id, product_id, 1)
    active_snapshot = get_checkout_snapshot(get_cart(active_cart_id))
    active_payload = {
        "cart_id": active_cart_id,
        "customer_id": customer_id,
        "checkout_snapshot": active_snapshot
    }

    client = TestClient(app)
    try:
        # Fail closed: unexpected calls cannot create a real payment/order.
        with (
            patch("app.main.inspect_payment_recovery") as inspect,
            patch("app.main.resume_existing_payment") as resume,
            patch("app.main.create_order_from_cart") as create_order,
            patch("app.main.create_razorpay_order") as create_razorpay
        ):
            def reset_mocks():
                for mock in (inspect, resume, create_order, create_razorpay):
                    mock.reset_mock(return_value=True, side_effect=True)
                    mock.side_effect = AssertionError("Unexpected payment service call")

            def expect_status(response, expected):
                assert response.status_code == expected, (
                    f"Expected {expected}, received {response.status_code}: {response.text}"
                )

            def assert_no_creation():
                create_order.assert_not_called()
                create_razorpay.assert_not_called()

            reset_mocks()
            expect_status(client.post("/payments/create", json=payload), 401)
            inspect.assert_not_called()
            resume.assert_not_called()
            assert_no_creation()
            print("PASS: Unauthenticated request rejected")

            client.cookies.set("session", customer_session_cookie(customer_id))
            reset_mocks()
            inspect.side_effect = None
            inspect.return_value = recovery
            resume.side_effect = None
            resume.return_value = resumed
            response = client.post("/payments/create", json=payload)
            expect_status(response, 200)
            assert response.json()["reused"] is True
            assert response.json()["order_id"] == order_id
            resume.assert_called_once_with(cart_id=cart_id, customer_id=customer_id)
            assert_no_creation()
            print("PASS: Authenticated payment resumed")
            print("PASS: No duplicate internal order")
            print("PASS: No duplicate Razorpay order")

            reset_mocks()
            response = client.post("/payments/create", json={
                **payload, "customer_id": other_customer_id
            })
            expect_status(response, 403)
            inspect.assert_not_called()
            resume.assert_not_called()
            assert_no_creation()
            print("PASS: Cross-customer payment request blocked")

            # Actual cart ownership, independently of the body identity.
            reset_mocks()
            client.cookies.set("session", customer_session_cookie(other_customer_id))
            response = client.post("/payments/create", json={
                **payload, "customer_id": other_customer_id
            })
            expect_status(response, 404)
            inspect.assert_not_called()
            resume.assert_not_called()
            assert_no_creation()
            print("PASS: Another customer's cart is inaccessible")
            client.cookies.set("session", customer_session_cookie(customer_id))

            for decision, label in (
                ("MANUAL_RECONCILIATION_REQUIRED", "Reconciliation-required payment blocked"),
                ("PAYMENT_RECORD_MISSING", "Missing payment record blocked")
            ):
                reset_mocks()
                inspect.side_effect = None
                inspect.return_value = {"decision": decision}
                expect_status(client.post("/payments/create", json=payload), 409)
                resume.assert_not_called()
                assert_no_creation()
                print(f"PASS: {label}")

            for error, status, label in (
                (ValueError("Razorpay order requires payment reconciliation."), 409,
                 "Unsafe Razorpay session blocked"),
                (RuntimeError("Simulated Razorpay connection failure"), 503,
                 "Razorpay lookup failure handled safely")
            ):
                reset_mocks()
                inspect.side_effect = None
                inspect.return_value = recovery
                resume.side_effect = error
                expect_status(client.post("/payments/create", json=payload), status)
                resume.assert_called_once_with(cart_id=cart_id, customer_id=customer_id)
                assert_no_creation()
                print(f"PASS: {label}")

            for error, status, label in (
                (sqlite3.IntegrityError("An order already exists for this cart."), 409,
                 "Duplicate checkout returns HTTP 409"),
                (sqlite3.OperationalError("database is locked"), 503,
                 "Database lock returns HTTP 503")
            ):
                reset_mocks()
                inspect.side_effect = None
                inspect.return_value = {"decision": "NO_ORDER"}
                create_order.side_effect = error
                expect_status(client.post("/payments/create", json=active_payload), status)
                create_order.assert_called_once_with(
                    cart_id=active_cart_id,
                    customer_id=customer_id,
                    expected_snapshot=active_snapshot
                )
                resume.assert_not_called()
                create_razorpay.assert_not_called()
                print(f"PASS: {label}")
                print("PASS: No additional Razorpay order created")

            reset_mocks()
            inspect.side_effect = None
            inspect.return_value = recovery
            stale_snapshot = {**checkout_snapshot, "total_amount": "1.00"}
            response = client.post("/payments/create", json={
                **payload, "checkout_snapshot": stale_snapshot
            })
            expect_status(response, 409)
            assert "checkout information" in response.text.lower(), response.text
            resume.assert_not_called()
            assert_no_creation()
            print("PASS: Stale payment snapshot rejected")

    finally:
        client.close()

    print("\nPAYMENT RESUMPTION API AUTH TEST PASSED")


if __name__ == "__main__":
    run_tests()
