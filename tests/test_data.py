"""Tests for the brief's "Data" requirements.

1. Lists and items are stored on the server, not only in the browser.
2. Logging in from another browser/device shows the same lists and items.
3. One user can never read or change another user's data, including by
   editing URLs or request bodies.
"""
import os
import re
import tempfile
import unittest

from app import create_app, db
from app.models import Item, TodoList

PW = "password123"


def make_app(db_uri):
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                       "SQLALCHEMY_DATABASE_URI": db_uri, "SECRET_KEY": "test"})


def signup(client, email):
    client.post("/signup", data={"email": email, "password": PW, "confirm": PW})


def login(client, email):
    return client.post("/login", data={"email": email, "password": PW})


class ServerStorageTests(unittest.TestCase):
    """Data lives in the server database and survives restarts."""

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.uri = "sqlite:///" + self.path.replace("\\", "/")

    def tearDown(self):
        os.remove(self.path)

    def test_data_survives_server_restart_and_new_browser(self):
        app1 = make_app(self.uri)
        c = app1.test_client()
        signup(c, "a@example.com")
        c.post("/lists/", data={"name": "Persistent"})
        with app1.app_context():
            lid = db.session.scalar(db.select(TodoList.id))
        c.post(f"/lists/{lid}/items", data={"text": "Survives restart"})
        with app1.app_context():
            db.engine.dispose()

        # A brand-new app process and a brand-new browser (no cookies at all).
        app2 = make_app(self.uri)
        fresh = app2.test_client()
        login(fresh, "a@example.com")
        page = fresh.get(f"/lists/{lid}").get_data(as_text=True)
        self.assertIn("Persistent", page)
        self.assertIn("Survives restart", page)
        with app2.app_context():
            db.engine.dispose()

    def test_pages_use_no_browser_storage(self):
        app = make_app(self.uri)
        c = app.test_client()
        signup(c, "a@example.com")
        c.post("/lists/", data={"name": "L"})
        for url in ("/lists/", "/lists/1"):
            html = c.get(url).get_data(as_text=True)
            self.assertNotRegex(html, r"localStorage|sessionStorage|indexedDB")
        # The only cookie the browser holds is the signed session cookie.
        self.assertEqual({ck.key for ck in c._cookies.values()}, {"session"})
        with app.app_context():
            db.engine.dispose()


class MultiDeviceTests(unittest.TestCase):
    def setUp(self):
        self.app = make_app("sqlite:///:memory:")
        self.laptop = self.app.test_client()
        self.phone = self.app.test_client()  # separate cookie jar = separate device
        signup(self.laptop, "a@example.com")
        login(self.phone, "a@example.com")

    def tearDown(self):
        with self.app.app_context():
            db.session.remove(); db.drop_all(); db.engine.dispose()

    def test_both_devices_see_the_same_data_and_changes(self):
        self.laptop.post("/lists/", data={"name": "Shared"})
        with self.app.app_context():
            lid = db.session.scalar(db.select(TodoList.id))
        self.laptop.post(f"/lists/{lid}/items", data={"text": "From laptop"})
        self.assertIn("From laptop", self.phone.get(f"/lists/{lid}").get_data(as_text=True))

        # Change on the phone, see it on the laptop.
        with self.app.app_context():
            iid = db.session.scalar(db.select(Item.id))
        self.phone.post(f"/lists/{lid}/items/{iid}/toggle")
        self.phone.post(f"/lists/{lid}/items", data={"text": "From phone"})
        laptop_page = self.laptop.get(f"/lists/{lid}").get_data(as_text=True)
        self.assertIn("From phone", laptop_page)
        self.assertIn('class="item done"', laptop_page)
        self.assertIn("1 open", laptop_page)

    def test_logging_out_on_one_device_keeps_the_other_signed_in(self):
        self.laptop.post("/logout")
        self.assertEqual(self.laptop.get("/lists/").status_code, 302)
        self.assertEqual(self.phone.get("/lists/").status_code, 200)


