from app.database.db import get_connection
from app.services.cart_service import get_cart
from app.services.inventory_service import check_inventory_by_product_id
from app.services.prescription_service import get_prescription_policy
from app.config import INVENTORY_MODE
from app.services.prescription_submission_service import get_applicable_prescription
from app.services.prescription_eligibility_service import (
    check_prescription_eligibility
)

def validate_checkout(cart_id: int, customer_id: str):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # Verify cart ownership and status
        cursor.execute("""
            SELECT cart_id
            FROM carts
            WHERE cart_id = ?
            AND customer_id = ?
            AND status = 'ACTIVE'
        """, (cart_id, customer_id))

        if cursor.fetchone() is None:
            return {
                "decision": "REJECTED",
                "message": "Active cart not found for this customer.",
                "items": []
            }

        cart = get_cart(cart_id)

        if not cart or not cart["items"]:
            return {
                "decision": "REJECTED",
                "message": "Cart is empty.",
                "items": []
            }

        validation_results = []
        all_passed = True

        for item in cart["items"]:

            product_id = item["product_id"]
            product_name = item["product_name"]
            quantity = item["quantity"]

            # 1. Exact inventory validation
            inventory = check_inventory_by_product_id(
                product_id,
                quantity
            )

            # 2. Prescription policy validation
            prescription = get_prescription_policy(product_id)

            inventory_status = inventory.get("status")
            prescription_status = prescription.get(
                "prescription_required", "UNKNOWN"
            )

            inventory_source = inventory.get(
                "inventory_source", "UNKNOWN"
            )

            # 3. Enforce inventory source
            if INVENTORY_MODE == "DEMO":
                inventory_passed = (
                    inventory_status == "AVAILABLE"
                    and inventory_source in ("SIMULATED", "REAL")
                )
            else:
                inventory_passed = (
                    inventory_status == "AVAILABLE"
                    and inventory_source == "REAL"
                )

            # 4. Determine item validation status

            prescription_verification_status = "NOT_REQUIRED"

            if not inventory_passed:
                item_validation = "BLOCKED"

            elif prescription_status == "FALSE":
                item_validation = "PASSED"

            elif prescription_status == "UNKNOWN":
                prescription_verification_status = "POLICY_UNKNOWN"
                item_validation = "REVIEW_REQUIRED"

            elif prescription_status == "TRUE":

                eligibility = check_prescription_eligibility(
                    customer_id=customer_id,
                    product_id=product_id,
                    cart_id=cart_id,
                    requested_quantity=quantity
                )

                prescription_verification_status = eligibility["status"]

                if eligibility["eligible"]:
                    # Preliminary eligibility passed.
                    # Final dispensing safeguards are not implemented yet.
                    item_validation = "REVIEW_REQUIRED"

                elif prescription_verification_status in {
                    "MISSING",
                    "REJECTED",
                    "EXPIRED",
                    "INSUFFICIENT_QUANTITY"
                }:
                    item_validation = "BLOCKED"

                else:
                    item_validation = "REVIEW_REQUIRED"

            else:
                prescription_verification_status = "POLICY_UNKNOWN"
                item_validation = "REVIEW_REQUIRED"

            if item_validation != "PASSED":
                all_passed = False

            # 5. Store structured validation result
            validation_results.append({
                "product_id": product_id,
                "product_name": product_name,
                "quantity": quantity,
                "inventory_status": inventory_status,
                "prescription_status": prescription_status,
                "inventory_source": inventory_source,
                "inventory_message": inventory.get("message"),
                "prescription_message": prescription.get("message"),
                "prescription_verification_status": prescription_verification_status,
                "item_validation": item_validation
            })

        return {
            "cart_id": cart_id,
            "customer_id": customer_id,
            "decision": (
                "READY_FOR_CONFIRMATION"
                if all_passed
                else "HOLD"
            ),
            "message": (
                "All checks passed. Customer confirmation is required."
                if all_passed
                else "One or more items require further verification."
            ),
            "items": validation_results
        }

    finally:
        conn.close()


def validate_payment_eligibility(cart_id: int, customer_id: str):
    """
    Determine whether a customer may initiate payment.

    Prescription submission may permit payment,
    but does not authorize medicine dispensing.
    """

    validation = validate_checkout(
        cart_id=cart_id,
        customer_id=customer_id
    )

    if validation["decision"] == "REJECTED":
        return {
            **validation,
            "payment_decision": "BLOCKED",
            "payment_message": validation["message"]
        }

    items = validation.get("items", [])

    if not items:
        return {
            **validation,
            "payment_decision": "BLOCKED",
            "payment_message": "Cart is empty."
        }

    payment_allowed = True
    pending_prescription_review = False

    for item in items:

        inventory_status = item["inventory_status"]
        inventory_source = item["inventory_source"]

        prescription_required = item["prescription_status"]

        verification_status = item[
            "prescription_verification_status"
        ]

        # Inventory must satisfy the configured mode.
        if INVENTORY_MODE == "DEMO":
            inventory_valid = (
                inventory_status == "AVAILABLE"
                and inventory_source in ("SIMULATED", "REAL")
            )
        else:
            inventory_valid = (
                inventory_status == "AVAILABLE"
                and inventory_source == "REAL"
            )

        if not inventory_valid:
            payment_allowed = False
            continue

        # Medicine does not require a prescription.
        if prescription_required == "FALSE":
            continue

        # Unknown prescription policy must block payment.
        if prescription_required != "TRUE":
            payment_allowed = False
            continue

        # Prescription submitted, but not yet approved.
        if verification_status in {
            "SUBMITTED",
            "PENDING",
            "UNDER_REVIEW",
            "PENDING_REVIEW"
        }:
            pending_prescription_review = True
            continue

        # Prescription preliminarily verified.
        if verification_status == "ELIGIBLE":
            continue

        # Missing, rejected, expired, insufficient, or
        # unknown prescription states block payment.
        payment_allowed = False

    if not payment_allowed:
        return {
            **validation,
            "payment_decision": "BLOCKED",
            "payment_message": (
                "Payment cannot proceed until inventory and "
                "prescription requirements are satisfied."
            ),
            "pending_prescription_review": pending_prescription_review
        }

    return {
        **validation,
        "payment_decision": "PAYMENT_ALLOWED",
        "payment_message": (
            "Payment may proceed. Prescription approval "
            "is still required before dispensing."
            if pending_prescription_review
            else "Payment may proceed."
        ),
        "pending_prescription_review": pending_prescription_review
    }
