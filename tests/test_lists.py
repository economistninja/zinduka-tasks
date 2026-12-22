import unittest

from app import create_app, db
from app.models import TodoList


class ListTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {"TESTING": True, "WTF_CSRF_ENABLED": False,
             "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test"}
        )
        self.client = self.app.test_client()
        self.as_user("alice@example.com")

    def tearDown(self):
        with self.app.app_context():
            db.drop_all()
            db.engine.dispose()

    def as_user(self, email):
        """Log the client in as `email`, creating the account if needed."""
        self.client.post("/logout")
        r = self.client.post("/login", data={"email": email, "password": "password123"})
        if r.status_code != 302:
            self.client.post("/signup", data={
                "email": email, "password": "password123", "confirm": "password123"})

    def create(self, name):
        return self.client.post("/lists/", data={"name": name})

    def list_names(self):
        with self.app.app_context():
            return [l.name for l in db.session.scalars(db.select(TodoList).order_by(TodoList.id))]

    def list_id(self, name):
        with self.app.app_context():
            return db.session.scalar(db.select(TodoList.id).filter_by(name=name))

    # --- create ---
    def test_create_list(self):
        r = self.create("  Groceries  ")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.list_names(), ["Groceries"])
        self.assertIn(b"Groceries", self.client.get("/lists/").data)

    def test_create_requires_name(self):
        r = self.create("   ")
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"List name is required.", r.data)
        self.assertEqual(self.list_names(), [])

    def test_create_name_too_long(self):
        r = self.create("x" * 101)
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"100 characters", r.data)

    def test_empty_state(self):
        self.assertIn(b"have any lists yet", self.client.get("/lists/").data)

    def test_names_are_escaped(self):
        self.create("<script>alert(1)</script>")
        page = self.client.get("/lists/").data
        self.assertNotIn(b"<script>alert(1)</script>", page)
        self.assertIn(b"&lt;script&gt;", page)

    # --- rename ---
    def test_rename_list(self):
        self.create("Old")
        lid = self.list_id("Old")
        self.assertIn(b'value="Old"', self.client.get(f"/lists/{lid}/edit").data)
        r = self.client.post(f"/lists/{lid}/edit", data={"name": "New"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.list_names(), ["New"])

    def test_rename_requires_name(self):
        self.create("Keep")
        lid = self.list_id("Keep")
        r = self.client.post(f"/lists/{lid}/edit", data={"name": ""})
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"List name is required.", r.data)
        self.assertEqual(self.list_names(), ["Keep"])

    # --- delete ---
    def test_delete_needs_confirmation(self):
        self.create("Temp")
        lid = self.list_id("Temp")
        r = self.client.get(f"/lists/{lid}/delete")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Delete this list?", r.data)
        self.assertEqual(self.list_names(), ["Temp"])  # GET alone deletes nothing

        r = self.client.post(f"/lists/{lid}/delete")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.list_names(), [])
        self.assertEqual(self.client.get(f"/lists/{lid}").status_code, 404)

    # --- isolation ---
    def test_users_only_see_their_own_lists(self):
        self.create("Alice private")
        self.as_user("bob@example.com")
        self.create("Bob private")
        page = self.client.get("/lists/").data
        self.assertIn(b"Bob private", page)
        self.assertNotIn(b"Alice private", page)

    def test_cannot_touch_another_users_list(self):
        self.create("Alice private")
        lid = self.list_id("Alice private")
        self.as_user("bob@example.com")
        self.assertEqual(self.client.get(f"/lists/{lid}").status_code, 404)
        self.assertEqual(self.client.get(f"/lists/{lid}/edit").status_code, 404)
        self.assertEqual(self.client.post(f"/lists/{lid}/edit", data={"name": "pwned"}).status_code, 404)
        self.assertEqual(self.client.get(f"/lists/{lid}/delete").status_code, 404)
        self.assertEqual(self.client.post(f"/lists/{lid}/delete").status_code, 404)
        self.assertEqual(self.list_names(), ["Alice private"])

    def test_signed_out_visitor_redirected_from_every_list_route(self):
        self.create("Mine")
        lid = self.list_id("Mine")
        self.client.post("/logout")
        for method, url in [("get", "/lists/"), ("post", "/lists/"),
                            ("get", f"/lists/{lid}"), ("get", f"/lists/{lid}/edit"),
                            ("post", f"/lists/{lid}/edit"), ("get", f"/lists/{lid}/delete"),
                            ("post", f"/lists/{lid}/delete")]:
            r = getattr(self.client, method)(url, data={"name": "x"})
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/login", r.headers["Location"], url)
        self.assertEqual(self.list_names(), ["Mine"])


if __name__ == "__main__":
    unittest.main()
