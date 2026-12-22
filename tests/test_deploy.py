"""Production behaviour: HTTPS, security headers, health check, login throttling."""
import os
import unittest
from unittest import mock

from app import create_app, db

PW = "password123"


def make_app(**overrides):
    cfg = {"TESTING": True, "WTF_CSRF_ENABLED": False,
           "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test"}
    cfg.update(overrides)
    return create_app(cfg)


class Cleanup(unittest.TestCase):
    def tearDown(self):
        with self.app.app_context():
            db.session.remove(); db.drop_all(); db.engine.dispose()


class HttpsTests(Cleanup):
    def setUp(self):
        self.app = make_app(FORCE_HTTPS=True, SESSION_COOKIE_SECURE=True)
        self.client = self.app.test_client()

    def test_http_redirects_to_https(self):
        r = self.client.get("/login", base_url="http://tasks.example.com")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r.headers["Location"], "https://tasks.example.com/login")

    def test_https_behind_proxy_is_served(self):
        # Render terminates TLS and forwards plain HTTP with X-Forwarded-Proto.
        r = self.client.get("/login", base_url="http://tasks.example.com",
                            headers={"X-Forwarded-Proto": "https"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("max-age=31536000", r.headers["Strict-Transport-Security"])

    def test_session_cookie_is_secure(self):
        r = self.client.post("/signup", base_url="https://tasks.example.com",
                             data={"email": "a@example.com", "password": PW, "confirm": PW})
        cookie = r.headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, cookie)

    def test_health_check_works_over_plain_http(self):
        # The host's internal health probe doesn't use HTTPS.
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"status": "ok"})


class HeaderTests(Cleanup):
    def setUp(self):
        self.app = make_app()
        self.client = self.app.test_client()

    def test_security_headers(self):
        h = self.client.get("/login").headers
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertIn("script-src 'self'", h["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", h["Content-Security-Policy"])
        self.assertNotIn("Strict-Transport-Security", h)  # only when FORCE_HTTPS

    def test_no_https_redirect_locally(self):
        self.assertEqual(self.client.get("/login").status_code, 200)


class SecretKeyTests(unittest.TestCase):
    def test_production_refuses_to_start_without_secret_key(self):
        with mock.patch.dict(os.environ, {"FLASK_DEBUG": "0"}), \
             mock.patch("app.config.Config.SECRET_KEY", None), \
             mock.patch("app.load_dotenv"):
            with self.assertRaises(RuntimeError):
                create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})


class ThrottleTests(Cleanup):
    def setUp(self):
        self.app = make_app()
        self.client = self.app.test_client()
        self.client.post("/signup", data={"email": "a@example.com", "password": PW, "confirm": PW})
        self.client.post("/logout")

    def login(self, email="a@example.com", password=PW, ip="203.0.113.5"):
        return self.client.post("/login", data={"email": email, "password": password},
                                headers={"X-Forwarded-For": ip})

    def test_locks_out_after_five_failures_even_with_right_password(self):
        for _ in range(5):
            self.assertEqual(self.login(password="wrongwrong").status_code, 400)
        r = self.login()  # correct password, but locked
        self.assertEqual(r.status_code, 429)
        self.assertIn(b"Too many failed login attempts", r.data)
        self.assertIn(b"15 minutes", r.data)

    def test_lockout_is_per_email_and_ip(self):
        for _ in range(5):
            self.login(password="wrongwrong")
        self.assertEqual(self.login(ip="198.51.100.9").status_code, 302)  # other IP fine

    def test_success_resets_the_count(self):
        for _ in range(4):
            self.login(password="wrongwrong")
        self.assertEqual(self.login().status_code, 302)
        self.client.post("/logout")
        for _ in range(4):
            self.assertEqual(self.login(password="wrongwrong").status_code, 400)

    def test_lock_expires_after_window(self):
        for _ in range(5):
            self.login(password="wrongwrong")
        with mock.patch("app.throttle.time.monotonic", return_value=10**9):
            self.assertEqual(self.login().status_code, 302)


if __name__ == "__main__":
    unittest.main()
