from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS inventory_adjustments (
            adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT,

            product_id INTEGER NOT NULL,
            admin_id TEXT NOT NULL,

            adjustment_type TEXT NOT NULL
                CHECK (
                    adjustment_type IN (
                        'RESTOCK',
                        'CORRECTION'
                    )
                ),

            previous_quantity INTEGER NOT NULL
                CHECK (previous_quantity >= 0),

            new_quantity INTEGER NOT NULL
                CHECK (new_quantity >= 0),

            quantity_change INTEGER NOT NULL,

            inventory_source TEXT NOT NULL,

            reason TEXT NOT NULL,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (product_id)
                REFERENCES medicines(product_id),

            FOREIGN KEY (admin_id)
                REFERENCES customers(customer_id)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS medicine_purchase_costs (
            product_id INTEGER PRIMARY KEY,

            unit_cost_paise INTEGER NOT NULL
                CHECK (unit_cost_paise >= 0),

            updated_by TEXT NOT NULL,

            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (product_id)
                REFERENCES medicines(product_id),

            FOREIGN KEY (updated_by)
                REFERENCES customers(customer_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_inventory_adjustments_product
        ON inventory_adjustments(product_id)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Inventory management migration completed.")


if __name__ == "__main__":
    migrate()
