from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS invoice_jobs (

            order_id INTEGER PRIMARY KEY,

            job_status TEXT NOT NULL
                DEFAULT 'PENDING'
                CHECK (
                    job_status IN (
                        'PENDING',
                        'COMPLETED',
                        'REVIEW_REQUIRED'
                    )
                ),

            attempts INTEGER NOT NULL DEFAULT 0,

            last_error TEXT,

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
            idx_invoice_jobs_status
        ON invoice_jobs(job_status)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Invoice management migration completed.")


if __name__ == "__main__":
    migrate()
