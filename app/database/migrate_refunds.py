from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS refunds (

            refund_id INTEGER PRIMARY KEY AUTOINCREMENT,

            order_id INTEGER NOT NULL UNIQUE,

            payment_record_id INTEGER NOT NULL UNIQUE,

            razorpay_payment_id TEXT NOT NULL,

            razorpay_refund_id TEXT UNIQUE,

            amount INTEGER NOT NULL CHECK(amount > 0),

            currency TEXT NOT NULL DEFAULT 'INR',

            reason TEXT NOT NULL,

            refund_status TEXT NOT NULL DEFAULT 'PENDING'
                CHECK (
                    refund_status IN (
                        'PENDING',
                        'PROCESSING',
                        'INITIATED',
                        'PROCESSED',
                        'FAILED',
                        'RECONCILIATION_REQUIRED'
                    )
                ),

            failure_reason TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            processed_at TIMESTAMP,

            FOREIGN KEY (order_id)
                REFERENCES orders(order_id),

            FOREIGN KEY (payment_record_id)
                REFERENCES payment_transactions(payment_record_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_refund_status
        ON refunds(refund_status)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Refund migration completed successfully.")


if __name__ == "__main__":
    migrate()
