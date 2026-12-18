from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS inventory_forecasts (

            product_id INTEGER PRIMARY KEY,

            current_stock INTEGER NOT NULL
                CHECK(current_stock >= 0),

            inventory_source TEXT NOT NULL,

            forecast_status TEXT NOT NULL,

            confidence TEXT NOT NULL
                CHECK(confidence IN (
                    'UNKNOWN', 'LOW', 'MEDIUM', 'HIGH'
                )),

            observation_days INTEGER NOT NULL DEFAULT 0,

            demand_days INTEGER NOT NULL DEFAULT 0,

            average_daily_demand REAL,

            forecast_demand INTEGER,

            estimated_days_remaining REAL,

            reorder_point INTEGER NOT NULL,

            suggested_restock_quantity INTEGER NOT NULL
                CHECK(suggested_restock_quantity >= 0),

            requires_review INTEGER NOT NULL
                CHECK(requires_review IN (0, 1)),

            data_source TEXT NOT NULL,

            updated_at TEXT NOT NULL
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(product_id)
                REFERENCES medicines(product_id)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS restock_proposals (

            proposal_id INTEGER PRIMARY KEY AUTOINCREMENT,

            product_id INTEGER NOT NULL,

            stock_at_creation INTEGER NOT NULL
                CHECK(stock_at_creation >= 0),

            proposed_quantity INTEGER NOT NULL
                CHECK(proposed_quantity BETWEEN 1 AND 100),

            inventory_source TEXT NOT NULL,

            confidence TEXT NOT NULL,

            reason TEXT NOT NULL,

            status TEXT NOT NULL DEFAULT 'PENDING'
                CHECK(status IN (
                    'PENDING',
                    'APPLIED',
                    'REJECTED',
                    'CANCELLED'
                )),

            created_at TEXT NOT NULL
                DEFAULT CURRENT_TIMESTAMP,

            resolved_at TEXT,

            resolved_by TEXT,

            FOREIGN KEY(product_id)
                REFERENCES medicines(product_id)
        )
    """)

    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
            idx_unique_pending_restock
        ON restock_proposals(product_id)
        WHERE status = 'PENDING'
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_inventory_forecast_status
        ON inventory_forecasts(forecast_status)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("PASS: Inventory intelligence migration completed")


if __name__ == "__main__":
    migrate()
