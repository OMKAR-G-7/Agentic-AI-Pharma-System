from contextlib import closing

from app.database.db import get_connection


DB_PATH = None


def start_payment_audit(order_id: int, customer_id: str) -> int:
    """
    Record that payment initialization is starting.
    Returns the audit_id.
    """

    with closing(get_connection(DB_PATH)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO payment_init_audit (
                    order_id,
                    customer_id,
                    status
                )
                VALUES (?, ?, 'INITIATED')
                """,
                (order_id, customer_id)
            )

            return cursor.lastrowid


def update_payment_audit(
    audit_id: int,
    customer_id: str,
    status: str,
    razorpay_order_id: str | None = None,
    error_message: str | None = None
):
    """
    Update an existing payment initialization audit record.
    """

    allowed_statuses = {
        "INITIATED",
        "EXTERNAL_CREATED",
        "LOCAL_SAVED",
        "FAILED",
        "RECONCILIATION_REQUIRED"
    }

    if status not in allowed_statuses:
        raise ValueError(f"Invalid payment audit status: {status}")

    with closing(get_connection(DB_PATH)) as conn:
        with conn:
            cursor = conn.execute(
                """
                UPDATE payment_init_audit
                SET
                    status = ?,
                    razorpay_order_id = COALESCE(
                        ?,
                        razorpay_order_id
                    ),
                    error_message = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE audit_id = ?
                  AND customer_id = ?
                """,
                (
                    status,
                    razorpay_order_id,
                    error_message,
                    audit_id,
                    customer_id
                )
            )

            if cursor.rowcount != 1:
                raise ValueError(
                    "Payment audit record not found or access denied."
                )


def get_payment_audit(audit_id: int, customer_id: str):
    """
    Retrieve one payment audit record belonging to the customer.
    """

    with closing(get_connection(DB_PATH)) as conn:
        row = conn.execute(
            """
            SELECT *
            FROM payment_init_audit
            WHERE audit_id = ?
              AND customer_id = ?
            """,
            (audit_id, customer_id)
        ).fetchone()

        return dict(row) if row else None

def finalize_reconciled_payment_audit(
    audit_id: int,
    order_id: int,
    customer_id: str,
    razorpay_order_id: str
):
    """
    Atomically finalize a reconciled payment audit.

    Only succeeds when:
    - Audit belongs to the customer and order.
    - Audit is EXTERNAL_CREATED.
    - Razorpay order IDs match.
    - Order is PENDING.
    - Payment transaction is PENDING.
    - Cart is CHECKED_OUT.

    Does not mark any payment as successful.
    """

    with closing(get_connection(DB_PATH)) as conn:
        with conn:

            cursor = conn.execute(
                """
                UPDATE payment_init_audit
                SET
                    status = 'LOCAL_SAVED',
                    error_message = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE audit_id = ?
                  AND order_id = ?
                  AND customer_id = ?
                  AND status = 'EXTERNAL_CREATED'
                  AND razorpay_order_id = ?
                  AND EXISTS (
                      SELECT 1
                      FROM orders o
                      JOIN carts c
                        ON c.cart_id = o.cart_id
                       AND c.customer_id = o.customer_id
                      JOIN payment_transactions p
                        ON p.order_id = o.order_id
                      WHERE o.order_id = ?
                        AND o.customer_id = ?
                        AND o.order_status = 'PENDING'
                        AND c.status = 'CHECKED_OUT'
                        AND p.payment_status = 'PENDING'
                        AND p.razorpay_order_id = ?
                        AND NOT EXISTS (
                            SELECT 1 FROM payment_reconciliation_holds h
                            WHERE h.order_id = o.order_id OR h.cart_id = o.cart_id
                        )
                  )
                """,
                (
                    audit_id,
                    order_id,
                    customer_id,
                    razorpay_order_id,
                    order_id,
                    customer_id,
                    razorpay_order_id
                )
            )

            if cursor.rowcount != 1:
                raise ValueError(
                    "Payment audit reconciliation conditions "
                    "are no longer satisfied."
                )
