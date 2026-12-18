"""Issue the same customer credentials as application login in API test fixtures."""

from base64 import b64encode
import json
import os

from itsdangerous import TimestampSigner

from app.services.customer_session_service import issue_customer_session


def customer_session_cookie(customer_id):
    session = issue_customer_session(customer_id)
    payload = b64encode(json.dumps(session).encode())
    return TimestampSigner(os.environ["SESSION_SECRET"]).sign(payload).decode()
