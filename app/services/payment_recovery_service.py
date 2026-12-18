from contextlib import closing

from app.database.db import get_connection as open_connection
from app.services.money import rupees_to_paise
from app.services.payment_service import (
    fetch_razorpay_order,
    KEY_ID
)
from app.services.payment_init_audit_service import (
    finalize_reconciled_payment_audit
)
from app.services.reconciliation_guard_service import ensure_no_reconciliation_hold

DB_PATH = None


def get_connection():
    return open_connection(DB_PATH)


def inspect_payment_recovery(cart_id: int, customer_id: str):
    """
    Read-only inspection of existing orders and payment records.

    Does not:
    - Create orders
    - Create Razorpay orders
    - Modify payment statuses
    - Reopen carts
    """

    with closing(get_connection()) as conn:

        cart = conn.execute("""
            SELECT cart_id, customer_id, status
            FROM carts
            WHERE cart_id = ?
              AND customer_id = ?
        """, (cart_id, customer_id)).fetchone()

        if cart is None:
            raise ValueError(
                "Cart not found for this customer."
            )

        orders = conn.execute("""
            SELECT
                order_id,
                order_status,
                total_amount,
                created_at
            FROM orders
            WHERE cart_id = ?
              AND customer_id = ?
            ORDER BY order_id DESC
        """, (cart_id, customer_id)).fetchall()

        if not orders:
            return {
                "decision": "NO_ORDER",
                "cart_id": cart_id,
                "cart_status": cart["status"],
                "order_id": None,
                "message": "No existing order found."
            }

        # Never automatically select an order when historical
        # duplicates exist.
        if len(orders) > 1:
            return {
                "decision": "MANUAL_RECONCILIATION_REQUIRED",
                "cart_id": cart_id,
                "cart_status": cart["status"],
                "order_ids": [
                    order["order_id"] for order in orders
                ],
                "message": (
                    "Multiple orders exist for this cart. "
                    "Payment reconciliation is required."
                )
            }

        order = orders[0]

        payments = conn.execute("""
            SELECT
                payment_record_id,
                razorpay_order_id,
                amount,
                currency,
                payment_status
            FROM payment_transactions
            WHERE order_id = ?
            ORDER BY payment_record_id DESC
        """, (order["order_id"],)).fetchall()

        if len(payments) > 1:
            return {
                "decision": "MANUAL_RECONCILIATION_REQUIRED",
                "cart_id": cart_id,
                "order_id": order["order_id"],
                "message": (
                    "Multiple payment records exist for this order."
                )
            }

        if order["order_status"] in {
            "PAID",
            "PENDING_PRESCRIPTION_REVIEW",
            "PROCESSING",
            "COMPLETED",
            "REFUND_PENDING",
            "REFUND_INITIATED",
            "REFUNDED",
        }:
            return {
                "decision": "ALREADY_PAID",
                "cart_id": cart_id,
                "order_id": order["order_id"],
                "message": "Order is already marked as paid."
            }

        if not payments:
            return {
                "decision": "PAYMENT_RECORD_MISSING",
                "cart_id": cart_id,
                "order_id": order["order_id"],
                "order_status": order["order_status"],
                "message": (
                    "Order exists without a payment record. "
                    "Reconcile with Razorpay before retrying."
                )
            }

        payment = payments[0]

        if payment["payment_status"] in {"SUCCESS", "REFUNDED"}:
            return {
                "decision": "MANUAL_RECONCILIATION_REQUIRED",
                "cart_id": cart_id,
                "order_id": order["order_id"],
                "message": (
                    "Payment is successful but order is not PAID."
                )
            }

        if (
            order["order_status"] == "PENDING"
            and payment["payment_status"] == "PENDING"
            and cart["status"] == "CHECKED_OUT"
        ):
            return {
                "decision": "EXISTING_PAYMENT_FOUND",
                "cart_id": cart_id,
                "order_id": order["order_id"],
                "razorpay_order_id": payment["razorpay_order_id"],
                "amount": payment["amount"],
                "currency": payment["currency"],
                "message": (
                    "Existing pending payment record found. "
                    "Verify its current Razorpay status before reuse."
                )
            }

        return {
            "decision": "MANUAL_RECONCILIATION_REQUIRED",
            "cart_id": cart_id,
            "order_id": order["order_id"],
            "message": (
                "Order and payment states require reconciliation."
            )
        }


