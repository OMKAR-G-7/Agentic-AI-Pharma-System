from contextlib import closing

from app.database.db import get_connection


SYSTEM_INVENTORY_AGENT_ID = "SYSTEM_INVENTORY_AGENT"


def apply_schema(conn):
    conn.execute("""
        INSERT INTO customers (
            customer_id,
            full_name,
            email,
            phone,
            password_hash,
            address,
            role
        )

        VALUES (?, ?, ?, ?, NULL, NULL, 'SYSTEM')

        ON CONFLICT(customer_id) DO NOTHING

    """, (
        SYSTEM_INVENTORY_AGENT_ID,
        "System Inventory Management Agent",
        "system-inventory-agent@pharmagent.invalid",
        "0000000000"
    ))

    account = conn.execute("""
        SELECT role, password_hash
        FROM customers
        WHERE customer_id = ?
    """, (
        SYSTEM_INVENTORY_AGENT_ID,
    )).fetchone()

    if (
        account is None
        or account["role"] != "SYSTEM"
        or account["password_hash"] is not None
    ):
        raise RuntimeError(
            "Invalid inventory system-agent identity."
        )

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_restock_proposals_resolution
        ON restock_proposals (
            product_id,
            status,
            resolved_at
        )
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("PASS: Inventory automation migration completed")


if __name__ == "__main__":
    migrate()
