from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    cursor = conn.cursor()

    columns = {
        row["name"]
        for row in cursor.execute(
            "PRAGMA table_info(prescription_submissions)"
        ).fetchall()
    }

    if "valid_until" not in columns:
        cursor.execute("""
            ALTER TABLE prescription_submissions
            ADD COLUMN valid_until DATE
        """)

    if "authorized_quantity" not in columns:
        cursor.execute("""
            ALTER TABLE prescription_submissions
            ADD COLUMN authorized_quantity INTEGER
            CHECK (
                authorized_quantity IS NULL
                OR authorized_quantity > 0
            )
        """)

    if "used_quantity" not in columns:
        cursor.execute("""
            ALTER TABLE prescription_submissions
            ADD COLUMN used_quantity INTEGER NOT NULL DEFAULT 0
            CHECK (used_quantity >= 0)
        """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("Prescription validity migration completed.")


if __name__ == "__main__":
    migrate()
