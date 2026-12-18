import sqlite3
import tempfile

from contextlib import closing
from unittest.mock import patch

from app.services import payment_recovery_service
from app.services import payment_init_audit_service

from app.tests.test_payment_audit_failure_integration import (
    create_test_database,
    create_test_order,
)


# ============================================================
# DATABASE CONNECTION
# ============================================================

def get_test_connection(db_path):
    """
    Create a connection to the temporary test database.
    The caller must close this connection.
    """

    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# ============================================================
# DATABASE HELPERS
# ============================================================

def get_audit_status(db_path, audit_id):

    with closing(get_test_connection(db_path)) as conn:

        row = conn.execute(
            """
            SELECT status
            FROM payment_init_audit
            WHERE audit_id = ?
            """,
            (audit_id,)
        ).fetchone()

        assert row is not None, "Audit record not found."

        return row["status"]


def get_payment_status(db_path, order_id):

    with closing(get_test_connection(db_path)) as conn:

        row = conn.execute(
            """
            SELECT payment_status
            FROM payment_transactions
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchone()

        assert row is not None, "Payment record not found."

        return row["payment_status"]


def get_order_status(db_path, order_id):

    with closing(get_test_connection(db_path)) as conn:

        row = conn.execute(
            """
            SELECT order_status
            FROM orders
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchone()

        assert row is not None, "Order not found."

        return row["order_status"]


# ============================================================
# MAIN TEST
# ============================================================

def run_tests():

    print("\nStarting payment audit reconciliation tests...\n")

    # TemporaryDirectory removes files after all connections close.
    with tempfile.TemporaryDirectory(
    ignore_cleanup_errors=True
) as temp_dir:

        # ----------------------------------------------------
        # Create temporary database
        # ----------------------------------------------------

        db_path = create_test_database(temp_dir)

        test_data = create_test_order(db_path)

        customer_id = test_data["customer_id"]
        cart_id = test_data["cart_id"]
        order_id = test_data["order_id"]
        razorpay_order_id = test_data["razorpay_order_id"]

        # ----------------------------------------------------
        # Prepare test payment and audit records
        # ----------------------------------------------------

        with closing(get_test_connection(db_path)) as conn:

            with conn:

                conn.execute(
                    """
                    INSERT INTO payment_transactions (
                        order_id,
                        razorpay_order_id,
                        amount,
                        currency,
                        payment_status
                    )
                    VALUES (?, ?, ?, 'INR', 'PENDING')
                    """,
                    (
                        order_id,
                        razorpay_order_id,
                        10000
                    )
                )

                cursor = conn.execute(
                    """
                    INSERT INTO payment_init_audit (
                        order_id,
                        customer_id,
                        razorpay_order_id,
                        status
                    )
                    VALUES (?, ?, ?, 'EXTERNAL_CREATED')
                    """,
                    (
                        order_id,
                        customer_id,
                        razorpay_order_id
                    )
                )

                audit_id = cursor.lastrowid

        # ----------------------------------------------------
        # Mock Razorpay order
        # ----------------------------------------------------

        external_order = {
            "razorpay_order_id": razorpay_order_id,
            "amount": 10000,
            "currency": "INR",
            "receipt": f"PA-ORDER-{order_id}",
            "status": "created",
            "amount_paid": 0,
            "amount_due": 10000
        }

        # ----------------------------------------------------
        # Redirect recovery service to temporary database
        # ----------------------------------------------------

        def test_get_connection():

            conn = get_test_connection(db_path)

            print(
                "DEBUG: Recovery database connection opened:",
                id(conn)
            )

            return conn

        with (
            patch.object(
                payment_recovery_service,
                "get_connection",
                side_effect=test_get_connection
            ),

            patch.object(
                payment_init_audit_service,
                "DB_PATH",
                db_path
            ),

            patch.object(
                payment_recovery_service,
                "fetch_razorpay_order",
                return_value=external_order
            ) as mock_fetch
        ):

            # =================================================
            # TEST 1: SUCCESSFUL RECONCILIATION
            # =================================================

            print("TEST 1: Successful reconciliation")

            result = (
                payment_recovery_service
                .reconcile_payment_audit(
                    cart_id=cart_id,
                    customer_id=customer_id
                )
            )

            assert result["status"] == "LOCAL_SAVED"
            assert result["reconciled"] is True

            assert get_audit_status(
                db_path,
                audit_id
            ) == "LOCAL_SAVED"

            assert get_payment_status(
                db_path,
                order_id
            ) == "PENDING"

            assert get_order_status(
                db_path,
                order_id
            ) == "PENDING"

            mock_fetch.assert_called_once_with(
                razorpay_order_id
            )

            print("PASS: Payment audit reconciled successfully")
            print("PASS: Order remains PENDING")
            print("PASS: Payment remains PENDING")
            print("PASS: Razorpay order verified\n")

            # =================================================
            # TEST 2: IDEMPOTENT RECONCILIATION
            # =================================================

            print("TEST 2: Repeated reconciliation")

            second_result = (
                payment_recovery_service
                .reconcile_payment_audit(
                    cart_id=cart_id,
                    customer_id=customer_id
                )
            )

            assert second_result["status"] == "LOCAL_SAVED"
            assert second_result["reconciled"] is False

            assert get_audit_status(
                db_path,
                audit_id
            ) == "LOCAL_SAVED"

            # No additional Razorpay verification is needed
            # because the audit is already finalized.
            assert mock_fetch.call_count == 1

            print("PASS: Repeated reconciliation is idempotent\n")

            # A hold added after gateway verification must still block finalization.
            with closing(get_test_connection(db_path)) as conn, conn:
                conn.execute("""
                    UPDATE payment_init_audit SET status = 'EXTERNAL_CREATED'
                    WHERE audit_id = ?
                """, (audit_id,))

            resume_existing_payment = payment_recovery_service.resume_existing_payment

            def add_hold_after_payment_resume(**kwargs):
                payment = resume_existing_payment(**kwargs)
                with closing(get_test_connection(db_path)) as conn, conn:
                    conn.execute("""
                        INSERT INTO payment_reconciliation_holds (cart_id, order_id, reason)
                        VALUES (?, ?, 'Reconciliation hold added after verification')
                    """, (cart_id, order_id))
                return payment

            with patch.object(
                payment_recovery_service, "resume_existing_payment",
                side_effect=add_hold_after_payment_resume,
            ):
                try:
                    payment_recovery_service.reconcile_payment_audit(
                        cart_id=cart_id, customer_id=customer_id,
                    )
                except ValueError as error:
                    assert "conditions are no longer satisfied" in str(error)
                else:
                    raise AssertionError("Audit reconciled despite a reconciliation hold.")

            assert mock_fetch.call_count == 2
            assert get_audit_status(db_path, audit_id) == "EXTERNAL_CREATED"
            assert get_payment_status(db_path, order_id) == "PENDING"
            assert get_order_status(db_path, order_id) == "PENDING"
            with closing(get_test_connection(db_path)) as conn, conn:
                conn.execute("DELETE FROM payment_reconciliation_holds WHERE cart_id = ?", (cart_id,))
            print("PASS: A late reconciliation hold blocks audit finalization\n")

            # =================================================
            # TEST 3: INVALID PAYMENT STATE
            # =================================================

            print("TEST: Invalid payment state")

            # Restore the incomplete audit state and change
            # payment status to SUCCESS.
            with closing(get_test_connection(db_path)) as conn:

                with conn:

                    conn.execute(
                        """
                        UPDATE payment_init_audit
                        SET status = 'EXTERNAL_CREATED'
                        WHERE audit_id = ?
                        """,
                        (audit_id,)
                    )

                    conn.execute(
                        """
                        UPDATE payment_transactions
                        SET payment_status = 'SUCCESS'
                        WHERE order_id = ?
                        """,
                        (order_id,)
                    )

            try:

                payment_recovery_service.reconcile_payment_audit(
                    cart_id=cart_id,
                    customer_id=customer_id
                )

            except ValueError:

                print(
                    "PASS: Invalid payment state blocks reconciliation"
                )

            else:

                raise AssertionError(
                    "Reconciliation should have been blocked."
                )

            assert get_audit_status(
                db_path,
                audit_id
            ) == "EXTERNAL_CREATED"

            assert get_payment_status(
                db_path,
                order_id
            ) == "SUCCESS"

            print("PASS: Invalid audit remains unchanged\n")

        # All patched services have finished here.
        # All SQLite connections have been closed.

    # Temporary database is deleted here.

    print("=" * 55)
    print("PAYMENT AUDIT RECONCILIATION TESTS PASSED")
    print("=" * 55)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    run_tests()
