from datetime import date

from app.database.db import get_connection


def check_prescription_eligibility(
    customer_id: str,
    product_id: int,
    cart_id: int,
    requested_quantity: int
):
    if (
        not customer_id
        or product_id <= 0
        or cart_id <= 0
        or requested_quantity <= 0
    ):
        raise ValueError("Invalid prescription eligibility details.")

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                submission_id,
                verification_status,
                reviewed_by,
                reviewed_at,
                valid_until,
                authorized_quantity,
                used_quantity
            FROM prescription_submissions
            WHERE customer_id = ?
              AND product_id = ?
              AND (cart_id = ? OR cart_id IS NULL)
            ORDER BY submitted_at DESC, submission_id DESC
            LIMIT 1
        """, (customer_id, product_id, cart_id))

        row = cursor.fetchone()

        if row is None:
            return {
                "eligible": False,
                "status": "MISSING",
                "message": "No applicable prescription found."
            }

        prescription = dict(row)

        if prescription["verification_status"] != "APPROVED":
            return {
                "eligible": False,
                "status": prescription["verification_status"],
                "message": "Prescription is not approved."
            }

        if not prescription["reviewed_by"] or not prescription["reviewed_at"]:
            return {
                "eligible": False,
                "status": "INCOMPLETE_REVIEW",
                "message": "Prescription review details are incomplete."
            }

        if (
            prescription["valid_until"] is None
            or prescription["authorized_quantity"] is None
        ):
            return {
                "eligible": False,
                "status": "INCOMPLETE_AUTHORIZATION",
                "message": (
                    "Prescription expiry or authorized quantity "
                    "has not been recorded."
                )
            }

        try:
            expiry = date.fromisoformat(
                str(prescription["valid_until"])
            )
        except ValueError:
            return {
                "eligible": False,
                "status": "INVALID_EXPIRY",
                "message": "Prescription expiry date is invalid."
            }

        if expiry < date.today():
            return {
                "eligible": False,
                "status": "EXPIRED",
                "message": "Prescription has expired."
            }

        remaining_quantity = (
            prescription["authorized_quantity"]
            - prescription["used_quantity"]
        )

        if remaining_quantity < requested_quantity:
            return {
                "eligible": False,
                "status": "INSUFFICIENT_QUANTITY",
                "message": (
                    "Prescription does not authorize "
                    "the requested quantity."
                )
            }

        return {
            "eligible": True,
            "status": "ELIGIBLE",
            "submission_id": prescription["submission_id"],
            "remaining_quantity": remaining_quantity,
            "message": "Prescription eligibility checks passed."
        }

    finally:
        conn.close()
