from contextlib import closing

from app.database.db import get_connection as open_connection
from app.services.money import rupees_to_paise

DB_PATH = None


def get_connection():
    return open_connection(DB_PATH, timeout=5)


def validate_cart_stock(
    product_id: int,
    quantity: int
):

    from app.services.inventory_service import (
        check_inventory_by_product_id
    )

    if quantity <= 0:

        raise ValueError(
            "Quantity must be greater than zero."
        )

    inventory = check_inventory_by_product_id(
        product_id=product_id,
        quantity=quantity
    )

    if inventory["status"] != "AVAILABLE":

        raise ValueError(
            inventory.get("message")
            or "Requested quantity is unavailable."
        )

    return inventory


# 1. Create a new cart
def create_cart(
    customer_id: str,
    cart_name: str = "My Cart"
):

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        existing_cart = conn.execute("""
            SELECT cart_id
            FROM carts
            WHERE customer_id = ?
              AND status = 'ACTIVE'
            ORDER BY created_at DESC, cart_id DESC
            LIMIT 1
        """, (customer_id,)).fetchone()

        if existing_cart is not None:

            return existing_cart["cart_id"]

        cursor = conn.execute("""
            INSERT INTO carts (
                customer_id,
                cart_name
            )
            VALUES (?, ?)
        """, (
            customer_id,
            cart_name
        ))

        return cursor.lastrowid

# 2. List all carts of a customer
def get_customer_carts(customer_id: str):

    with closing(get_connection()) as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT *
            FROM carts
            WHERE customer_id = ?
            ORDER BY created_at DESC
        """, (customer_id,))

        return [dict(row) for row in cursor.fetchall()]


# 3. Add medicine to cart

def add_to_cart(
    cart_id: int,
    product_id: int,
    quantity: int
):

    if quantity <= 0:

        raise ValueError(
            "Quantity must be greater than zero."
        )

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        cart = conn.execute("""
            SELECT status
            FROM carts
            WHERE cart_id = ?
        """, (cart_id,)).fetchone()

        if cart is None:

            raise ValueError("Cart not found.")

        if cart["status"] != "ACTIVE":

            raise ValueError("Cart is not active.")

        existing_item = conn.execute("""
            SELECT quantity
            FROM cart_items
            WHERE cart_id = ?
              AND product_id = ?
        """, (
            cart_id,
            product_id
        )).fetchone()

        existing_quantity = (
            existing_item["quantity"]
            if existing_item
            else 0
        )

        total_quantity = (
            existing_quantity + quantity
        )

        validate_cart_stock(
            product_id=product_id,
            quantity=total_quantity
        )

        conn.execute("""
            INSERT INTO cart_items (
                cart_id,
                product_id,
                quantity
            )
            VALUES (?, ?, ?)
            ON CONFLICT(cart_id, product_id)
            DO UPDATE SET
                quantity = quantity + excluded.quantity
        """, (
            cart_id,
            product_id,
            quantity
        ))

        conn.execute("""
            UPDATE carts
            SET updated_at = CURRENT_TIMESTAMP
            WHERE cart_id = ?
        """, (cart_id,))

        return {
            "message": "Medicine added to cart successfully."
        }



# 4. View cart
def get_cart(cart_id: int):

    with closing(get_connection()) as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                c.cart_id,
                c.customer_id,
                c.cart_name,
                c.status,
                ci.cart_item_id,
                ci.product_id,
                m.product_name,
                m.price_inr AS price,
                ci.quantity

            FROM carts c

            LEFT JOIN cart_items ci
                ON c.cart_id = ci.cart_id

            LEFT JOIN medicines m
                ON ci.product_id = m.product_id

            WHERE c.cart_id = ?
        """, (cart_id,))

        rows = cursor.fetchall()

        if not rows:
            return None

        items = []
        total_paise = 0

        for row in rows:

            if row["product_id"] is not None:
                item = dict(row)
                unit_paise = rupees_to_paise(item["price"])
                subtotal_paise = unit_paise * item["quantity"]
                item["price"] = unit_paise / 100
                item["subtotal"] = subtotal_paise / 100
                total_paise += subtotal_paise
                items.append(item)

        return {
            "cart_id": rows[0]["cart_id"],
            "customer_id": rows[0]["customer_id"],
            "cart_name": rows[0]["cart_name"],
            "status": rows[0]["status"],
            "items": items,
            "total_amount": total_paise / 100
        }








