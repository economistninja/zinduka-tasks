"""Every route, found automatically, must protect other users' data.

This walks the app's URL map, so routes added later (filters, reorder,
due dates...) are covered without anyone remembering to add a test:

- a signed-out visitor is sent to the login page by every list/item route;
- user B gets 404 from every route that names user A's list or item,
  for every HTTP method the route accepts, and A's data is unchanged.
"""
import pytest

from app import create_app, db
from app.models import Item, TodoList

PW = "password123"
PUBLIC = {"static", "index", "healthz", "auth.login", "auth.signup", "prefs.set_theme"}


def _snapshot():
    lists = db.session.scalars(db.select(TodoList).order_by(TodoList.id)).all()
    items = db.session.scalars(db.select(Item).order_by(Item.id)).all()
    return ([(l.id, l.user_id, l.name) for l in lists],
            [tuple(getattr(i, c.name) for c in Item.__table__.columns) for i in items])


@pytest.fixture
def world():
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    alice, bob = app.test_client(), app.test_client()
    for client, email in ((alice, "alice@example.com"), (bob, "bob@example.com")):
        client.post("/signup", data={"email": email, "password": PW, "confirm": PW})
    alice.post("/lists/", data={"name": "Alice list"})
    bob.post("/lists/", data={"name": "Bob list"})
    with app.app_context():
        a_list = db.session.scalar(db.select(TodoList.id).filter_by(name="Alice list"))
        b_list = db.session.scalar(db.select(TodoList.id).filter_by(name="Bob list"))
    alice.post(f"/lists/{a_list}/items", data={"text": "Alice item one"})
    alice.post(f"/lists/{a_list}/items", data={"text": "Alice item two"})
    with app.app_context():
        a_item = db.session.scalar(db.select(Item.id).filter_by(list_id=a_list))
    yield app, alice, bob, a_list, b_list, a_item
    with app.app_context():
        db.session.remove(); db.drop_all(); db.engine.dispose()


def _private_rules(app):
    return [r for r in app.url_map.iter_rules() if r.endpoint not in PUBLIC]


def _methods(rule):
    return sorted(m for m in rule.methods if m not in {"HEAD", "OPTIONS"})


# Field values an attacker might send to any form.
ATTACK_DATA = {"name": "pwned", "text": "pwned", "due_date": "2030-01-01", "direction": "up",
               "position": "0", "order": "1,2,3", "filter": "all", "user_id": "1", "list_id": "1"}


def test_every_route_is_covered(world):
    app = world[0]
    rules = _private_rules(app)
    assert any("item_id" in r.arguments for r in rules)
    assert any(r.endpoint == "auth.logout" for r in rules)


def test_signed_out_visitor_redirected_everywhere(world):
    app, _, _, a_list, _, a_item = world
    anon = app.test_client()
    for rule in _private_rules(app):
        url = app.url_map.bind("localhost").build(
            rule.endpoint, {k: v for k, v in {"list_id": a_list, "item_id": a_item}.items()
                            if k in rule.arguments})
        for method in _methods(rule):
            r = anon.open(url, method=method, data=ATTACK_DATA)
            assert r.status_code == 302, f"{method} {url}"
            assert "/login" in r.headers["Location"], f"{method} {url}"


def test_other_user_gets_404_everywhere(world):
    app, _, bob, a_list, b_list, a_item = world
    with app.app_context():
        before = _snapshot()
    adapter = app.url_map.bind("localhost")
    checked = 0
    for rule in _private_rules(app):
        if "list_id" not in rule.arguments:
            continue
        # Alice's list directly, and Alice's item reached through Bob's own list.
        targets = [{"list_id": a_list, "item_id": a_item}]
        if "item_id" in rule.arguments:
            targets.append({"list_id": b_list, "item_id": a_item})
        for t in targets:
            url = adapter.build(rule.endpoint, {k: v for k, v in t.items() if k in rule.arguments})
            for method in _methods(rule):
                r = bob.open(url, method=method, data=ATTACK_DATA)
                assert r.status_code == 404, f"{method} {url} -> {r.status_code}"
                assert b"Alice" not in r.data, f"{method} {url} leaked data"
                checked += 1
    assert checked >= 14
    with app.app_context():
        assert _snapshot() == before
