"""Accessibility checks run against every page of the app.

Covers what can be checked from the HTML: labels, names for buttons, unique
ids, headings, the skip link, live announcements for each change, styled
error pages and form errors linked to their fields. Colour contrast is in
test_contrast.py; focus restore after a reload is in a11y.js (tested in a
real browser before release).
"""
import re
from html.parser import HTMLParser

import pytest

from app import create_app, db
from app.models import Item

PW = "password123"


class Page(HTMLParser):
    """Collects the bits of a page the checks need."""

    def __init__(self, html):
        super().__init__()
        self.tags, self.labels_for, self.ids, self.h1 = [], set(), [], 0
        self._button, self._text = None, []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "label" and a.get("for"):
            self.labels_for.add(a["for"])
        if tag == "h1":
            self.h1 += 1
        if tag == "button":
            self._button, self._text = a, []

    def handle_data(self, data):
        if self._button is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "button" and self._button is not None:
            self._button["_text"] = "".join(self._text).strip()
            self._button = None

    def find(self, tag, **attrs):
        return [a for t, a in self.tags if t == tag and all(a.get(k) == v for k, v in attrs.items())]


@pytest.fixture
def site():
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    c = app.test_client()
    c.post("/signup", data={"email": "a@example.com", "password": PW, "confirm": PW})
    c.post("/lists/", data={"name": "Groceries"})
    for text in ("Apples", "Bread", "Cheese"):
        c.post("/lists/1/items", data={"text": text})
    c.post("/lists/1/items/1/toggle")
    c.get("/lists/1")  # read pending messages

    def item_id(text):
        with app.app_context():
            return db.session.scalar(db.select(Item.id).filter_by(text=text))

    yield app, c, item_id
    with app.app_context():
        db.session.remove(); db.drop_all(); db.engine.dispose()


SIGNED_IN_PAGES = ["/lists/", "/lists/1", "/lists/1?show=done", "/lists/1/edit", "/lists/1/delete",
                   "/lists/1/items/2/edit", "/lists/1/clear-completed", "/lists/999"]
SIGNED_OUT_PAGES = ["/login", "/signup"]


def _check_page(html, url):
    page = Page(html)
    assert re.search(r'<html lang="en"', html), url
    assert re.search(r"<title>[^<]+</title>", html), url
    assert page.h1 == 1, f"{url}: one <h1> per page"
    # Skip link, and its target exists.
    assert page.find("a", **{"class": "skip-link", "href": "#main"}), url
    assert page.find("main", id="main"), url
    # One polite live region for announcements.
    assert page.find("div", id="announcer", role="status"), url
    assert len(page.ids) == len(set(page.ids)), f"{url}: duplicate ids"
    # Every visible form control has a label.
    for tag, a in page.tags:
        if tag in ("input", "select", "textarea") and a.get("type") != "hidden":
            assert a.get("id") in page.labels_for or a.get("aria-label"), f"{url}: unlabelled {a}"
    # Every button has a name.
    for tag, a in page.tags:
        if tag == "button":
            assert a.get("_text") or a.get("aria-label"), f"{url}: nameless button {a}"
    assert page.find("script", src="/static/a11y.js"), url
    return page


@pytest.mark.parametrize("url", SIGNED_IN_PAGES)
def test_signed_in_pages(site, url):
    _, c, _ = site
    _check_page(c.get(url).get_data(as_text=True), url)


@pytest.mark.parametrize("url", SIGNED_OUT_PAGES)
def test_signed_out_pages(site, url):
    app, _, _ = site
    _check_page(app.test_client().get(url).get_data(as_text=True), url)


def test_icon_and_repeated_buttons_say_which_item(site):
    _, c, _ = site
    page = Page(c.get("/lists/1").get_data(as_text=True))
    labels = [a.get("aria-label", "") for t, a in page.tags if t in ("button", "a")]
    for text in ("Apples", "Bread", "Cheese"):
        for verb in ("Move up", "Move down", "Edit", "Delete"):
            assert f"{verb}: {text}" in labels
    assert "Mark done: Bread" in labels and "Mark not done: Apples" in labels


def test_done_state_is_not_shown_by_strike_through_alone(site):
    _, c, _ = site
    assert 'Apples<span class="sr-only"> (done)</span>' in c.get("/lists/1").get_data(as_text=True)


def _announced(c, url="/lists/1"):
    html = c.get(url).get_data(as_text=True)
    region = re.search(r'<div id="announcer"[^>]*>(.*?)</div>', html, re.S).group(1)
    visible = re.findall(r"<div class=\"flash[^\"]*\" data-announce>([^<]*)</div>", html)
    return region, visible


def test_changes_are_announced(site):
    _, c, item_id = site
    c.post("/lists/1/items", data={"text": "Dates"})
    assert "Added “Dates”." in _announced(c)[0]
    c.post(f"/lists/1/items/{item_id('Bread')}/toggle")
    assert "Ticked off “Bread”." in _announced(c)[0]
    c.post(f"/lists/1/items/{item_id('Bread')}/toggle")
    assert "Marked “Bread” as not done." in _announced(c)[0]
    c.post(f"/lists/1/items/{item_id('Cheese')}/move", data={"direction": "up"})
    assert "Moved “Cheese” up: 1 of 3." in _announced(c)[0]
    c.post(f"/lists/1/items/{item_id('Cheese')}/move", data={"direction": "up"})
    assert "“Cheese” is already at the top." in _announced(c)[0]
    c.post("/lists/1/reorder", data={"order": f"{item_id('Bread')},{item_id('Cheese')}"})
    assert "New order saved." in _announced(c)[0]
    c.post(f"/lists/1/items/{item_id('Dates')}/delete")
    assert "Deleted “Dates”." in _announced(c)[1]  # visible message, read out by a11y.js


def test_messages_are_escaped(site):
    _, c, _ = site
    c.post("/lists/1/items", data={"text": "<b>x</b>"})
    region = _announced(c)[0]
    assert "<b>" not in region and "&lt;b&gt;" in region


def test_form_errors_are_tied_to_their_fields(site):
    _, c, _ = site
    html = c.post("/lists/1/items", data={"text": "", "due_date": "1800-01-01"}).get_data(as_text=True)
    page = Page(html)
    for field in ("text", "due_date"):
        (inp,) = page.find("input", id=field)
        assert inp.get("aria-invalid") == "true"
        assert inp["aria-describedby"] in page.ids


@pytest.mark.parametrize("url,heading", [("/lists/999", "Page not found"), ("/no-such-page", "Page not found")])
def test_error_pages_are_styled_and_lead_back(site, url, heading):
    _, c, _ = site
    r = c.get(url)
    html = r.get_data(as_text=True)
    assert r.status_code == 404
    assert f"<h1>{heading}</h1>" in html and 'href="/"' in html and "/static/style.css" in html


def test_expired_form_gets_a_helpful_page():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    r = app.test_client().post("/login", data={"email": "a@example.com", "password": "x"})
    assert r.status_code == 400 and "form may have expired" in r.get_data(as_text=True)


def test_css_has_focus_styles_and_screen_reader_text():
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "style.css").read_text()
    assert re.search(r"button:focus-visible[^{]*\{[^}]*outline:\s*3px solid", css)
    assert ".sr-only" in css and ".skip-link:focus" in css
    assert "prefers-reduced-motion" in css
