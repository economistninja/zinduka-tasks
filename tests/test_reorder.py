"""Reordering items: move up/down buttons and drag-and-drop order posts."""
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
    c.post("/lists/", data={"name": "L"})
    c.post("/lists/", data={"name": "Other"})
    for t in ("A", "B", "C", "D"):
        c.post("/lists/1/items", data={"text": t})
    c.post("/lists/2/items", data={"text": "X"})

    def iid(text):
        with app.app_context():
            return db.session.scalar(db.select(Item.id).filter_by(text=text))

    yield app, c, iid
    with app.app_context():
        db.session.remove(); db.drop_all(); db.engine.dispose()


def order(c, url="/lists/1"):
    return re.findall(r'class="item-text">([^<]+)<', c.get(url).get_data(as_text=True))


def move(c, iid, direction, **extra):
    return c.post(f"/lists/1/items/{iid}/move", data={"direction": direction, **extra})


def test_default_order_is_creation_order(ctx):
    _, c, _ = ctx
    assert order(c) == ["A", "B", "C", "D"]


def test_move_up_and_down(ctx):
    _, c, iid = ctx
    r = move(c, iid("C"), "up", show="open")
    assert r.status_code == 302
    # Lands back on the moved item (and keeps the filter) for keyboard users.
    assert r.headers["Location"].endswith(f"/lists/1?show=open#item-{iid('C')}")
    assert order(c) == ["A", "C", "B", "D"]
    move(c, iid("A"), "down")
    assert order(c) == ["C", "A", "B", "D"]


def test_moving_past_the_ends_does_nothing(ctx):
    _, c, iid = ctx
    move(c, iid("A"), "up"); move(c, iid("D"), "down")
    assert order(c) == ["A", "B", "C", "D"]


def test_edge_buttons_are_disabled(ctx):
    _, c, _ = ctx
    html = c.get("/lists/1").get_data(as_text=True)
    assert re.search(r'aria-label="Move up: A"[^>]*disabled', html)
    assert re.search(r'aria-label="Move down: D"[^>]*disabled', html)
    assert not re.search(r'aria-label="Move up: B"[^>]*disabled', html)


def test_done_items_stay_below_open_items(ctx):
    _, c, iid = ctx
    c.post(f"/lists/1/items/{iid('B')}/toggle")
    c.post(f"/lists/1/items/{iid('D')}/toggle")
    assert order(c) == ["A", "C", "B", "D"]
    move(c, iid("B"), "up")  # first of the done group: stays there
    assert order(c) == ["A", "C", "B", "D"]
    move(c, iid("D"), "up")
    assert order(c) == ["A", "C", "D", "B"]
    c.post("/lists/1/reorder", data={"order": ",".join(str(iid(t)) for t in "DBAC")})
    assert order(c) == ["A", "C", "D", "B"]  # done items can't jump above open ones


def test_new_items_go_to_the_bottom_of_open_items(ctx):
    _, c, iid = ctx
    move(c, iid("D"), "up")
    c.post(f"/lists/1/items/{iid('A')}/toggle")
    c.post("/lists/1/items", data={"text": "E"})
    # After moving D up: A B D C. A is done, so: B D C (open), then E, then A.
    assert order(c) == ["B", "D", "C", "E", "A"]


def test_drag_and_drop_order(ctx):
    _, c, iid = ctx
    ids = ",".join(str(iid(t)) for t in "DACB")
    r = c.post("/lists/1/reorder", data={"order": ids})
    assert r.status_code == 302
    assert order(c) == ["D", "A", "C", "B"]


def test_reorder_with_filter_keeps_hidden_items_in_place(ctx):
    _, c, iid = ctx
    c.post(f"/lists/1/items/{iid('B')}/toggle")  # A C D open, B done
    r = c.post("/lists/1/reorder", data={"order": f"{iid('D')},{iid('A')},{iid('C')}", "show": "open"})
    assert r.headers["Location"].endswith("/lists/1?show=open")
    assert order(c) == ["D", "A", "C", "B"]


@pytest.mark.parametrize("bad", ["", "abc", "1,1", "999", "1,2,3,4,5"])
def test_reorder_rejects_bad_input(ctx, bad):
    _, c, _ = ctx
    assert c.post("/lists/1/reorder", data={"order": bad}).status_code == 400
    assert order(c) == ["A", "B", "C", "D"]


def test_reorder_rejects_items_from_another_list(ctx):
    _, c, iid = ctx
    r = c.post("/lists/1/reorder", data={"order": f"{iid('X')},{iid('A')}"})
    assert r.status_code == 400
    assert order(c, "/lists/2") == ["X"] and order(c) == ["A", "B", "C", "D"]


def test_reorder_rejects_another_users_items(ctx):
    app, c, iid = ctx
    bob = app.test_client()
    bob.post("/signup", data={"email": "b@example.com", "password": PW, "confirm": PW})
    bob.post("/lists/", data={"name": "Bob"})
    with app.app_context():
        bob_list = db.session.scalar(db.select(TodoList.id).filter_by(name="Bob"))
    # Bob posts Alice's item ids to his own list's reorder endpoint.
    r = bob.post(f"/lists/{bob_list}/reorder", data={"order": f"{iid('A')},{iid('B')}"})
    assert r.status_code == 400
    with app.app_context():
        assert db.session.scalars(db.select(Item.position).filter(Item.list_id == 1)).all() == [None] * 4


def test_move_rejects_bad_direction(ctx):
    _, c, iid = ctx
    assert move(c, iid("B"), "sideways").status_code == 400


def test_script_is_external_and_served(ctx):
    _, c, _ = ctx
    html = c.get("/lists/1").get_data(as_text=True)
    assert '<script src="/static/reorder.js" defer></script>' in html
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)  # no inline scripts
    assert c.get("/static/reorder.js").status_code == 200


def test_move_and_reorder_need_csrf():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    with app.app_context():
        from app.models import User
        u = User(email="a@example.com"); u.set_password(PW)
        lst = TodoList(name="L", owner=u)
        a, b = Item(text="A", todo_list=lst), Item(text="B", todo_list=lst)
        db.session.add(u); db.session.commit(); ids = (u.id, lst.id, a.id, b.id)
    c = app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = str(ids[0]); s["_fresh"] = True
    assert c.post(f"/lists/{ids[1]}/items/{ids[3]}/move", data={"direction": "up"}).status_code == 400
    assert c.post(f"/lists/{ids[1]}/reorder", data={"order": f"{ids[3]},{ids[2]}"}).status_code == 400
    with app.app_context():
        assert db.session.scalars(db.select(Item.position)).all() == [None, None]
        db.session.remove(); db.drop_all(); db.engine.dispose()
