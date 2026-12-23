import re
import unittest

from app import create_app, db
from app.models import Item, TodoList


class ItemTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {"TESTING": True, "WTF_CSRF_ENABLED": False,
             "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test"}
        )
        self.client = self.app.test_client()
        self.as_user("alice@example.com")
        self.lid = self.make_list("Groceries")

    def tearDown(self):
        with self.app.app_context():
            db.drop_all()
            db.engine.dispose()

    # --- helpers ---
    def as_user(self, email):
        self.client.post("/logout")
        r = self.client.post("/login", data={"email": email, "password": "password123"})
        if r.status_code != 302:
            self.client.post("/signup", data={
                "email": email, "password": "password123", "confirm": "password123"})

    def make_list(self, name):
        self.client.post("/lists/", data={"name": name})
        with self.app.app_context():
            return db.session.scalar(db.select(TodoList.id).filter_by(name=name))

    def add(self, text, lid=None):
        return self.client.post(f"/lists/{lid or self.lid}/items", data={"text": text})

    def item(self, text):
        with self.app.app_context():
            return db.session.scalar(db.select(Item).filter_by(text=text))

    def url(self, item, action):
        return f"/lists/{item.list_id}/items/{item.id}/{action}"

    def page(self, lid=None):
        return self.client.get(f"/lists/{lid or self.lid}").get_data(as_text=True)

    # --- add ---
    def test_add_item(self):
        r = self.add("  Milk ")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith(f"/lists/{self.lid}"))
        self.assertFalse(self.item("Milk").done)
        self.assertIn("Milk", self.page())

    def test_add_requires_text(self):
        r = self.add("   ")
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"Item text is required.", r.data)
        self.assertIn(b"Groceries", r.data)  # still on the list page

    def test_add_text_too_long(self):
        r = self.add("x" * 501)
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"500 characters", r.data)

    def test_empty_list_message(self):
        self.assertIn("This list is empty", self.page())

    # --- edit ---
    def test_edit_item(self):
        self.add("Milk")
        it = self.item("Milk")
        self.assertIn('value="Milk"', self.client.get(self.url(it, "edit")).get_data(as_text=True))
        r = self.client.post(self.url(it, "edit"), data={"text": "Oat milk"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.item("Oat milk").id, it.id)

    def test_edit_requires_text(self):
        self.add("Milk")
        r = self.client.post(self.url(self.item("Milk"), "edit"), data={"text": ""})
        self.assertEqual(r.status_code, 400)
        self.assertIsNotNone(self.item("Milk"))

    # --- done / not done ---
    def test_toggle_done_and_back(self):
        self.add("Milk")
        it = self.item("Milk")
        self.client.post(self.url(it, "toggle"))
        self.assertTrue(self.item("Milk").done)
        self.client.post(self.url(it, "toggle"))
        self.assertFalse(self.item("Milk").done)

    def test_toggle_is_post_only(self):
        self.add("Milk")
        self.assertEqual(self.client.get(self.url(self.item("Milk"), "toggle")).status_code, 405)

    def test_done_items_struck_through_and_at_bottom(self):
        for t in ("Apples", "Bread", "Cheese"):
            self.add(t)
        self.client.post(self.url(self.item("Apples"), "toggle"))
        html = self.page()
        order = [m for m in re.findall(r'class="item-text">([^<]+)<', html)]
        self.assertEqual(order, ["Bread", "Cheese", "Apples"])
        self.assertRegex(html, r'<li class="item done"[^>]*>\s*<form[^>]*>(?:\s*<input[^>]*>)+\s*'
                               r'<button[^>]*aria-label="Mark not done: Apples"')
        self.assertEqual(html.count('class="item done"'), 1)

    # --- delete ---
    def test_delete_item(self):
        self.add("Milk")
        r = self.client.post(self.url(self.item("Milk"), "delete"))
        self.assertEqual(r.status_code, 302)
        self.assertIsNone(self.item("Milk"))

    def test_delete_is_post_only(self):
        self.add("Milk")
        self.assertEqual(self.client.get(self.url(self.item("Milk"), "delete")).status_code, 405)

    def test_deleting_list_deletes_its_items(self):
        self.add("Milk")
        self.client.post(f"/lists/{self.lid}/delete")
        self.assertIsNone(self.item("Milk"))

    # --- open counts ---
    def test_open_count_on_list_page_and_index(self):
        self.assertIn("0 open", self.page())
        for t in ("A", "B", "C"):
            self.add(t)
        self.client.post(self.url(self.item("A"), "toggle"))
        self.assertIn("2 open", self.page())
        other = self.make_list("Empty one")
        index = self.client.get("/lists/").get_data(as_text=True)
        self.assertRegex(index, r"Groceries</a>\s*<span class=\"badge\">2 open</span>")
        self.assertRegex(index, r"Empty one</a>\s*<span class=\"badge badge-zero\">0 open</span>")
        # Everything done -> "All done"
        self.client.post(self.url(self.item("B"), "toggle"))
        self.client.post(self.url(self.item("C"), "toggle"))
        self.assertIn("All done", self.page())
        self.assertIsNotNone(other)

    # --- isolation ---
    def test_cannot_touch_another_users_items(self):
        self.add("Alice secret")
        it = self.item("Alice secret")
        self.as_user("bob@example.com")
        self.assertEqual(self.add("Bob was here").status_code, 404)  # into Alice's list
        for action in ("edit", "toggle", "delete"):
            self.assertEqual(self.client.post(self.url(it, action), data={"text": "x"}).status_code,
                             404, action)
        self.assertEqual(self.client.get(self.url(it, "edit")).status_code, 404)
        fresh = self.item("Alice secret")
        self.assertFalse(fresh.done)
        self.assertIsNone(self.item("Bob was here"))

    def test_item_must_belong_to_list_in_url(self):
        self.add("Milk")
        it = self.item("Milk")
        other = self.make_list("Other")
        r = self.client.post(f"/lists/{other}/items/{it.id}/toggle")
        self.assertEqual(r.status_code, 404)

    def test_signed_out_visitor_redirected(self):
        self.add("Milk")
        it = self.item("Milk")
        self.client.post("/logout")
        for url in (f"/lists/{self.lid}/items", self.url(it, "edit"),
                    self.url(it, "toggle"), self.url(it, "delete")):
            r = self.client.post(url, data={"text": "x"})
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/login", r.headers["Location"])
        self.assertFalse(self.item("Milk").done)


class ItemCsrfTests(unittest.TestCase):
    def test_item_actions_need_csrf_token(self):
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                          "SECRET_KEY": "test"})
        with app.app_context():
            from app.models import User
            u = User(email="a@example.com"); u.set_password("password123")
            l = TodoList(name="L", owner=u); i = Item(text="Milk", todo_list=l)
            db.session.add_all([u, l, i]); db.session.commit()
            ids = (u.id, l.id, i.id)
        c = app.test_client()
        with c.session_transaction() as s:
            s["_user_id"] = str(ids[0]); s["_fresh"] = True
        for action in ("toggle", "delete"):
            self.assertEqual(c.post(f"/lists/{ids[1]}/items/{ids[2]}/{action}").status_code, 400)
        with app.app_context():
            self.assertFalse(db.session.get(Item, ids[2]).done)
            db.session.remove(); db.drop_all(); db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
