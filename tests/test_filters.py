"""List filters (All / Open / Done) and "clear completed"."""
import re

import pytest

from app import create_app, db
from app.models import Item, TodoList

PW = "password123"


@pytest.fixture
def ctx():
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    c = app.test_client()
    c.post("/signup", data={"email": "a@example.com", "password": PW, "confirm": PW})
    c.post("/lists/", data={"name": "Groceries"})
    c.post("/lists/", data={"name": "Other"})
    with app.app_context():
        lid = db.session.scalar(db.select(TodoList.id).filter_by(name="Groceries"))
        other = db.session.scalar(db.select(TodoList.id).filter_by(name="Other"))
    for t in ("Apples", "Bread", "Cheese", "Dates"):
        c.post(f"/lists/{lid}/items", data={"text": t})
    c.post(f"/lists/{other}/items", data={"text": "Other done"})

    def item_id(text):
        with app.app_context():
            return db.session.scalar(db.select(Item.id).filter_by(text=text))

    for t in ("Apples", "Cheese"):
        c.post(f"/lists/{lid}/items/{item_id(t)}/toggle")
    c.post(f"/lists/{other}/items/{item_id('Other done')}/toggle")
    yield app, c, lid, other, item_id
    with app.app_context():
        db.session.remove(); db.drop_all(); db.engine.dispose()


def shown(c, url):
    return re.findall(r'class="item-text">([^<]+)<', c.get(url).get_data(as_text=True))


def test_all_open_done_filters(ctx):
    _, c, lid, _, _ = ctx
    assert shown(c, f"/lists/{lid}") == ["Bread", "Dates", "Apples", "Cheese"]
    assert shown(c, f"/lists/{lid}?show=open") == ["Bread", "Dates"]
    assert shown(c, f"/lists/{lid}?show=done") == ["Apples", "Cheese"]


def test_unknown_filter_falls_back_to_all(ctx):
    _, c, lid, _, _ = ctx
    assert len(shown(c, f"/lists/{lid}?show=<script>")) == 4


def test_tabs_show_counts_and_current_tab(ctx):
    _, c, lid, _, _ = ctx
    html = c.get(f"/lists/{lid}?show=open").get_data(as_text=True)
    for label, n in (("All", 4), ("Open", 2), ("Done", 2)):
        assert re.search(rf'{label} <span class="filter-count">{n}<span class="sr-only"> items</span></span>', html)
    assert re.search(r'class="filter active"\s*aria-current="page">Open', html)
    assert html.count('aria-current="page"') == 1


def test_filter_kept_after_toggle_edit_and_delete(ctx):
    _, c, lid, _, item_id = ctx
    r = c.post(f"/lists/{lid}/items/{item_id('Bread')}/toggle", data={"show": "open"})
    assert r.headers["Location"].endswith(f"/lists/{lid}?show=open")
    r = c.post(f"/lists/{lid}/items/{item_id('Apples')}/delete", data={"show": "done"})
    assert r.headers["Location"].endswith(f"/lists/{lid}?show=done")
    r = c.post(f"/lists/{lid}/items/{item_id('Dates')}/edit?show=open", data={"text": "Fresh dates"})
    assert r.headers["Location"].endswith(f"/lists/{lid}?show=open")


def test_adding_item_from_done_view_returns_to_all(ctx):
    _, c, lid, _, _ = ctx
    r = c.post(f"/lists/{lid}/items", data={"text": "Eggs", "show": "done"})
    assert r.headers["Location"].endswith(f"/lists/{lid}")


def test_empty_filter_messages(ctx):
    _, c, lid, _, item_id = ctx
    for t in ("Bread", "Dates"):
        c.post(f"/lists/{lid}/items/{item_id(t)}/toggle")
    assert "No open items" in c.get(f"/lists/{lid}?show=open").get_data(as_text=True)


def test_clear_completed_needs_confirmation(ctx):
    _, c, lid, other, _ = ctx
    c.get(f"/lists/{lid}")  # read the "Added …" announcements first
    page = c.get(f"/lists/{lid}/clear-completed").get_data(as_text=True)
    assert "Clear completed items?" in page
    assert "Apples" in page and "Cheese" in page and "Bread" not in page
    assert len(shown(c, f"/lists/{lid}")) == 4  # GET deleted nothing

    r = c.post(f"/lists/{lid}/clear-completed", follow_redirects=True)
    assert "Cleared 2 completed items." in r.get_data(as_text=True)
    assert shown(c, f"/lists/{lid}") == ["Bread", "Dates"]
    assert shown(c, f"/lists/{other}") == ["Other done"]  # other lists untouched


def test_clear_link_only_when_something_is_done(ctx):
    _, c, lid, _, _ = ctx
    assert "Clear completed" in c.get(f"/lists/{lid}").get_data(as_text=True)
    c.post(f"/lists/{lid}/clear-completed")
    assert "Clear completed" not in c.get(f"/lists/{lid}").get_data(as_text=True)
    r = c.get(f"/lists/{lid}/clear-completed")  # nothing to clear: back to the list
    assert r.status_code == 302


def test_clear_completed_needs_csrf():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                      "SECRET_KEY": "t"})
    with app.app_context():
        from app.models import User
        u = User(email="a@example.com"); u.set_password(PW)
        lst = TodoList(name="L", owner=u); Item(text="x", done=True, todo_list=lst)
        db.session.add(u); db.session.commit(); ids = (u.id, lst.id)
    c = app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = str(ids[0]); s["_fresh"] = True
    assert c.post(f"/lists/{ids[1]}/clear-completed").status_code == 400
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Item.id))) == 1
        db.session.remove(); db.drop_all(); db.engine.dispose()
