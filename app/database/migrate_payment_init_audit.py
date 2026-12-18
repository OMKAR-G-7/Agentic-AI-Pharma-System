from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS payment_init_audit (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,

            order_id INTEGER NOT NULL,

            customer_id TEXT NOT NULL,

            razorpay_order_id TEXT,

            status TEXT NOT NULL CHECK (
                status IN (
                    'INITIATED',
                    'EXTERNAL_CREATED',
                    'LOCAL_SAVED',
                    'FAILED',
                    'RECONCILIATION_REQUIRED'
                )
            ),

            error_message TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (order_id)
                REFERENCES orders(order_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_payment_init_audit_order
        ON payment_init_audit(order_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_payment_init_audit_razorpay
        ON payment_init_audit(razorpay_order_id)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("PAYMENT INIT AUDIT MIGRATION COMPLETED")


if __name__ == "__main__":
    migrate()
