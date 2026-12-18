import os
import sqlite3
import tempfile

from unittest.mock import patch

from fastapi import Request
from fastapi.testclient import TestClient

from app.main import app
from app.services.customer_session_service import issue_customer_session

from app.tests.test_payment_verification_integration import (
    setup_test_database,
    payment_payload,
    get_status
)


def run_tests():

    with tempfile.TemporaryDirectory() as directory:

        db_path = os.path.join(
            directory,
            "authorization_test.db"
        )

        setup_test_database(db_path)

        real_connect = sqlite3.connect

        def test_connect(database, *args, **kwargs):

            if os.path.abspath(os.fspath(database)) == os.path.abspath("data/pharmagent.db"):

                database = db_path

            return real_connect(
                database,
                *args,
                **kwargs
            )

        @app.get("/_test/payment_auth_owner")
        def owner_login(request: Request):

            request.session.update(issue_customer_session("CUSTOMER_1"))

            return {"authenticated": True}

        @app.get("/_test/payment_auth_other")
        def other_login(request: Request):

            request.session.update(issue_customer_session("OTHER_CUSTOMER"))

            return {"authenticated": True}

        with (
            patch(
                "app.main.sqlite3.connect",
                side_effect=test_connect
            ),
            patch(
                "app.main.verify_payment_signature",
                return_value=False
            ) as signature_check,
            patch(
                "app.services.payment_service.client.payment.fetch"
            ) as provider_fetch
        ):

            client = TestClient(app)

            try:

                # TEST 1: Unauthenticated request.

                response = client.post(
                    "/payments/verify",
                    json=payment_payload()
                )

                assert response.status_code == 401

                signature_check.assert_not_called()

                print("PASS: Unauthenticated payment blocked")

                # TEST 2: Another customer's payment.

                client.get("/_test/payment_auth_other")

                response = client.post(
                    "/payments/verify",
                    json=payment_payload()
                )

                assert response.status_code == 403

                signature_check.assert_not_called()

                print("PASS: Cross-customer payment blocked")

                # TEST 3: Correct customer, invalid signature.

                client.cookies.clear()

                client.get("/_test/payment_auth_owner")

                response = client.post(
                    "/payments/verify",
                    json=payment_payload()
                )

                assert response.status_code == 400

                signature_check.assert_called_once()

                assert "signature" in response.text.lower()

                print("PASS: Owner must provide valid signature")

                # TEST 4: Rejected requests never fetch payment.

                provider_fetch.assert_not_called()

                print("PASS: Unauthorized provider access blocked")

                # TEST 5: Database remains unchanged.

                status = get_status(db_path)

                assert status["payment_status"] == "PENDING"

                assert status["order_status"] == "PENDING"

                assert status["payment_id"] is None

                print("PASS: Rejected requests preserve database")

            finally:

                client.close()

    print("\nALL PAYMENT AUTHORIZATION TESTS PASSED")


if __name__ == "__main__":

    run_tests()