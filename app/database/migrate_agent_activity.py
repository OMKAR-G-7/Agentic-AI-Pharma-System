from contextlib import closing

from app.database.db import get_connection


def apply_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_activity (
            activity_id INTEGER PRIMARY KEY AUTOINCREMENT,

            execution_id TEXT NOT NULL UNIQUE,

            agent_name TEXT NOT NULL,

            action TEXT NOT NULL,

            status TEXT NOT NULL CHECK (
                status IN (
                    'SUCCESS',
                    'FAILED',
                    'SKIPPED',
                    'REVIEW_REQUIRED'
                )
            ),

            decision TEXT NOT NULL,

            explanation TEXT NOT NULL,

            metadata_json TEXT NOT NULL DEFAULT '{}',

            duration_ms INTEGER NOT NULL DEFAULT 0
                CHECK (duration_ms >= 0),

            created_at TEXT NOT NULL
                DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_agent_activity_created
        ON agent_activity(created_at)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_agent_activity_agent
        ON agent_activity(agent_name, activity_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_agent_activity_status
        ON agent_activity(status, activity_id)
    """)


def migrate():
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        apply_schema(conn)

    print("PASS: Agent activity migration completed")


if __name__ == "__main__":
    migrate()
