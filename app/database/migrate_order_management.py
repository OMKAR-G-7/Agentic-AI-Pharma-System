from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_status_history (

            history_id INTEGER PRIMARY KEY AUTOINCREMENT,

            order_id INTEGER NOT NULL,

            previous_status TEXT NOT NULL,

            new_status TEXT NOT NULL,

            changed_by TEXT NOT NULL,

            notes TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (order_id)
                REFERENCES orders(order_id),

            FOREIGN KEY (changed_by)
                REFERENCES customers(customer_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_order_history_order
        ON order_status_history(order_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_orders_status
        ON orders(order_status)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Order management migration completed.")


if __name__ == "__main__":
    migrate()
