import unittest

from app import create_app, db


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {"TESTING": True, "WTF_CSRF_ENABLED": False,
             "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test"}
        )
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.drop_all()
            db.engine.dispose()

    def signup(self, email="a@example.com", password="password123", confirm=None):
        return self.client.post("/signup", data={
            "email": email, "password": password,
            "confirm": password if confirm is None else confirm})

    def login(self, email="a@example.com", password="password123"):
        return self.client.post("/login", data={"email": email, "password": password})

    def test_signup_logs_in_and_reaches_lists(self):
        r = self.signup()
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/lists/"))
        self.assertEqual(self.client.get("/lists/").status_code, 200)

    def test_password_is_hashed(self):
        self.signup()
        from app.models import User
        with self.app.app_context():
            u = db.session.scalar(db.select(User))
            self.assertNotIn("password123", u.password_hash)

    def test_duplicate_signup_is_rejected_case_insensitively(self):
        self.signup()
        self.client.post("/logout")
        r = self.signup(email="  A@Example.com ")
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"already exists", r.data)

    def test_signup_empty_fields(self):
        r = self.signup(email="", password="", confirm="")
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"Email is required.", r.data)
        self.assertIn(b"Password is required.", r.data)

    def test_signup_validation(self):
        self.assertIn(b"valid email", self.signup(email="nope").data)
        self.assertIn(b"8 to 128", self.signup(password="short").data)
        self.assertIn(b"do not match", self.signup(confirm="different123").data)

    def test_login_logout(self):
        self.signup()
        self.client.post("/logout")
        self.assertEqual(self.client.get("/lists/").status_code, 302)
        r = self.login()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get("/lists/").status_code, 200)

    def test_login_wrong_credentials(self):
        self.signup()
        self.client.post("/logout")
        for r in (self.login(password="wrongpass1"), self.login(email="x@example.com")):
            self.assertEqual(r.status_code, 400)
            self.assertIn(b"Incorrect email or password.", r.data)

    def test_login_empty_fields(self):
        r = self.login(email="", password="")
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"Email is required.", r.data)
        self.assertIn(b"Password is required.", r.data)

    def test_session_persists_and_is_permanent(self):
        r = self.signup()
        cookie = r.headers.get("Set-Cookie", "")
        self.assertIn("Expires=", cookie)  # survives browser restart, expires in 7 days
        self.assertIn("HttpOnly", cookie)
        for _ in range(3):
            self.assertEqual(self.client.get("/lists/").status_code, 200)

    def test_signed_out_visitor_redirected_to_login(self):
        r = self.client.get("/lists/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])
        self.assertIn("/login", self.client.get("/").headers["Location"])

    def test_logout_requires_post(self):
        self.signup()
        self.assertEqual(self.client.get("/logout").status_code, 405)

    def test_open_redirect_blocked(self):
        self.signup()
        self.client.post("/logout")
        r = self.client.post("/login?next=https://evil.example/",
                             data={"email": "a@example.com", "password": "password123"})
        self.assertTrue(r.headers["Location"].endswith("/lists/"))

    def test_private_pages_not_cached(self):
        self.signup()
        self.assertEqual(self.client.get("/lists/").headers["Cache-Control"], "no-store")


class CsrfTests(unittest.TestCase):
    def test_post_without_csrf_token_is_rejected(self):
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                          "SECRET_KEY": "test"})
        r = app.test_client().post("/signup", data={
            "email": "a@example.com", "password": "password123", "confirm": "password123"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
