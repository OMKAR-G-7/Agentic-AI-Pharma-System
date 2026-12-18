import os
import sqlite3
import tempfile

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from fastapi import Request
from fastapi.testclient import TestClient

from app.main import app
from app.services.customer_session_service import issue_customer_session

from app.tests.test_payment_verification_integration import (
    setup_test_database,
    get_status,
    payment_payload,
    mock_payment,
)


def test_concurrent_payment_verification():

    with tempfile.TemporaryDirectory() as directory:

        db_path = os.path.join(
            directory,
            "concurrency_test.db"
        )

        setup_test_database(db_path)

        real_connect = sqlite3.connect

        def test_connect(database, *args, **kwargs):

            normalized_path = os.path.normcase(
                os.path.abspath(os.fspath(database))
            )

            production_path = os.path.normcase(
                os.path.abspath("data/pharmagent.db")
            )

            if normalized_path == production_path:

                database = db_path

            return real_connect(
                database,
                *args,
                **kwargs
            )

        # Test-only authentication route.

        if not any(
            route.path == "/_test/concurrency_login"
            for route in app.routes
        ):

            @app.get("/_test/concurrency_login")
            def concurrency_login(request: Request):

                request.session.update(issue_customer_session("CUSTOMER_1"))

                return {"authenticated": True}

        barrier = Barrier(2)

        def verify_once():

            # Avoid starting application background workers.

            client = TestClient(app)

            try:

                login = client.get(
                    "/_test/concurrency_login"
                )

                assert login.status_code == 200

                # Start both verification requests together.

                barrier.wait(timeout=10)

                return client.post(
                    "/payments/verify",
                    json=payment_payload()
                )

            finally:

                client.close()

        with (
            patch(
                "app.main.sqlite3.connect",
                side_effect=test_connect
            ),
            patch(
                "app.main.verify_payment_signature",
                return_value=True
            ),
            patch(
                "app.services.payment_service.client.payment.fetch",
                return_value=mock_payment()
            ),
            ThreadPoolExecutor(max_workers=2) as executor
        ):

            futures = [
                executor.submit(verify_once)
                for _ in range(2)
            ]

            responses = [
                future.result(timeout=30)
                for future in futures
            ]

        # Verify both HTTP responses.

        decisions = []

        for response in responses:

            assert response.status_code == 200, (
                response.status_code,
                response.text
            )

            decision = response.json()["decision"]

            assert decision in {
                "SUCCESS",
                "ALREADY_VERIFIED"
            }, response.text

            decisions.append(decision)

        print("Payment decisions:", decisions)

        # Exactly one request must change payment state.

        assert decisions.count("SUCCESS") == 1, decisions

        assert decisions.count("ALREADY_VERIFIED") == 1, decisions

        print("PASS: Both concurrent requests completed safely")

        print("PASS: Exactly one payment state transition")

        print("PASS: Duplicate verification handled idempotently")

        # Verify final database state.

        status = get_status(db_path)

        assert status["payment_status"] == "SUCCESS"

        assert (
            status["order_status"]
            == "READY_FOR_FULFILLMENT"
        )

        assert status["payment_id"] == "pay_test_123"

        print("PASS: Payment recorded successfully")

        print("PASS: Order ready for fulfillment")

        # Verify database-level idempotency.

        with closing(real_connect(db_path)) as conn:

            payment_count = conn.execute("""
                SELECT COUNT(*)
                FROM payment_transactions
                WHERE razorpay_order_id = 'order_test_123'
            """).fetchone()[0]

            assert payment_count == 1

            print("PASS: No duplicate payment transaction")

            notification_count = conn.execute("""
                SELECT COUNT(*)
                FROM notifications
                WHERE event_type = 'PAYMENT_SUCCESS'
            """).fetchone()[0]

            assert notification_count == 1

            print("PASS: No duplicate payment notification")


if __name__ == "__main__":

    print(
        "\n===== CONCURRENT PAYMENT VERIFICATION TEST =====\n"
    )

    test_concurrent_payment_verification()

    print(
        "\nCONCURRENT PAYMENT VERIFICATION TEST PASSED"
    )