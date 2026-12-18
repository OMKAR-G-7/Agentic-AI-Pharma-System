from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_item_costs (

            order_item_id INTEGER PRIMARY KEY,

            quantity INTEGER NOT NULL
                CHECK (quantity > 0),

            unit_cost_paise INTEGER
                CHECK (unit_cost_paise >= 0),

            inventory_source TEXT NOT NULL,

            captured_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (order_item_id)
                REFERENCES order_items(order_item_id)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS operating_expenses (

            expense_id INTEGER PRIMARY KEY AUTOINCREMENT,

            category TEXT NOT NULL
                CHECK (
                    category IN (
                        'RENT',
                        'SALARY',
                        'ELECTRICITY',
                        'DELIVERY',
                        'PACKAGING',
                        'MAINTENANCE',
                        'SOFTWARE',
                        'MARKETING',
                        'OTHER'
                    )
                ),

            description TEXT NOT NULL,

            amount_paise INTEGER NOT NULL
                CHECK (amount_paise > 0),

            expense_date DATE NOT NULL,

            recorded_by TEXT NOT NULL,

            expense_status TEXT NOT NULL
                DEFAULT 'ACTIVE'
                CHECK (
                    expense_status IN (
                        'ACTIVE',
                        'VOIDED'
                    )
                ),

            voided_by TEXT,

            void_reason TEXT,

            voided_at TIMESTAMP,

            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (recorded_by)
                REFERENCES customers(customer_id),

            FOREIGN KEY (voided_by)
                REFERENCES customers(customer_id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_expenses_date
        ON operating_expenses(expense_date)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_expenses_status
        ON operating_expenses(expense_status)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Financial management migration completed.")


if __name__ == "__main__":
    migrate()
