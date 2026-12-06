"""The shared password: open when none is set, otherwise everything but /health and login is locked."""

import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core import auth
from app.core.config import settings
from app.main import app

API = "/api/v1"
LOCKED = ("/questions", "/documents", "/ocr/imports", "/chapters/1", "/settings/llm", "/search/sync", "/media/" + "0" * 32 + ".png")


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        auth._wrong.clear()
        patcher = patch.object(settings, "APP_PASSWORD", "open sesame")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(auth._wrong.clear)

    def status_of(self, path, **kwargs):
        return self.client.request("POST" if path in ("/settings/llm", "/search/sync") else "GET", API + path, **kwargs).status_code

    def login(self):
        return self.client.post(f"{API}/auth/login", json={"password": "open sesame"}).json()["token"]

    def test_everything_but_health_and_login_needs_the_token(self):
        self.assertEqual(self.client.get(f"{API}/health").status_code, 200)
        self.assertEqual(self.client.get(f"{API}/auth/status").json(), {"required": True, "ok": False})
        for path in LOCKED:
            self.assertEqual(self.status_of(path), 401, path)
        token = self.login()
        self.assertEqual(self.client.get(f"{API}/auth/status", headers={"Authorization": f"Bearer {token}"}).json()["ok"], True)
        # (a real route would touch the database, so a missing picture stands in for "let through")
        self.assertEqual(self.status_of(LOCKED[-1], headers={"Authorization": f"Bearer {token}"}), 404)
        # pictures and downloads cannot send headers, so the token may come in the address
        self.assertEqual(self.client.get(f"{API}/media/{'0' * 32}.png?token={token}").status_code, 404)

    def test_bad_tokens_are_refused(self):
        token = self.login()
        expires, signature = token.split(".")
        expired = str(int(time.time()) - 1)
        for bad in ("", "abc", token + "0", f"{expires}.{signature[::-1]}", f"{int(expires) + 99}.{signature}",
                    f"{expired}.{auth._sign(int(expired))}"):
            self.assertEqual(self.status_of("/questions", headers={"Authorization": f"Bearer {bad}"}), 401, bad)
        with patch.object(settings, "APP_PASSWORD", "another"):  # a new password signs everyone out
            self.assertEqual(self.status_of("/questions", headers={"Authorization": f"Bearer {token}"}), 401)

    def test_wrong_passwords_are_refused_then_logins_pause(self):
        for _ in range(auth.MAX_WRONG):
            self.assertEqual(self.client.post(f"{API}/auth/login", json={"password": "nope"}).status_code, 401)
        self.assertEqual(self.client.post(f"{API}/auth/login", json={"password": "nope"}).status_code, 429)
        self.assertEqual(self.client.post(f"{API}/auth/login", json={"password": "open sesame"}).status_code, 429)

    def test_no_password_means_no_lock(self):
        with patch.object(settings, "APP_PASSWORD", None):
            self.assertEqual(self.client.get(f"{API}/auth/status").json(), {"required": False, "ok": True})
            self.assertNotEqual(self.status_of("/questions"), 401)
            self.assertEqual(self.client.post(f"{API}/auth/login", json={"password": "x"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
