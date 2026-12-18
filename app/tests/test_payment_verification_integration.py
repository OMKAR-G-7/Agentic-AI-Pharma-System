from contextlib import closing
import os
import sqlite3
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services.customer_session_service import issue_customer_session


def setup_test_database(path):
    conn = sqlite3.connect(path)

    conn.executescript("""
        CREATE TABLE customers (
            customer_id TEXT PRIMARY KEY,
            role TEXT NOT NULL
        );

        CREATE TABLE customer_sessions (
            token_hash TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL REFERENCES customers(customer_id),
            expires_at TEXT NOT NULL
        );

        INSERT INTO customers VALUES ('CUSTOMER_1', 'CUSTOMER'), ('OTHER_CUSTOMER', 'CUSTOMER');

        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            customer_id TEXT NOT NULL,
            order_status TEXT NOT NULL,
            cart_id INTEGER NOT NULL
        );

        CREATE TABLE payment_transactions (
            payment_record_id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            razorpay_order_id TEXT NOT NULL UNIQUE,
            razorpay_payment_id TEXT UNIQUE,
            amount INTEGER NOT NULL,
            currency TEXT NOT NULL,
            payment_status TEXT NOT NULL
        );


        CREATE TABLE notifications (
            notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_key TEXT NOT NULL UNIQUE,
            customer_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            order_id INTEGER,
            submission_id INTEGER,
            notification_status TEXT DEFAULT 'PENDING'
        );

        CREATE TABLE order_items (
            order_item_id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL
        );

        CREATE TABLE prescription_policies (
            product_id INTEGER PRIMARY KEY,
            prescription_required TEXT NOT NULL
        );

        CREATE TABLE order_prescriptions (
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            submission_id INTEGER NOT NULL
        );

        CREATE TABLE prescription_submissions (
            submission_id INTEGER PRIMARY KEY,
            customer_id TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            cart_id INTEGER,
            verification_status TEXT NOT NULL
        );

        INSERT INTO order_items
        VALUES (1, 1, 100);

        INSERT INTO prescription_policies
        VALUES (100, 'FALSE');

        INSERT INTO orders
        VALUES (1, 'CUSTOMER_1', 'PENDING', 1);

        INSERT INTO payment_transactions
        VALUES (
            1,
            1,
            'order_test_123',
            NULL,
            50000,
            'INR',
            'PENDING'
        );
    """)

    conn.commit()
    conn.close()