class IsolationTests(unittest.TestCase):
    """Bob attacks Alice's data every way the app accepts input."""

    def setUp(self):
        self.app = make_app("sqlite:///:memory:")
        self.alice = self.app.test_client()
        self.bob = self.app.test_client()
        signup(self.alice, "alice@example.com")
        signup(self.bob, "bob@example.com")
        self.alice.post("/lists/", data={"name": "Alice list"})
        self.bob.post("/lists/", data={"name": "Bob list"})
        with self.app.app_context():
            self.a_list = db.session.scalar(db.select(TodoList.id).filter_by(name="Alice list"))
            self.b_list = db.session.scalar(db.select(TodoList.id).filter_by(name="Bob list"))
            self.alice_id = db.session.scalar(db.select(TodoList.user_id).filter_by(id=self.a_list))
        self.alice.post(f"/lists/{self.a_list}/items", data={"text": "Alice item"})
        with self.app.app_context():
            self.a_item = db.session.scalar(db.select(Item.id))

    def tearDown(self):
        with self.app.app_context():
            db.session.remove(); db.drop_all(); db.engine.dispose()

    def snapshot(self):
        with self.app.app_context():
            return (
                sorted((l.id, l.user_id, l.name) for l in db.session.scalars(db.select(TodoList))),
                sorted((i.id, i.list_id, i.text, i.done) for i in db.session.scalars(db.select(Item))),
            )

    def test_every_url_on_alices_data_is_404_for_bob(self):
        before = self.snapshot()
        L, I = self.a_list, self.a_item
        attacks = [
            ("get", f"/lists/{L}"), ("get", f"/lists/{L}/edit"), ("post", f"/lists/{L}/edit"),
            ("get", f"/lists/{L}/delete"), ("post", f"/lists/{L}/delete"),
            ("post", f"/lists/{L}/items"),
            ("get", f"/lists/{L}/items/{I}/edit"), ("post", f"/lists/{L}/items/{I}/edit"),
            ("post", f"/lists/{L}/items/{I}/toggle"), ("post", f"/lists/{L}/items/{I}/delete"),
            # Alice's item addressed through Bob's own list
            ("get", f"/lists/{self.b_list}/items/{I}/edit"),
            ("post", f"/lists/{self.b_list}/items/{I}/edit"),
            ("post", f"/lists/{self.b_list}/items/{I}/toggle"),
            ("post", f"/lists/{self.b_list}/items/{I}/delete"),
        ]
        for method, url in attacks:
            r = getattr(self.bob, method)(url, data={"name": "pwned", "text": "pwned"})
            self.assertEqual(r.status_code, 404, f"{method.upper()} {url}")
            self.assertNotIn(b"Alice", r.data, url)
        self.assertEqual(self.snapshot(), before)

    def test_others_data_looks_the_same_as_missing_data(self):
        self.bob.get("/lists/")  # read any pending flash messages first
        theirs = self.bob.get(f"/lists/{self.a_list}")
        missing = self.bob.get("/lists/99999")
        # The page echoes the URL Bob asked for (the theme toggle returns him
        # there); apart from that, the two responses must be identical.
        theirs_body = theirs.data.replace(f"/lists/{self.a_list}".encode(), b"/lists/N")
        missing_body = missing.data.replace(b"/lists/99999", b"/lists/N")
        self.assertEqual((theirs.status_code, theirs_body), (missing.status_code, missing_body))

    def test_bob_never_sees_alices_data_anywhere(self):
        for url in ("/lists/", f"/lists/{self.b_list}"):
            html = self.bob.get(url).get_data(as_text=True)
            self.assertNotIn("Alice list", html)
            self.assertNotIn("Alice item", html)
            self.assertNotIn("alice@example.com", html)

    def test_extra_fields_in_request_body_are_ignored(self):
        # Bob tries to create a list owned by Alice, and to plant an item in her list.
        self.bob.post("/lists/", data={"name": "Planted", "user_id": self.alice_id,
                                       "owner": self.alice_id, "id": self.a_list})
        self.bob.post(f"/lists/{self.b_list}/items",
                      data={"text": "Planted item", "list_id": self.a_list, "done": "1"})
        with self.app.app_context():
            planted = db.session.scalar(db.select(TodoList).filter_by(name="Planted"))
            self.assertNotEqual(planted.user_id, self.alice_id)
            item = db.session.scalar(db.select(Item).filter_by(text="Planted item"))
            self.assertEqual(item.list_id, self.b_list)
            self.assertFalse(item.done)
        self.assertNotIn("Planted", self.alice.get("/lists/").get_data(as_text=True))

    def test_query_string_parameters_are_ignored(self):
        r = self.bob.get(f"/lists/?user_id={self.alice_id}")
        self.assertNotIn(b"Alice list", r.data)

    def test_malformed_ids_are_404(self):
        for url in ("/lists/abc", "/lists/-1", f"/lists/{self.a_list}.0",
                    f"/lists/{self.a_list}/items/xyz/toggle", "/lists/1%20OR%201=1"):
            self.assertEqual(self.bob.get(url).status_code, 404, url)

    def test_forged_session_cookie_is_rejected(self):
        # Bob crafts a cookie claiming to be Alice without knowing the secret key.
        import base64, json
        forged = base64.urlsafe_b64encode(json.dumps(
            {"_user_id": str(self.alice_id), "_fresh": True}).encode()).decode().rstrip("=")
        attacker = self.app.test_client()
        attacker.set_cookie("session", forged + ".AAAAAA.AAAAAAAAAAAAAAAAAAAAAAAAAAA")
        r = attacker.get(f"/lists/{self.a_list}")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])

    def test_cookie_signed_with_another_key_is_rejected(self):
        other = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                            "SECRET_KEY": "attacker-key"})
        from flask.sessions import SecureCookieSessionInterface
        serializer = SecureCookieSessionInterface().get_signing_serializer(other)
        token = serializer.dumps({"_user_id": str(self.alice_id), "_fresh": True})
        with other.app_context():
            db.engine.dispose()
        attacker = self.app.test_client()
        attacker.set_cookie("session", token)
        self.assertEqual(attacker.get(f"/lists/{self.a_list}").status_code, 302)


if __name__ == "__main__":
    unittest.main()
