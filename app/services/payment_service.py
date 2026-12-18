import os
import razorpay
from dotenv import load_dotenv

from app.services.money import rupees_to_paise

load_dotenv()

KEY_ID = os.getenv("RAZORPAY_KEY_ID")
KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET")

if not KEY_ID or not KEY_SECRET:
    raise RuntimeError("Razorpay API credentials are missing.")

if not KEY_ID.startswith("rzp_test_"):
    raise RuntimeError(
        "PharmAgent currently supports Razorpay test mode only."
    )

client = razorpay.Client(auth=(KEY_ID, KEY_SECRET))


def payment_gateway_configured():
    return KEY_SECRET != "offline-demo-placeholder"


def create_razorpay_order(amount_inr: float, receipt: str):

    amount_paise = rupees_to_paise(amount_inr)
    if amount_paise <= 0:
        raise ValueError("Payment amount must be positive.")

    order = client.order.create({
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt,
        "payment_capture": 1
    })

    return {
        "razorpay_order_id": order["id"],
        "amount": order["amount"],
        "currency": order["currency"],
        "status": order["status"],
        "key_id": KEY_ID
    }

def verify_payment_signature(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str
):

    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": razorpay_order_id,
            "razorpay_payment_id": razorpay_payment_id,
            "razorpay_signature": razorpay_signature
        })

        return True

    except razorpay.errors.SignatureVerificationError:
        return False


def fetch_razorpay_order(razorpay_order_id: str):
    """
    Fetch an existing Razorpay order.

    Read-only operation.
    Does not capture payments or create new orders.
    """

    if not razorpay_order_id:
        raise ValueError("Razorpay order ID is required.")

    order = client.order.fetch(razorpay_order_id)

    return {
        "razorpay_order_id": order["id"],
        "amount": order["amount"],
        "amount_paid": order.get("amount_paid", 0),
        "amount_due": order.get("amount_due"),
        "currency": order["currency"],
        "status": order["status"],
        "receipt": order.get("receipt")
    }