def get_status(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row

    payment = conn.execute("""
        SELECT *
        FROM payment_transactions
        WHERE payment_record_id = 1
    """).fetchone()

    order = conn.execute("""
        SELECT *
        FROM orders
        WHERE order_id = 1
    """).fetchone()

    result = {
        "payment_status": payment["payment_status"],
        "payment_id": payment["razorpay_payment_id"],
        "order_status": order["order_status"]
    }

    conn.close()
    return result


def payment_payload(payment_id="pay_test_123"):
    return {
        "razorpay_order_id": "order_test_123",
        "razorpay_payment_id": payment_id,
        "razorpay_signature": "test_signature"
    }


def mock_payment(payment_id="pay_test_123"):
    return {
        "id": payment_id,
        "order_id": "order_test_123",
        "status": "captured",
        "amount": 50000,
        "currency": "INR"
    }


def run_tests():
    with tempfile.TemporaryDirectory() as directory:

        db_path = os.path.join(directory, "payment_test.db")
        setup_test_database(db_path)

        real_connect = sqlite3.connect

        def test_connect(database, *args, **kwargs):
            if os.path.abspath(os.fspath(database)) == os.path.abspath("data/pharmagent.db"):
                database = db_path

            return real_connect(database, *args, **kwargs)

        # Mock only external dependencies and the database path.
        with (
            patch("app.main.sqlite3.connect", side_effect=test_connect),
            patch(
                "app.main.verify_payment_signature",
                return_value=True
            ),
            patch(
                "app.services.payment_service.client.payment.fetch",
                return_value=mock_payment()
            )
        ):

            client = TestClient(app)

            # Create an authenticated test session without
            # modifying your real customer database.
            @app.get("/_test/payment_login")
            def test_login(request: __import__(
                "fastapi"
            ).Request):
                request.session.update(issue_customer_session("CUSTOMER_1"))
                return {"authenticated": True}

            client.get("/_test/payment_login")

            # TEST 1: First successful payment
            response = client.post(
                "/payments/verify",
                json=payment_payload()
            )

            assert response.status_code == 200, response.text
            assert response.json()["decision"] == "SUCCESS"

            status = get_status(db_path)

            assert status["payment_status"] == "SUCCESS"
            assert status["order_status"] == "READY_FOR_FULFILLMENT"
            assert status["payment_id"] == "pay_test_123"

            print("PASS: First payment verification")

            # TEST 2: Same payment retry
            response = client.post(
                "/payments/verify",
                json=payment_payload()
            )

            assert response.status_code == 200, response.text

            print("PASS: Same payment retry")

            # TEST 3: Different payment ID
            response = client.post(
                "/payments/verify",
                json=payment_payload("pay_different")
            )

            assert response.status_code == 409, response.text

            print("PASS: Different payment ID rejected")

            # TEST 4: Customer ownership
            client.cookies.clear()

            @app.get("/_test/payment_other_login")
            def other_login(request: __import__(
                "fastapi"
            ).Request):
                request.session.update(issue_customer_session("OTHER_CUSTOMER"))
                return {"authenticated": True}

            client.get("/_test/payment_other_login")

            response = client.post(
                "/payments/verify",
                json=payment_payload()
            )

            assert response.status_code == 403, response.text

            print("PASS: Other customer rejected")

            # TEST 5: Unauthenticated
            client.cookies.clear()

            response = client.post(
                "/payments/verify",
                json=payment_payload()
            )

            assert response.status_code == 401, response.text

            print("PASS: Unauthenticated request rejected")


            # TEST 6: Amount mismatch on a pending payment.

            client.cookies.clear()
            client.get("/_test/payment_login")

            with closing(real_connect(db_path)) as conn, conn:

                conn.execute("""
                    INSERT INTO orders
                    VALUES (2, 'CUSTOMER_1', 'PENDING', 2)
                """)

                conn.execute("""
                    INSERT INTO payment_transactions
                    VALUES (
                        2, 2, 'order_test_456',
                        NULL, 50000, 'INR', 'PENDING'
                    )
                """)

            pending_payload = {
                "razorpay_order_id": "order_test_456",
                "razorpay_payment_id": "pay_test_456",
                "razorpay_signature": "test_signature"
            }

            pending_payment = {
                "id": "pay_test_456",
                "order_id": "order_test_456",
                "status": "captured",
                "amount": 50000,
                "currency": "INR"
            }

            with patch(
                "app.services.payment_service.client.payment.fetch",
                return_value={
                    **pending_payment,
                    "amount": 99999
                }
            ):

                response = client.post(
                    "/payments/verify",
                    json=pending_payload
                )

            assert response.status_code == 400, response.text

            assert "amount mismatch" in response.text.lower()

            print("PASS: Payment amount mismatch rejected")

            # TEST 7: Currency mismatch.

            with patch(
                "app.services.payment_service.client.payment.fetch",
                return_value={
                    **pending_payment,
                    "currency": "USD"
                }
            ):

                response = client.post(
                    "/payments/verify",
                    json=pending_payload
                )

            assert response.status_code == 400, response.text

            assert "currency mismatch" in response.text.lower()

            print("PASS: Payment currency mismatch rejected")

            # TEST 8: Failed verification preserved state.

            status = get_status(db_path)

            assert status["payment_status"] == "SUCCESS"

            assert (
                status["order_status"]
                == "READY_FOR_FULFILLMENT"
            )

            assert status["payment_id"] == "pay_test_123"

            with closing(real_connect(db_path)) as conn, conn:

                pending = conn.execute("""
                    SELECT payment_status, razorpay_payment_id
                    FROM payment_transactions
                    WHERE payment_record_id = 2
                """).fetchone()

                assert pending == ("PENDING", None)

                count = conn.execute("""
                    SELECT COUNT(*)
                    FROM notifications
                    WHERE event_type = 'PAYMENT_SUCCESS'
                """).fetchone()[0]

                assert count == 1

            print("PASS: Failed verification preserved payment state")
            print("PASS: Payment notification queued only once")

    print("\nPAYMENT VERIFICATION INTEGRATION TEST PASSED")

def test_payment_transaction_rollback():
    """
    Verify that a database failure rolls back both
    payment and order updates.
    """

    import os
    import sqlite3
    import tempfile
    from unittest.mock import patch

    from fastapi import Request
    from fastapi.testclient import TestClient

    from app.main import app

    with tempfile.TemporaryDirectory() as directory:

        db_path = os.path.join(directory, "rollback_test.db")
        setup_test_database(db_path)

        # Simulate a database failure when updating orders.
        conn = sqlite3.connect(db_path)

        conn.execute("""
            CREATE TRIGGER fail_order_payment_update
            BEFORE UPDATE OF order_status ON orders
            WHEN NEW.order_status = 'READY_FOR_FULFILLMENT'
            BEGIN
                SELECT RAISE(ABORT, 'Simulated order update failure');
            END;
        """)

        conn.commit()
        conn.close()

        real_connect = sqlite3.connect

        def test_connect(database, *args, **kwargs):
            if os.path.abspath(os.fspath(database)) == os.path.abspath("data/pharmagent.db"):
                database = db_path

            return real_connect(database, *args, **kwargs)

        # Reuse a test session route if one already exists.
        # This route exists only in the test process.
        if not any(
            route.path == "/_test/rollback_login"
            for route in app.routes
        ):
            @app.get("/_test/rollback_login")
            def rollback_login(request: Request):
                request.session.update(issue_customer_session("CUSTOMER_1"))
                return {"authenticated": True}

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
            )
        ):

            client = TestClient(
                app,
                raise_server_exceptions=False
            )

            client.get("/_test/rollback_login")

            response = client.post(
                "/payments/verify",
                json=payment_payload()
            )

            # The injected database failure should prevent
            # the endpoint from completing successfully.
            assert response.status_code >= 500, response.text

        # Inspect the temporary database after the failure.
        status = get_status(db_path)

        assert status["payment_status"] == "PENDING"
        assert status["payment_id"] is None
        assert status["order_status"] == "PENDING"

        print("PASS: Payment transaction rolled back")
        print("PASS: Order remained PENDING")
        print("PASS: Payment remained PENDING")

if __name__ == "__main__":
    run_tests()
    test_payment_transaction_rollback()

    print("\nALL PAYMENT INTEGRATION TESTS PASSED")