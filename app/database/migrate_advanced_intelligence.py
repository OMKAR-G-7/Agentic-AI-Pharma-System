from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS refill_preferences (

            customer_id TEXT PRIMARY KEY,

            reminders_enabled INTEGER NOT NULL
                DEFAULT 0
                CHECK (reminders_enabled IN (0, 1)),

            reminder_days_before INTEGER NOT NULL
                DEFAULT 3
                CHECK (
                    reminder_days_before BETWEEN 0 AND 30
                ),

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (customer_id)
                REFERENCES customers(customer_id)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS refill_predictions (

            prediction_id INTEGER PRIMARY KEY AUTOINCREMENT,

            customer_id TEXT NOT NULL,

            product_id INTEGER NOT NULL,

            last_purchase_date TEXT NOT NULL,

            predicted_refill_date TEXT NOT NULL,

            average_interval_days REAL NOT NULL
                CHECK (average_interval_days > 0),

            observation_count INTEGER NOT NULL
                CHECK (observation_count >= 3),

            confidence_level TEXT NOT NULL
                CHECK (
                    confidence_level IN (
                        'LOW',
                        'MEDIUM',
                        'HIGH'
                    )
                ),

            prediction_method TEXT NOT NULL,

            data_source TEXT NOT NULL
                CHECK (
                    data_source IN (
                        'VERIFIED_ORDERS',
                        'SYNTHETIC_DEMO'
                    )
                ),

            prediction_status TEXT NOT NULL
                DEFAULT 'ACTIVE'
                CHECK (
                    prediction_status IN (
                        'ACTIVE',
                        'SUPERSEDED',
                        'DISMISSED'
                    )
                ),

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (customer_id)
                REFERENCES customers(customer_id),

            FOREIGN KEY (product_id)
                REFERENCES medicines(product_id),

            UNIQUE (
                customer_id,
                product_id,
                last_purchase_date,
                data_source
            )
        )
    """)

    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
            ux_active_refill_prediction

        ON refill_predictions (
            customer_id,
            product_id,
            data_source
        )

        WHERE prediction_status = 'ACTIVE'
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS refill_reminders (

            reminder_id INTEGER PRIMARY KEY AUTOINCREMENT,

            prediction_id INTEGER NOT NULL UNIQUE,

            scheduled_date TEXT NOT NULL,

            reminder_status TEXT NOT NULL
                DEFAULT 'PENDING'
                CHECK (
                    reminder_status IN (
                        'PENDING',
                        'AVAILABLE',
                        'DISMISSED',
                        'CANCELLED'
                    )
                ),

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (prediction_id)
                REFERENCES refill_predictions(
                    prediction_id
                )
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_refill_predictions_customer

        ON refill_predictions (
            customer_id,
            prediction_status
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_refill_reminders_schedule

        ON refill_reminders (
            reminder_status,
            scheduled_date
        )
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Advanced intelligence migration completed.")


if __name__ == "__main__":
    migrate()