def ensure_order_prescriptions_payable(conn, order_id: int):

    items = conn.execute("""
        SELECT
            oi.product_id,
            pp.prescription_required,
            op.submission_id,
            ps.submission_id AS valid_submission_id,
            ps.verification_status,
            ps.valid_until,
            ps.authorized_quantity,
            ps.used_quantity,
            oi.quantity
        FROM order_items oi
        JOIN orders o
            ON o.order_id = oi.order_id
        LEFT JOIN prescription_policies pp
            ON pp.product_id = oi.product_id
        LEFT JOIN order_prescriptions op
            ON op.order_id = oi.order_id
            AND op.product_id = oi.product_id
        LEFT JOIN prescription_submissions ps
            ON ps.submission_id = op.submission_id
            AND ps.customer_id = o.customer_id
            AND ps.product_id = oi.product_id
            AND (
                ps.cart_id = o.cart_id
                OR ps.cart_id IS NULL
            )
        WHERE oi.order_id = ?
    """, (order_id,)).fetchall()

    if not items:
        raise ValueError("Order contains no items.")

    for item in items:

        policy = item["prescription_required"]

        if policy not in {"TRUE", "FALSE"}:
            raise ValueError("Prescription policy is unverified.")

        if policy == "FALSE" and item["submission_id"] is None:
            continue

        if item["valid_submission_id"] is None:
            raise ValueError("Valid prescription association missing.")

        status = item["verification_status"]

        if status not in {
            "SUBMITTED",
            "PENDING",
            "UNDER_REVIEW",
            "PENDING_REVIEW",
            "APPROVED"
        }:
            raise ValueError(
                "Prescription is no longer eligible for payment."
            )

        if status == "APPROVED":

            valid_date = conn.execute("""
                SELECT date(?) >= date('now', '+05:30')
            """, (item["valid_until"],)).fetchone()[0]

            if not valid_date:
                raise ValueError("Prescription expired or validity missing.")

            authorized = item["authorized_quantity"]
            used = item["used_quantity"]

            if (
                authorized is None
                or used is None
                or used < 0
                or authorized - used < item["quantity"]
            ):
                raise ValueError(
                    "Insufficient authorized prescription quantity."
                )


def resume_existing_payment(cart_id: int, customer_id: str):
    """
    Verify an existing payment session before allowing reuse.

    Read-only:
    - Does not create orders
    - Does not capture payments
    - Does not update payment statuses
    """

    recovery = inspect_payment_recovery(
        cart_id=cart_id,
        customer_id=customer_id
    )

    if recovery["decision"] != "EXISTING_PAYMENT_FOUND":
        raise ValueError(
            "Payment cannot be resumed: "
            + recovery["decision"]
        )

    order_id = recovery["order_id"]
    razorpay_order_id = recovery["razorpay_order_id"]

    # Recheck the internal order and payment record.
    with closing(get_connection()) as conn:

        row = conn.execute("""
            SELECT
                o.order_status,
                o.total_amount,
                c.status AS cart_status,
                p.payment_status,
                p.amount,
                p.currency,
                p.razorpay_order_id
            FROM orders o
            JOIN carts c
                ON c.cart_id = o.cart_id
               AND c.customer_id = o.customer_id
            JOIN payment_transactions p
                ON p.order_id = o.order_id
            WHERE o.order_id = ?
              AND o.cart_id = ?
              AND o.customer_id = ?
              AND p.razorpay_order_id = ?
        """, (
            order_id,
            cart_id,
            customer_id,
            razorpay_order_id
        )).fetchone()

        if row is None:
            raise ValueError(
                "Payment record is missing or inconsistent."
            )

        if (
            row["order_status"] != "PENDING"
            or row["cart_status"] != "CHECKED_OUT"
            or row["payment_status"] != "PENDING"
        ):
            raise ValueError(
                "Payment is no longer eligible for resumption."
            )

        ensure_no_reconciliation_hold(conn, order_id, cart_id)
        ensure_order_prescriptions_payable(conn, order_id)
        expected_paise = rupees_to_paise(row["total_amount"])

        if (
            row["amount"] != expected_paise
            or row["currency"] != "INR"
        ):
            raise ValueError(
                "Local payment amount or currency mismatch."
            )

    # Fetch the current state from Razorpay.
    external = fetch_razorpay_order(razorpay_order_id)

    if external["razorpay_order_id"] != razorpay_order_id:
        raise ValueError("Razorpay order ID mismatch.")

    if external["amount"] != expected_paise:
        raise ValueError("Razorpay amount mismatch.")

    if external["currency"] != "INR":
        raise ValueError("Razorpay currency mismatch.")

    if external["receipt"] != f"PA-ORDER-{order_id}":
        raise ValueError("Razorpay receipt mismatch.")

    # Only resume an unpaid order with no recorded payment.
    # Other statuses require reconciliation.
    if external["status"] != "created":
        raise ValueError(
            "Razorpay order requires payment reconciliation."
        )

    if external["amount_paid"] != 0:
        raise ValueError(
            "Razorpay reports an existing payment amount."
        )

    if external["amount_due"] != expected_paise:
        raise ValueError(
            "Razorpay remaining amount mismatch."
        )

    # Recheck local state after the external API call.
    # This narrows the race window but does not eliminate
    # changes occurring immediately after the response.
    latest = inspect_payment_recovery(
        cart_id=cart_id,
        customer_id=customer_id
    )

    if (
        latest["decision"] != "EXISTING_PAYMENT_FOUND"
        or latest["order_id"] != order_id
        or latest["razorpay_order_id"] != razorpay_order_id
        or latest["amount"] != expected_paise
        or latest["currency"] != "INR"
    ):
        raise ValueError(
            "Payment state changed during verification."
        )

    with closing(get_connection()) as conn:

        ensure_no_reconciliation_hold(conn, order_id, cart_id)
        ensure_order_prescriptions_payable(conn, order_id)

    return {
        "order_id": order_id,
        "razorpay_order_id": razorpay_order_id,
        "amount": expected_paise,
        "currency": "INR",
        "key_id": KEY_ID,
        "reused": True
    }


