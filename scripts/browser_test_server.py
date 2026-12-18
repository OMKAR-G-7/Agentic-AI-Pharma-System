"""Disposable browser test server with a local Razorpay stand-in."""

import os
from contextlib import closing
from pathlib import Path
import socket


def block_outbound(*args, **kwargs):
    raise ConnectionRefusedError("Outbound connections are disabled in browser tests.")


def main():
    root = Path(__file__).resolve().parents[1]
    if (
        Path.cwd() != root
        or not root.name.startswith(".pharmagent-browser-")
        or (root / ".env").exists()
        or (root / "data" / "pharmagent.db").exists()
        or os.getenv("INVENTORY_MODE") != "DEMO"
        or os.getenv("RAZORPAY_KEY_ID") != "rzp_test_browser_fixture"
    ):
        raise RuntimeError("Use scripts/run_browser_tests.cjs to create an empty browser fixture.")

    socket.socket.connect = socket.socket.connect_ex = block_outbound

    import uvicorn
    from PIL import Image, ImageDraw, ImageFont
    from app.database.db import get_connection, init_db
    from app.main import app
    from app.services.auth_service import hash_password
    from app.services.payment_service import client
    from scripts.setup_demo import insert_demo_product

    init_db()
    with closing(get_connection()) as conn, conn:
        conn.execute("""
            INSERT INTO customers (customer_id, full_name, email, phone, password_hash, role)
            VALUES ('BROWSER-ADMIN', 'Browser Fixture Admin', 'browser-admin@example.org', '', ?, 'ADMIN')
        """, (hash_password("Browser-fixture!1234"),))
        for product_id, name, policy, stock in (
            (9900001, "Testamine", "FALSE", 100),
            (9900002, "Fixturex", "TRUE", 20),
            (9900003, "Soldoutamine", "UNKNOWN", 0),
        ):
            insert_demo_product(conn, product_id, {
                "product_name": f"DEMO {name} 100 mg Tablet",
                "brand_name": name,
                "generic_name": name,
                "active_ingredient": "Fictional",
                "strength": "100 mg",
                "dosage_form": "Tablet",
                "manufacturer": "TEST ONLY",
                "category": "Browser fixture",
                "country": "IN",
                "package_size": "10 tablets",
                "price_inr": "25",
                "stock_quantity": stock,
                "description": "Fictional fixture for browser tests.",
            }, policy)

    image = Image.new("RGB", (1100, 500), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 46)
    ImageDraw.Draw(image).multiline_text((50, 70), "SYNTHETIC TEST DOCUMENT\nFixturex 100 mg Tablet", font=font, fill="black", spacing=30)
    image.save(root / "data" / "browser-prescription.png")

    orders = {}

    def create_order(payload):
        order_id = f"order_browser_{len(orders) + 1}"
        order = {**payload, "id": order_id, "status": "created"}
        orders[order_id] = order
        return order

    def fetch_payment(payment_id):
        order_id = payment_id.replace("pay_", "order_", 1)
        order = orders[order_id]
        return {
            "id": payment_id, "order_id": order_id, "status": "captured",
            "amount": order["amount"], "currency": order["currency"],
        }

    client.order.create = create_order
    client.order.fetch = orders.__getitem__
    client.payment.fetch = fetch_payment

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        print(f"BROWSER_TEST_PORT={listener.getsockname()[1]}", flush=True)
        uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[listener])


if __name__ == "__main__":
    main()
