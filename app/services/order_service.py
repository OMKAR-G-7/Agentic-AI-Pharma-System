from contextlib import closing

from app.database.db import get_connection as open_connection
from app.services.cart_service import get_checkout_snapshot
from app.services.checkout_validation_service import validate_payment_eligibility
from app.services.money import rupees_to_paise

DB_PATH = None


def get_connection():
    return open_connection(DB_PATH, timeout=5)


def create_order_from_cart(
    cart_id: int,
    customer_id: str,
    expected_snapshot: dict,
    expected_delivery_address: str | None = None
):

    with closing(get_connection()) as conn:
        with conn:

            cursor = conn.cursor()

            # Acquire SQLite write lock before checkout validation.
            cursor.execute("BEGIN IMMEDIATE")

                        # Block carts requiring payment reconciliation.

            hold = cursor.execute("""
                SELECT cart_id
                FROM payment_reconciliation_holds
                WHERE cart_id = ?
            """, (cart_id,)).fetchone()

            if hold:

                raise ValueError(
                    "This cart requires payment reconciliation."
                )

            # Validate payment eligibility before creating the order.
            # Prescription submission permits payment, not dispensing.
            validation = validate_payment_eligibility(
                cart_id=cart_id,
                customer_id=customer_id
            )

            if validation["payment_decision"] != "PAYMENT_ALLOWED":
                raise ValueError(
                    "Payment blocked: "
                    + validation.get(
                        "payment_message",
                        "Inventory or prescription requirements are incomplete."
                    )
                )

            pending_prescription_review = validation.get(
                "pending_prescription_review",
                False
            )

            # Verify cart
            cursor.execute("""
                SELECT *
                FROM carts
                WHERE cart_id = ?
                AND customer_id = ?
                AND status = 'ACTIVE'
            """, (cart_id, customer_id))

            cart = cursor.fetchone()

            if cart is None:
                raise ValueError("Active cart not found for this customer.")

            # Retrieve cart items
            cursor.execute("""
                SELECT
                    ci.product_id,
                    ci.quantity,
                    m.product_name,
                    m.price_inr AS price
                FROM cart_items ci
                JOIN medicines m
                    ON ci.product_id = m.product_id
                WHERE ci.cart_id = ?
            """, (cart_id,))

            items = [dict(row) for row in cursor.fetchall()]

            if not items:
                raise ValueError("Cannot checkout an empty cart.")

            total_paise = 0
            for item in items:
                unit_paise = rupees_to_paise(item["price"])
                total_paise += unit_paise * item["quantity"]
                item["price"] = unit_paise / 100
            total_amount = total_paise / 100

            current_snapshot = get_checkout_snapshot({
                "cart_id": cart_id,
                "items": items,
                "total_amount": total_amount
            })

            if current_snapshot != expected_snapshot:

                raise ValueError(
                    "Your cart or medicine prices have changed. "
                    "Refresh checkout and review the updated "
                    "items before paying."
                )

            # Create order
            cursor.execute("""
                INSERT INTO orders (
                    cart_id,
                    customer_id,
                    order_status,
                    total_amount
                )
                VALUES (?, ?, 'PENDING', ?)
            """, (cart_id, customer_id, total_amount))

            order_id = cursor.lastrowid
            if "delivery_address" in {row[1] for row in cursor.execute("PRAGMA table_info(orders)")}:
                from app.services.delivery_service import selected_address
                address = selected_address(conn, cart_id, customer_id)
                if expected_delivery_address is not None and address != expected_delivery_address:
                    raise ValueError("Delivery address changed. Review checkout again.")
                cursor.execute("UPDATE orders SET delivery_address=? WHERE order_id=?", (address,order_id))
            elif expected_delivery_address is not None:
                raise ValueError("Delivery address migration required.")


            # Save order items
            for item in items:

                cursor.execute("""
                    INSERT INTO order_items (
                        order_id,
                        product_id,
                        product_name,
                        quantity,
                        unit_price
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    order_id,
                    item["product_id"],
                    item["product_name"],
                    item["quantity"],
                    item["price"]
                ))

            # Associate each prescription-required medicine with
            # the exact prescription submission used for checkout.
            #
            # These associations are saved in the same transaction
            # as the order and its items.

            for validated_item in validation["items"]:

                if validated_item["prescription_status"] != "TRUE":
                    continue

                product_id = validated_item["product_id"]

                # Retrieve the prescription using the order transaction.
                cursor.execute("""
                    SELECT
                        submission_id,
                        customer_id,
                        product_id,
                        cart_id,
                        verification_status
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

                prescription_row = cursor.fetchone()

                prescription = (
                    {
                        "submission_id": prescription_row[0],
                        "customer_id": prescription_row[1],
                        "product_id": prescription_row[2],
                        "cart_id": prescription_row[3],
                        "verification_status": prescription_row[4]
                    }
                    if prescription_row is not None
                    else None
                )

                if prescription is None:
                    raise ValueError(
                        f"No prescription submission found for product {product_id}."
                    )

                # Only accepted payment-eligibility states may be linked.
                allowed_statuses = {
                    "SUBMITTED",
                    "PENDING",
                    "UNDER_REVIEW",
                    "PENDING_REVIEW",
                    "APPROVED"
                }

                if prescription["verification_status"] not in allowed_statuses:
                    raise ValueError(
                        f"Prescription is not eligible for payment: "
                        f"{prescription['verification_status']}"
                    )

                cursor.execute("""
                    INSERT INTO order_prescriptions (
                        order_id,
                        product_id,
                        submission_id
                    )
                    VALUES (?, ?, ?)
                """, (
                    order_id,
                    product_id,
                    prescription["submission_id"]
                ))

            # Mark cart as checked out
            # Mark cart as checked out only if still ACTIVE.
            cursor.execute("""
                UPDATE carts
                SET status = 'CHECKED_OUT',
                    updated_at = CURRENT_TIMESTAMP
                WHERE cart_id = ?
                AND customer_id = ?
                AND status = 'ACTIVE'
            """, (
                cart_id,
                customer_id
            ))

            if cursor.rowcount != 1:
                raise ValueError(
                    "Checkout failed: cart state changed."
                )

            return {
                "order_id": order_id,
                "customer_id": customer_id,
                "cart_id": cart_id,
                "order_status": "PENDING",
                "pending_prescription_review": pending_prescription_review,
                "total_amount": total_amount,
                "items": [
                    {
                        "product_id": item["product_id"],
                        "product_name": item["product_name"],
                        "quantity": item["quantity"],
                        "unit_price": item["price"]
                    }
                    for item in items
                ]
            }


def get_order(order_id: int):

    with closing(get_connection()) as conn:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT *
            FROM orders
            WHERE order_id = ?
        """, (order_id,))

        order = cursor.fetchone()

        if order is None:
            return None

        cursor.execute("""
            SELECT *
            FROM order_items
            WHERE order_id = ?
        """, (order_id,))

        items = [
            dict(row) for row in cursor.fetchall()
        ]

        result = dict(order)
        result["items"] = items

        return result
