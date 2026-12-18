from uuid import uuid4
from contextlib import closing

from app.database.db import get_connection


def seed_test_tablet(product_id, product_name, strength, *, generic_name=None):
    """Seed an explicitly simulated catalogue row in the test database."""
    with closing(get_connection()) as conn, conn:
        conn.execute("""
            INSERT INTO medicines (
                product_id, product_name, generic_name, strength, dosage_form, price, price_inr
            ) VALUES (?, ?, ?, ?, 'Tablet', 25, 25)
        """, (product_id, product_name, generic_name, strength))
        conn.execute("""
            INSERT INTO inventory (product_id, stock_quantity, inventory_source)
            VALUES (?, 50, 'SIMULATED')
        """, (product_id,))
        conn.execute("""
            INSERT INTO prescription_policies (product_id, prescription_required, verification_source)
            VALUES (?, 'FALSE', 'SYNTHETIC DEMONSTRATION ONLY')
        """, (product_id,))
        if generic_name:
            conn.execute("""
                INSERT INTO medicine_aliases (product_id, alias, alias_type)
                VALUES (?, ?, 'GENERIC')
            """, (product_id, generic_name))


def seed_paracetamol_choices():
    seed_test_tablet(9700101, "DEMO Paracetamol 500 mg Tablet", "500 mg", generic_name="Paracetamol")
    seed_test_tablet(9700102, "DEMO Paracetamol 500 mg Tablet Pack", "500 mg", generic_name="Paracetamol")
    seed_test_tablet(9700103, "DEMO Paracetamol 650 mg Tablet", "650 mg", generic_name="Paracetamol")


def seed_testamine_tablet():
    seed_test_tablet(9900001, "DEMO Testamine 100 mg Tablet", "100 mg", generic_name="Testamine")


def create_test_customer():

    unique_id = uuid4().hex
    customer_id = f"TEST_{unique_id}"

    with closing(get_connection()) as conn, conn:

        conn.execute("""
            INSERT INTO customers (
                customer_id,
                full_name,
                email,
                phone,
                address,
                role
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            customer_id,
            "Automated Test Customer",
            f"{unique_id}@example.com",
            "0000000000",
            "Automated Test Delivery Address",
            "CUSTOMER"
        ))

    return customer_id
