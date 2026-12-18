import csv
import sys

from pathlib import Path
from contextlib import closing


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "pharmagent.db"
CATALOGUE_PATH = DATA_DIR / "demo" / "medicines.csv"

sys.path.insert(0, str(BASE_DIR))

from app.database.db import init_db, get_connection


REQUIRED_TABLES = {
    "medicines",
    "inventory",
    "customers",
    "customer_sessions",
    "carts",
    "cart_items",
    "agent_cart_actions",
    "medicine_aliases",
    "purchase_history",
    "prescription_policies",
    "prescription_submissions",
    "prescription_usage",
    "orders",
    "order_items",
    "order_prescriptions",
    "payment_transactions",
    "payment_init_audit",
    "payment_reconciliation_holds",
    "refunds",
    "order_status_history",
    "order_automation",
    "invoices",
    "invoice_jobs",
    "notifications",
    "inventory_adjustments",
    "medicine_purchase_costs",
    "inventory_forecasts",
    "restock_proposals",
    "refill_preferences",
    "refill_predictions",
    "refill_reminders",
    "agent_activity",
    "order_item_costs",
    "operating_expenses",
}


def create_directories():

    for name in (
        "backups",
        "invoices",
        "prescriptions",
        "regulatory_db",
        "whisper_models",
    ):

        (DATA_DIR / name).mkdir(
            parents=True,
            exist_ok=True
        )


def insert_demo_product(
    conn,
    product_id,
    row,
    policy
):

    conn.execute("""
        INSERT INTO medicines (
            product_id,
            product_name,
            brand_name,
            generic_name,
            active_ingredient,
            strength,
            dosage_form,
            manufacturer,
            category,
            country,
            package_size,
            price_inr,
            price_source,
            is_active,
            description
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        product_id,
        row["product_name"],
        row["brand_name"],
        row["generic_name"],
        row["active_ingredient"],
        row["strength"],
        row["dosage_form"],
        row["manufacturer"],
        row["category"],
        row["country"],
        row["package_size"],
        float(row["price_inr"]),
        "DEMO",
        1,
        row["description"]
    ))

    conn.execute("""
        INSERT INTO inventory (
            product_id,
            stock_quantity,
            inventory_source
        )
        VALUES (?, ?, 'SIMULATED')
    """, (
        product_id,
        int(row["stock_quantity"])
    ))

    conn.execute("""
        INSERT INTO prescription_policies (
            product_id,
            prescription_required,
            verification_source,
            last_verified
        )
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
    """, (
        product_id,
        policy,
        "SYNTHETIC DEMONSTRATION ONLY"
    ))

    for alias, alias_type in (
        (row["brand_name"], "DEMO_BRAND"),
        (row["generic_name"], "GENERIC"),
    ):

        if alias.strip():

            conn.execute("""
                INSERT OR IGNORE INTO medicine_aliases (
                    product_id,
                    alias,
                    alias_type
                )
                VALUES (?, ?, ?)
            """, (
                product_id,
                alias,
                alias_type
            ))


def seed_catalogue():

    with CATALOGUE_PATH.open(
        encoding="utf-8-sig",
        newline=""
    ) as file:

        rows = list(csv.DictReader(file))

    if len(rows) != 100:

        raise RuntimeError(
            "Expected exactly 100 demonstration products."
        )

    for row in rows:

        if (
            not row["product_name"].startswith("DEMO ")
            or row["manufacturer"]
            != "DEMO MANUFACTURER — NOT REAL"
            or row["price_source"] != "DEMO"
            or row["inventory_source"] != "SIMULATED"
            or row["prescription_required"] != "UNKNOWN"
        ):

            raise RuntimeError(
                "Unsafe demonstration catalogue."
            )

    with closing(get_connection()) as conn:

        with conn:

            for index, row in enumerate(
                rows,
                start=1
            ):

                insert_demo_product(
                    conn,
                    9800000 + index,
                    row,
                    "UNKNOWN"
                )

            # Fictional checkout-enabled test product.

            insert_demo_product(
                conn,
                9900001,
                {
                    "product_name":
                        "DEMO Testamine 100 mg Tablet",

                    "brand_name": "Testamine",

                    "generic_name": "Testamine",

                    "active_ingredient": "Fictional",

                    "strength": "100 mg",

                    "dosage_form": "Tablet",

                    "manufacturer": "TEST ONLY",

                    "category": "Demonstration",

                    "country": "IN",

                    "package_size": "10 tablets",

                    "price_inr": "25",

                    "stock_quantity": "100",

                    "description":
                        "Fictional product for software testing. "
                        "Not a real medicine."
                },
                "FALSE"
            )

    print("PASS: 100 synthetic catalogue products")
    print("PASS: 1 fictional checkout test product")


def verify_database():

    with closing(get_connection()) as conn:

        # 1. Verify required application tables.

        actual_tables = {
            row["name"]
            for row in conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
            """)
        }

        missing_tables = REQUIRED_TABLES - actual_tables

        if missing_tables:

            raise RuntimeError(
                f"Missing required tables: "
                f"{sorted(missing_tables)}"
            )

        print(
            f"PASS: All {len(REQUIRED_TABLES)} "
            "required application tables exist"
        )

        # 2. Verify database integrity.

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if integrity != "ok" or violations:

            raise RuntimeError(
                "Database integrity verification failed."
            )

        # 3. Verify catalogue size.

        products = conn.execute("""
            SELECT COUNT(*)
            FROM medicines
        """).fetchone()[0]

        if products != 101:

            raise RuntimeError(
                "Unexpected catalogue size."
            )

        print("\n===== SETUP VERIFICATION =====")
        print("Products:", products)
        print("Database integrity:", integrity)
        print("Foreign key violations:", len(violations))


def main():

    # Prevent accidental modification of existing databases.

    if DB_PATH.exists():

        raise RuntimeError(
            "Database already exists. "
            "Setup is restricted to fresh installations."
        )

    if not CATALOGUE_PATH.is_file():

        raise FileNotFoundError(CATALOGUE_PATH)

    # Execute setup in the correct sequence.

    create_directories()

    init_db()

    seed_catalogue()

    verify_database()

    print("\nDEMONSTRATION SETUP COMPLETED")
    print("Database:", DB_PATH)


if __name__ == "__main__":
    main()
