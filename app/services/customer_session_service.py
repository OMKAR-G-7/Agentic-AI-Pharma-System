"""Revocable customer sessions backed by the shared account database."""

from contextlib import closing
from hashlib import sha256
from secrets import token_urlsafe

from app.config import SESSION_MAX_AGE_SECONDS
from app.database.db import get_connection
from app.services.conversation_service import create_conversation_session


def token_hash(token):
    return sha256(token.encode()).hexdigest()


def issue_customer_session(customer_id):
    token = token_urlsafe(32)
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM customer_sessions WHERE expires_at <= CURRENT_TIMESTAMP")
        conn.execute("""
            INSERT INTO customer_sessions (token_hash, customer_id, expires_at)
            VALUES (?, ?, datetime('now', ?))
        """, (token_hash(token), customer_id, f"+{SESSION_MAX_AGE_SECONDS} seconds"))
    return {
        "customer_id": customer_id,
        "role": "CUSTOMER",
        "customer_token": token,
        "conversation_session_id": create_conversation_session(),
    }


def customer_session_is_active(customer_id, token):
    if not isinstance(token, str):
        return False
    with closing(get_connection()) as conn:
        return conn.execute("""
            SELECT 1 FROM customer_sessions AS session
            JOIN customers AS customer USING (customer_id)
            WHERE session.token_hash = ? AND session.customer_id = ?
              AND session.expires_at > CURRENT_TIMESTAMP AND customer.role = 'CUSTOMER'
        """, (token_hash(token), customer_id)).fetchone() is not None


def revoke_customer_session(session):
    token = session.get("customer_token")
    if isinstance(token, str):
        with closing(get_connection()) as conn, conn:
            conn.execute("DELETE FROM customer_sessions WHERE token_hash = ?", (token_hash(token),))
