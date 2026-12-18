from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notifications (

            notification_id INTEGER PRIMARY KEY
                AUTOINCREMENT,

            event_key TEXT NOT NULL UNIQUE,

            customer_id TEXT NOT NULL,

            order_id INTEGER,

            submission_id INTEGER,

            event_type TEXT NOT NULL CHECK (
                event_type IN (
                    'PRESCRIPTION_UPLOADED',
                    'PRESCRIPTION_APPROVED',
                    'PRESCRIPTION_REJECTED',
                    'PAYMENT_SUCCESS',
                    'ORDER_CONFIRMED',
                    'ORDER_PACKED',
                    'ORDER_DISPATCHED',
                    'ORDER_DELIVERED',
                    'ORDER_COMPLETED',
                    'REFUND_INITIATED',
                    'REFUND_COMPLETED',
                    'INVOICE_GENERATED'
                )
            ),

            notification_status TEXT NOT NULL
                DEFAULT 'PENDING'
                CHECK (
                    notification_status IN (
                        'PENDING',
                        'PROCESSING',
                        'SENT',
                        'FAILED',
                        'REVIEW_REQUIRED'
                    )
                ),

            attempts INTEGER NOT NULL DEFAULT 0
                CHECK (attempts >= 0),

            last_error TEXT,

            next_attempt_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            sent_at TIMESTAMP,

            FOREIGN KEY (customer_id)
                REFERENCES customers(customer_id),

            FOREIGN KEY (order_id)
                REFERENCES orders(order_id),

            FOREIGN KEY (submission_id)
                REFERENCES prescription_submissions(
                    submission_id
                )
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_notifications_pending

        ON notifications (
            notification_status,
            next_attempt_at
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_notifications_customer

        ON notifications (
            customer_id,
            created_at
        )
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Notification database migration completed.")


if __name__ == "__main__":
    migrate()
