"""Due dates on items, and overdue highlighting."""
from datetime import date, timedelta

import pytest

from app import create_app, db
from app.lists import nice_date, today
from app.models import Item

PW = "password123"


@pytest.fixture
def ctx():
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    c = app.test_client()
    c.post("/signup", data={"email": "a@example.com", "password": PW, "confirm": PW})
    c.post("/lists/", data={"name": "Work"})
    with app.app_context():
        t = today()

    def item(text):
        with app.app_context():
            return db.session.scalar(db.select(Item).filter_by(text=text))

    yield app, c, t, item
    with app.app_context():
        db.session.remove(); db.drop_all(); db.engine.dispose()


def add(c, text, due=""):
    return c.post("/lists/1/items", data={"text": text, "due_date": due})


def test_add_with_and_without_due_date(ctx):
    _, c, t, item = ctx
    add(c, "Dated", (t + timedelta(days=3)).isoformat())
    add(c, "Undated")
    assert item("Dated").due_date == t + timedelta(days=3)
    assert item("Undated").due_date is None


@pytest.mark.parametrize("bad, message", [
    ("31/12/2026", "Enter a valid date"),
    ("2026-02-30", "Enter a valid date"),
    ("1899-01-01", "between 2000 and 2100"),
])
def test_invalid_due_dates_rejected(ctx, bad, message):
    _, c, _, item = ctx
    r = add(c, "Bad", bad)
    assert r.status_code == 400
    assert message in r.get_data(as_text=True)
    assert item("Bad") is None


def test_overdue_today_and_upcoming_labels(ctx):
    _, c, t, item = ctx
    add(c, "Late", (t - timedelta(days=2)).isoformat())
    add(c, "Now", t.isoformat())
    add(c, "Later", (t + timedelta(days=5)).isoformat())
    html = c.get("/lists/1").get_data(as_text=True)
    assert f"Overdue · was due {nice_date(t - timedelta(days=2), t)}" in html
    assert html.count('class="item overdue"') == 1
    assert "Due today" in html
    assert f"Due {nice_date(t + timedelta(days=5), t)}" in html


def test_done_items_are_never_overdue(ctx):
    _, c, t, item = ctx
    add(c, "Late but done", (t - timedelta(days=2)).isoformat())
    c.post(f"/lists/1/items/{item('Late but done').id}/toggle")
    html = c.get("/lists/1").get_data(as_text=True)
    assert "Overdue" not in html
    assert "overdue" not in c.get("/lists/").get_data(as_text=True)


def test_overview_counts_overdue(ctx):
    _, c, t, _ = ctx
    add(c, "Late 1", (t - timedelta(days=1)).isoformat())
    add(c, "Late 2", (t - timedelta(days=9)).isoformat())
    add(c, "Fine", (t + timedelta(days=1)).isoformat())
    assert '<span class="badge badge-overdue">2 overdue</span>' in c.get("/lists/").get_data(as_text=True)


def test_edit_changes_and_clears_due_date(ctx):
    _, c, t, item = ctx
    add(c, "Task", t.isoformat())
    iid = item("Task").id
    page = c.get(f"/lists/1/items/{iid}/edit").get_data(as_text=True)
    assert f'value="{t.isoformat()}"' in page
    c.post(f"/lists/1/items/{iid}/edit", data={"text": "Task", "due_date": "2030-05-01"})
    assert item("Task").due_date == date(2030, 5, 1)
    c.post(f"/lists/1/items/{iid}/edit", data={"text": "Task", "due_date": ""})
    assert item("Task").due_date is None


def test_nice_date_adds_year_only_when_different():
    assert nice_date(date(2026, 12, 24), date(2026, 12, 23)) == "Thu 24 Dec"
    assert nice_date(date(2027, 1, 5), date(2026, 12, 23)) == "Tue 5 Jan 2027"
    assert nice_date(None) == ""


def test_today_uses_app_timezone(ctx):
    app = ctx[0]
    with app.app_context():
        app.config["APP_TIMEZONE"] = "Pacific/Kiritimati"  # UTC+14
        ahead = today()
        app.config["APP_TIMEZONE"] = "Pacific/Pago_Pago"   # UTC-11
        behind = today()
    assert (ahead - behind).days == 1
