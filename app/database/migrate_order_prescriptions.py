from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_prescriptions (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            order_id INTEGER NOT NULL,

            product_id INTEGER NOT NULL,

            submission_id INTEGER NOT NULL,

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (order_id)
                REFERENCES orders(order_id),

            FOREIGN KEY (submission_id)
                REFERENCES prescription_submissions(submission_id),

            UNIQUE(order_id, product_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_order_prescriptions_submission
        ON order_prescriptions(submission_id)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Order prescription migration completed.")


if __name__ == "__main__":
    migrate()
