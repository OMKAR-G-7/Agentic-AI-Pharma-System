from contextlib import closing

from app.config import INVENTORY_MODE
from app.database.db import get_connection
from app.services.inventory_batch_service import available_stock_expression
from app.services.prescription_service import effective_prescription_status


def list_catalogue_medicines():
    """Decorate existing catalogue records with customer-facing sale checks."""
    with closing(get_connection()) as conn:
        saleable_stock = available_stock_expression(conn)
        rows = conn.execute(f"""
            SELECT m.*, {saleable_stock} AS stock_quantity,
                   i.inventory_source, p.prescription_required, p.verification_source
            FROM medicines m
            LEFT JOIN inventory i USING (product_id)
            LEFT JOIN prescription_policies p USING (product_id)
            ORDER BY m.product_id
        """).fetchall()

    medicines = []
    for row in rows:
        medicine = dict(row)
        source = medicine.pop("inventory_source")
        simulated = INVENTORY_MODE == "DEMO" and source == "SIMULATED"
        if source != "REAL" and not simulated:
            medicine["stock_quantity"] = None
        medicine["is_simulated_stock"] = simulated and medicine["stock_quantity"] is not None
        medicine["prescription_status"] = effective_prescription_status(
            medicine.pop("prescription_required"), medicine.pop("verification_source")
        )
        medicines.append(medicine)
    return medicines
