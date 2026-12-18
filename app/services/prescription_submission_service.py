from pathlib import Path
from datetime import date
from app.database.db import DB_PATH, get_connection
from app.services.auth_service import get_customer_role
from app.services.refund_service import queue_refund
from app.services.notification_service import queue_notification

def submit_prescription(
    customer_id: str,
    product_id: int,
    file_path: str,
    cart_id: int | None = None
):
    if not customer_id or product_id <= 0 or not file_path:
        raise ValueError("Invalid prescription submission details.")

    conn = get_connection(DB_PATH)

    try:
        cursor = conn.cursor()

        # Verify customer
        cursor.execute(
            "SELECT customer_id FROM customers WHERE customer_id = ?",
            (customer_id,)
        )

        if cursor.fetchone() is None:
            raise ValueError("Customer does not exist.")

        # Verify active medicine
        cursor.execute("""
            SELECT product_id
            FROM medicines
            WHERE product_id = ? AND is_active = 1
        """, (product_id,))

        if cursor.fetchone() is None:
            raise ValueError("Medicine not found or inactive.")

        # Verify cart ownership when cart_id is provided
        # Verify cart ownership and medicine membership
        if cart_id is not None:

            cursor.execute("""
                SELECT cart_id
                FROM carts
                WHERE cart_id = ?
                AND customer_id = ?
                AND status = 'ACTIVE'
            """, (cart_id, customer_id))

            if cursor.fetchone() is None:
                raise ValueError(
                    "Active cart does not belong to this customer."
                )

            # Verify that the prescribed medicine exists in the cart
            cursor.execute("""
                SELECT product_id
                FROM cart_items
                WHERE cart_id = ?
                AND product_id = ?
                AND quantity > 0
            """, (cart_id, product_id))

            if cursor.fetchone() is None:
                raise ValueError(
                    "The selected medicine is not present in this cart."
                )

        cursor.execute("""
            INSERT INTO prescription_submissions (
                customer_id,
                product_id,
                cart_id,
                file_path,
                verification_status
            )
            VALUES (?, ?, ?, ?, 'SUBMITTED')
        """, (customer_id, product_id, cart_id, file_path))

        submission_id = cursor.lastrowid

        queue_notification(
            conn=conn,
            event_key=f"prescription:{submission_id}:uploaded",
            customer_id=customer_id,
            event_type="PRESCRIPTION_UPLOADED",
            submission_id=submission_id
        )

        conn.commit()

        return {
            "submission_id": submission_id,
            "customer_id": customer_id,
            "product_id": product_id,
            "cart_id": cart_id,
            "verification_status": "SUBMITTED",
            "message": "Prescription submitted for review."
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

def review_prescription(
    submission_id: int,
    reviewer_id: str,
    decision: str,
    review_notes: str,
    valid_until: str | None = None,
    authorized_quantity: int | None = None
):
    if submission_id <= 0:
        raise ValueError("Invalid submission ID.")

    if not reviewer_id or not reviewer_id.strip():
        raise ValueError("Reviewer identity is required.")

    reviewer_id = reviewer_id.strip()

    if get_customer_role(reviewer_id) != "PHARMACIST":
        raise ValueError(
            "Only an authorized pharmacist can review prescriptions."
        )

    if decision not in ("APPROVED", "REJECTED"):
        raise ValueError("Decision must be APPROVED or REJECTED.")

    if not review_notes or not review_notes.strip():
        raise ValueError("Review notes are required.")

    if decision == "APPROVED":

        if valid_until is None:
            raise ValueError(
                "Prescription expiry date is required for approval."
            )

        if authorized_quantity is None:
            raise ValueError(
                "Authorized quantity is required for approval."
            )

        if (
            isinstance(authorized_quantity, bool)
            or not isinstance(authorized_quantity, int)
            or authorized_quantity <= 0
        ):
            raise ValueError(
                "Authorized quantity must be a positive integer."
            )

        try:
            expiry = date.fromisoformat(valid_until)
        except (ValueError, TypeError):
            raise ValueError(
                "Expiry date must use YYYY-MM-DD format."
            )

        if expiry < date.today():
            raise ValueError(
                "Prescription expiry date cannot be in the past."
            )

    else:
        # Rejected prescriptions must not retain authorization.
        if valid_until is not None or authorized_quantity is not None:
            raise ValueError(
                "Rejected prescriptions cannot have authorization details."
            )

        expiry = None

    conn = get_connection(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute("""
            UPDATE prescription_submissions
            SET
                verification_status = ?,
                reviewed_by = ?,
                review_notes = ?,
                reviewed_at = CURRENT_TIMESTAMP,
                valid_until = ?,
                authorized_quantity = ?,
                used_quantity = 0
            WHERE submission_id = ?
              AND verification_status IN (
                  'SUBMITTED',
                  'UNDER_REVIEW'
              )
        """, (
            decision,
            reviewer_id,
            review_notes.strip(),
            expiry.isoformat() if expiry else None,
            authorized_quantity if decision == "APPROVED" else None,
            submission_id
        ))

        if cursor.rowcount != 1:
            raise ValueError(
                "Submission not found or already reviewed."
            )

        cursor.execute("""
            SELECT *
            FROM prescription_submissions
            WHERE submission_id = ?
        """, (submission_id,))

        result = dict(cursor.fetchone())

        queued_refunds = []

        if decision == "REJECTED":

            linked_orders = conn.execute("""
                SELECT DISTINCT
                    o.order_id,
                    o.order_status
                FROM order_prescriptions op
                JOIN orders o
                    ON o.order_id = op.order_id
                WHERE op.submission_id = ?
                  AND o.customer_id = ?
                  AND o.order_status IN (
                      'PENDING',
                      'PAID',
                      'PENDING_PRESCRIPTION_REVIEW',
                      'PAYMENT_REVIEW_REQUIRED'
                  )
            """, (
                submission_id,
                result["customer_id"]
            )).fetchall()

            for order in linked_orders:

                payments = conn.execute("""
                    SELECT payment_status
                    FROM payment_transactions
                    WHERE order_id = ?
                """, (order["order_id"],)).fetchall()

                if (
                    len(payments) == 1
                    and payments[0]["payment_status"] == "SUCCESS"
                ):

                    refund = queue_refund(
                        conn=conn,
                        order_id=order["order_id"],
                        reason="Prescription rejected by pharmacist."
                    )

                    queued_refunds.append({
                        "refund_id": refund["refund_id"],
                        "order_id": refund["order_id"],
                        "refund_status": refund["refund_status"]
                    })

                elif (
                    len(payments) > 1
                    or order["order_status"] != "PENDING"
                ):

                    conn.execute("""
                        UPDATE orders
                        SET order_status = 'PAYMENT_REVIEW_REQUIRED'
                        WHERE order_id = ?
                    """, (order["order_id"],))


        if decision == "APPROVED":

            linked_orders = conn.execute("""
                SELECT DISTINCT o.order_id
                FROM order_prescriptions op
                JOIN orders o
                    ON o.order_id = op.order_id
                WHERE op.submission_id = ?
                  AND o.customer_id = ?
                  AND o.order_status = 'PENDING_PRESCRIPTION_REVIEW'
            """, (
                submission_id,
                result["customer_id"]
            )).fetchall()

            for order in linked_orders:

                remaining = conn.execute("""
                    SELECT COUNT(*) AS total
                    FROM order_prescriptions op
                    LEFT JOIN prescription_submissions ps
                        ON ps.submission_id = op.submission_id
                    WHERE op.order_id = ?
                      AND (
                          ps.submission_id IS NULL
                          OR ps.verification_status != 'APPROVED'
                      )
                """, (order["order_id"],)).fetchone()

                if remaining["total"] == 0:

                    conn.execute("""
                        UPDATE orders
                        SET order_status = 'READY_FOR_FULFILLMENT'
                        WHERE order_id = ?
                          AND order_status = 'PENDING_PRESCRIPTION_REVIEW'

                          AND (
                              SELECT COUNT(*)
                              FROM payment_transactions pt
                              WHERE pt.order_id = orders.order_id
                          ) = 1

                          AND EXISTS (
                              SELECT 1
                              FROM payment_transactions pt
                              WHERE pt.order_id = orders.order_id
                                AND pt.payment_status = 'SUCCESS'
                                AND pt.razorpay_payment_id IS NOT NULL
                                AND pt.currency = 'INR'
                                AND pt.amount = ROUND(
                                    orders.total_amount * 100
                                )
                          )

                          AND NOT EXISTS (
                              SELECT 1
                              FROM refunds r
                              WHERE r.order_id = orders.order_id
                          )
                    """, (order["order_id"],))

        queue_notification(
            conn=conn,
            event_key=f"prescription:{submission_id}:{decision.lower()}",
            customer_id=result["customer_id"],
            event_type=f"PRESCRIPTION_{decision}",
            submission_id=submission_id
        )

        conn.commit()

        return {
            "success": True,
            "submission": result,
            "queued_refunds": queued_refunds,
            "message": (
                f"Prescription {decision.lower()} successfully."
            )
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

def get_customer_prescriptions(customer_id: str):

    if not customer_id:
        raise ValueError("Customer ID is required.")

    conn = get_connection(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                submission.submission_id,
                submission.product_id,
                medicine.product_name,
                submission.cart_id,
                submission.verification_status,
                submission.submitted_at,
                submission.reviewed_at,
                submission.review_notes,
                submission.valid_until,
                submission.authorized_quantity,
                submission.used_quantity
            FROM prescription_submissions AS submission
            LEFT JOIN medicines AS medicine ON medicine.product_id = submission.product_id
            WHERE submission.customer_id = ?
            ORDER BY submission.submitted_at DESC, submission.submission_id DESC
        """, (customer_id,))

        submissions = [
            dict(row) for row in cursor.fetchall()
        ]

        return {
            "customer_id": customer_id,
            "total_submissions": len(submissions),
            "submissions": submissions
        }

    finally:
        conn.close()


def get_applicable_prescription(
    customer_id: str,
    product_id: int,
    cart_id: int
):
    """
    Find the most recent applicable prescription submission.

    A submission applies when:
    - Customer matches
    - Product matches
    - Cart matches, or submission is not cart-specific
    """

    if not customer_id or product_id <= 0 or cart_id <= 0:
        raise ValueError("Invalid prescription lookup details.")

    conn = get_connection(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                submission_id,
                customer_id,
                product_id,
                cart_id,
                verification_status,
                reviewed_by,
                reviewed_at,
                submitted_at
            FROM prescription_submissions
            WHERE customer_id = ?
              AND product_id = ?
              AND (cart_id = ? OR cart_id IS NULL)
            ORDER BY submitted_at DESC, submission_id DESC
            LIMIT 1
        """, (
            customer_id,
            product_id,
            cart_id
        ))

        row = cursor.fetchone()

        return dict(row) if row else None

    finally:
        conn.close()
