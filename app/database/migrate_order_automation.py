from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_automation (

            order_id INTEGER PRIMARY KEY,

            automation_status TEXT NOT NULL
                DEFAULT 'ACTIVE'
                CHECK (
                    automation_status IN (
                        'ACTIVE',
                        'PAUSED',
                        'COMPLETED',
                        'REVIEW_REQUIRED'
                    )
                ),

            last_error TEXT,

            next_action_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (order_id)
                REFERENCES orders(order_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_order_automation_pending
        ON order_automation(
            automation_status,
            next_action_at
        )
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Order automation migration completed.")


if __name__ == "__main__":
    migrate()
