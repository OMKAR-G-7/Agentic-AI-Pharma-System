import sqlite3
from datetime import date, timedelta
from unittest.mock import patch

from app.services.prescription_eligibility_service import (
    check_prescription_eligibility
)

print("\n===== PRESCRIPTION ELIGIBILITY SUCCESS TEST =====")

conn = sqlite3.connect(":memory:")
conn.row_factory = sqlite3.Row

try:
    conn.execute("""
        CREATE TABLE prescription_submissions (
            submission_id INTEGER PRIMARY KEY,
            customer_id TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            cart_id INTEGER,
            verification_status TEXT NOT NULL,
            reviewed_by TEXT,
            reviewed_at TIMESTAMP,
            valid_until DATE,
            authorized_quantity INTEGER,
            used_quantity INTEGER NOT NULL DEFAULT 0,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    expiry = (date.today() + timedelta(days=30)).isoformat()

    conn.execute("""
        INSERT INTO prescription_submissions (
            submission_id,
            customer_id,
            product_id,
            cart_id,
            verification_status,
            reviewed_by,
            reviewed_at,
            valid_until,
            authorized_quantity,
            used_quantity
        )
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?)
    """, (
        1,
        "TEST_CUSTOMER",
        12345,
        1,
        "APPROVED",
        "TEST_PHARMACIST",
        expiry,
        20,
        5
    ))

    conn.commit()

    with patch(
        "app.services.prescription_eligibility_service.get_connection",
        return_value=conn,
    ):
        result = check_prescription_eligibility(
            customer_id="TEST_CUSTOMER",
            product_id=12345,
            cart_id=1,
            requested_quantity=10
        )

    print("RESULT:", result)

    assert result["eligible"] is True
    assert result["status"] == "ELIGIBLE"
    assert result["remaining_quantity"] == 15

    print("\nPRESCRIPTION ELIGIBILITY SUCCESS TEST PASSED")

finally:
    conn.close()
