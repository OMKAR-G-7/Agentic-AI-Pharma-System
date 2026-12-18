import sqlite3
from contextlib import closing
from datetime import datetime

from app.database import db


BACKUP_DIR = db.BASE_DIR / "data" / "backups"


def apply_schema(conn):
    duplicates = conn.execute("""
        SELECT customer_id
        FROM carts
        WHERE status = 'ACTIVE'
        GROUP BY customer_id
        HAVING COUNT(*) > 1
    """).fetchall()

    for customer in duplicates:
        customer_id = customer["customer_id"]

        carts = conn.execute("""
            SELECT
                c.cart_id,
                (
                    SELECT COUNT(*)
                    FROM cart_items ci
                    WHERE ci.cart_id = c.cart_id
                ) AS item_count
            FROM carts c
            WHERE c.customer_id = ?
              AND c.status = 'ACTIVE'
            ORDER BY item_count DESC, c.cart_id DESC
        """, (customer_id,)).fetchall()

        for cart in carts[1:]:
            if cart["item_count"] > 0:
                raise RuntimeError(
                    "Multiple non-empty active carts found. "
                    "Manual review required."
                )

            conn.execute("""
                UPDATE carts
                SET status = 'ABANDONED',
                    updated_at = CURRENT_TIMESTAMP
                WHERE cart_id = ?
                  AND status = 'ACTIVE'
            """, (cart["cart_id"],))

    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
            ux_carts_customer_active
        ON carts(customer_id)
        WHERE status = 'ACTIVE'
    """)


def migrate():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = BACKUP_DIR / f"before_cart_migration_{timestamp}.db"

    with closing(db.get_connection()) as conn:
        with closing(sqlite3.connect(backup_path)) as backup:
            conn.backup(backup)
        print(f"Database backup created: {backup_path}")

        with conn:
            conn.execute("BEGIN IMMEDIATE")
            apply_schema(conn)

    print("Unique active cart constraint created.")


if __name__ == "__main__":
    migrate()