def validate_expected_cart_items(
    conn,
    cart_id,
    expected_items=None
):

    if expected_items is None:
        return

    rows = conn.execute("""
        SELECT product_id, quantity
        FROM cart_items
        WHERE cart_id = ?
        ORDER BY product_id
    """, (cart_id,)).fetchall()

    current_items = [
        [row["product_id"], row["quantity"]]
        for row in rows
    ]

    expected = sorted([
        [int(item[0]), int(item[1])]
        for item in expected_items
    ])

    if current_items != expected:

        raise ValueError(
            "Your cart has changed since confirmation "
            "was requested. Please repeat your command."
        )






# 5. Update medicine quantity

def update_cart_quantity(
    cart_id: int,
    product_id: int,
    quantity: int,
    customer_id: str | None = None,
    expected_items: list | None = None
):

    if quantity <= 0:
        raise ValueError(
            "Quantity must be greater than zero."
        )

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        cart = conn.execute("""
            SELECT status, customer_id
            FROM carts
            WHERE cart_id = ?
        """, (cart_id,)).fetchone()

        if cart is None or cart["status"] != "ACTIVE":
            raise ValueError("Active cart not found.")

        if customer_id is not None:
            if cart["customer_id"] != customer_id:
                raise ValueError("Active cart not found.")



        validate_expected_cart_items(
            conn=conn,
            cart_id=cart_id,
            expected_items=expected_items
        )

        existing_item = conn.execute("""
            SELECT quantity
            FROM cart_items
            WHERE cart_id = ?
              AND product_id = ?
        """, (
            cart_id,
            product_id
        )).fetchone()

        if existing_item is None:
            raise ValueError("Medicine not found in cart.")

        if quantity > existing_item["quantity"]:

            validate_cart_stock(
                product_id=product_id,
                quantity=quantity
            )

        conn.execute("""
            UPDATE cart_items
            SET quantity = ?
            WHERE cart_id = ?
              AND product_id = ?
        """, (
            quantity,
            cart_id,
            product_id
        ))

        conn.execute("""
            UPDATE carts
            SET updated_at = CURRENT_TIMESTAMP
            WHERE cart_id = ?
        """, (cart_id,))

        return {
            "message": "Cart quantity updated."
        }




# 6. Remove medicine from cart

def remove_from_cart(
    cart_id: int,
    product_id: int,
    customer_id: str | None = None,
    expected_items: list | None = None
):


    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        cart = conn.execute("""
            SELECT status, customer_id
            FROM carts
            WHERE cart_id = ?
        """, (cart_id,)).fetchone()

        if cart is None or cart["status"] != "ACTIVE":
            raise ValueError("Active cart not found.")

        if customer_id is not None:
            if cart["customer_id"] != customer_id:
                raise ValueError("Active cart not found.")


        validate_expected_cart_items(
            conn=conn,
            cart_id=cart_id,
            expected_items=expected_items
        )


        cursor = conn.execute("""
            DELETE FROM cart_items
            WHERE cart_id = ?
              AND product_id = ?
        """, (
            cart_id,
            product_id
        ))

        if cursor.rowcount == 0:
            raise ValueError("Medicine not found in cart.")

        conn.execute("""
            UPDATE carts
            SET updated_at = CURRENT_TIMESTAMP
            WHERE cart_id = ?
        """, (cart_id,))

        return {
            "message": "Medicine removed successfully."
        }



def get_cart_snapshot(cart):

    if not cart:
        return []

    return sorted([
        [
            item["product_id"],
            item["quantity"]
        ]
        for item in cart["items"]
    ])


def clear_cart(
    cart_id: int,
    customer_id: str,
    expected_items=None
):

    from contextlib import closing

    with closing(get_connection()) as conn, conn:

        conn.execute("BEGIN IMMEDIATE")

        cart = conn.execute("""
            SELECT cart_id
            FROM carts
            WHERE cart_id = ?
              AND customer_id = ?
              AND status = 'ACTIVE'
        """, (
            cart_id,
            customer_id
        )).fetchone()

        if cart is None:
            raise ValueError("Active cart not found.")

        validate_expected_cart_items(
            conn=conn,
            cart_id=cart_id,
            expected_items=expected_items
        )

        cursor = conn.execute("""
            DELETE FROM cart_items
            WHERE cart_id = ?
        """, (cart_id,))

        removed_items = cursor.rowcount

        conn.execute("""
            UPDATE carts
            SET updated_at = CURRENT_TIMESTAMP
            WHERE cart_id = ?
        """, (cart_id,))

        return {
            "cart_id": cart_id,
            "removed_items": removed_items,
            "message": "Cart cleared successfully."
        }



def get_checkout_snapshot(cart):

    if not cart:
        return None

    return {
        "cart_id": cart["cart_id"],
        "items": sorted([
            [
                item["product_id"],
                item["quantity"],
                format(item["price"], ".2f")
            ]
            for item in cart["items"]
        ]),
        "total_amount": format(
            cart["total_amount"],
            ".2f"
        )
    }
