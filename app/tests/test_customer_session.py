"""Exercise customer sign-in, expiry, logout and rate limiting through FastAPI."""

from contextlib import closing
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.database.db import get_connection
from app.main import app


class CustomerSessionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.customer_id = uuid4().hex
        self.credentials = {"email": f"{self.customer_id}@example.com", "password": "Test!customer36"}
        with patch.dict(os.environ, {"SMTP_ENABLED": "false"}):
            response = self.client.post("/customers/register", json={
                **self.credentials, "customer_id": self.customer_id,
                "full_name": "Synthetic Customer", "phone": "0000000000",
            })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["email_status"], "DISABLED")

    def login(self):
        response = self.client.post("/auth/login", json=self.credentials)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.get("/auth/me").status_code, 200)
        return self.client.cookies.get("session")

    def assert_revoked(self, cookie):
        with TestClient(app) as replay:
            replay.cookies.set("session", cookie)
            self.assertEqual(replay.get("/auth/me").status_code, 401)

    def test_logout_revokes_a_copied_cookie(self):
        cookie = self.login()
        self.assertEqual(self.client.post("/auth/logout").status_code, 200)
        self.assert_revoked(cookie)

    def test_expiry_and_login_rotation(self):
        first_cookie = self.login()
        next_cookie = self.login()
        self.assert_revoked(first_cookie)
        with closing(get_connection()) as conn, conn:
            conn.execute("""
                UPDATE customer_sessions SET expires_at = datetime('now', '-1 second')
                WHERE customer_id = ?
            """, (self.customer_id,))
        self.assert_revoked(next_cookie)

    def test_login_budget_shared_across_roles(self):
        with TestClient(app, client=("192.0.2.42", 50000)) as client:
            for _ in range(15):
                response = client.post("/auth/login", json={})
                self.assertEqual(response.status_code, 422)
            response = client.post("/admin/auth/login", json={})
            self.assertEqual(response.status_code, 429)
            self.assertGreater(int(response.headers["retry-after"]), 0)


if __name__ == "__main__":
    unittest.main()