def reconcile_payment_audit(
    cart_id: int,
    customer_id: str
):
    """
    Reconcile an incomplete payment initialization audit.

    Does not:
    - Create orders
    - Create Razorpay orders
    - Mark payments successful
    - Reopen carts
    """

    recovery = inspect_payment_recovery(
        cart_id=cart_id,
        customer_id=customer_id
    )

    if recovery["decision"] != "EXISTING_PAYMENT_FOUND":
        raise ValueError(
            "Payment audit cannot be reconciled: "
            + recovery["decision"]
        )

    order_id = recovery["order_id"]
    razorpay_order_id = recovery["razorpay_order_id"]

    # Check the latest audit record.
    with closing(get_connection()) as conn:

        audit = conn.execute("""
            SELECT
                audit_id,
                status,
                razorpay_order_id
            FROM payment_init_audit
            WHERE order_id = ?
              AND customer_id = ?
            ORDER BY audit_id DESC
            LIMIT 1
        """, (
            order_id,
            customer_id
        )).fetchone()

        if audit is None:
            raise ValueError(
                "Payment initialization audit not found."
            )

        if audit["status"] == "LOCAL_SAVED":
            return {
                "order_id": order_id,
                "audit_id": audit["audit_id"],
                "status": "LOCAL_SAVED",
                "reconciled": False,
                "message": "Audit is already up to date."
            }

        if audit["status"] != "EXTERNAL_CREATED":
            raise ValueError(
                "Audit requires manual reconciliation."
            )

        if audit["razorpay_order_id"] != razorpay_order_id:
            raise ValueError(
                "Audit and payment Razorpay IDs do not match."
            )

        audit_id = audit["audit_id"]

    # Existing payment resumption already verifies:
    # - Local payment status
    # - Amount and currency
    # - Razorpay order ID
    # - Razorpay receipt
    # - Razorpay unpaid status
    # - Local state after external verification
    resume_existing_payment(
        cart_id=cart_id,
        customer_id=customer_id
    )

    # Update the audit only after successful verification.
    finalize_reconciled_payment_audit(
        audit_id=audit_id,
        order_id=order_id,
        customer_id=customer_id,
        razorpay_order_id=razorpay_order_id,
    )

    return {
        "order_id": order_id,
        "audit_id": audit_id,
        "status": "LOCAL_SAVED",
        "reconciled": True,
        "message": (
            "Payment initialization audit reconciled."
        )
    }
