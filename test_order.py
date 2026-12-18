"""Verify order creation and retrieval without using the application database."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main():
    with TemporaryDirectory(prefix="pharmagent-order-smoke-") as directory:
        with patch.dict(os.environ, {
            "INVENTORY_MODE": "DEMO",
            "PYTHON_DOTENV_DISABLED": "1",
            "RAZORPAY_KEY_ID": "rzp_test_offline",
            "RAZORPAY_KEY_SECRET": "offline-demo-placeholder",
        }):
            from app.database import db
            from app.services.cart_service import add_to_cart, create_cart, get_cart, get_checkout_snapshot
            from app.services.order_service import create_order_from_cart, get_order
            from app.tests.test_utils import create_test_customer, seed_test_tablet

            with patch.object(db, "DB_PATH", Path(directory) / "order-smoke.db"):
                db.init_db()
                customer_id = create_test_customer()
                product_id = 9900023
                seed_test_tablet(product_id, "DEMO Order Smoke Tablet 250 mg", "250 mg")
                cart_id = create_cart(customer_id)
                add_to_cart(cart_id, product_id, 2)
                snapshot = get_checkout_snapshot(get_cart(cart_id))
                order = create_order_from_cart(cart_id, customer_id, snapshot)
                saved = get_order(order["order_id"])

    assert saved["customer_id"] == customer_id
    assert saved["order_status"] == "PENDING"
    assert saved["items"][0]["product_id"] == product_id
    assert saved["items"][0]["quantity"] == 2
    print("PASS: Created and retrieved an order for the current checkout snapshot.")


if __name__ == "__main__":
    main()
