"""Dark mode: follows the device by default; the toggle is remembered in a cookie."""
import re

import pytest

from app import create_app


def _app(**extra):
    cfg = {"TESTING": True, "WTF_CSRF_ENABLED": False,
           "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"}
    cfg.update(extra)
    return create_app(cfg)


@pytest.fixture
def client():
    return _app().test_client()


def _html_tag(client, path="/login"):
    return re.search(r"<html[^>]*>", client.get(path).get_data(as_text=True)).group(0)


def test_default_follows_the_device(client):
    page = client.get("/login").get_data(as_text=True)
    assert "data-theme" not in _html_tag(client)
    assert '<meta name="color-scheme" content="light dark">' in page
    assert "Theme: Auto" in page
    assert 'name="theme" value="dark"' in page  # next step in the cycle


@pytest.mark.parametrize("choice,next_choice", [("dark", "light"), ("light", "auto"), ("auto", "dark")])
def test_choice_is_remembered(client, choice, next_choice):
    r = client.post("/theme", data={"theme": choice, "next": "/signup"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/signup")
    cookie = r.headers["Set-Cookie"]
    assert f"theme={choice}" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "Max-Age=31536000" in cookie
    tag = _html_tag(client)
    if choice == "auto":
        assert "data-theme" not in tag
    else:
        assert f'data-theme="{choice}"' in tag
    assert f'name="theme" value="{next_choice}"' in client.get("/login").get_data(as_text=True)


def test_bad_values_are_rejected_or_ignored(client):
    assert client.post("/theme", data={"theme": "purple"}).status_code == 400
    client.set_cookie("theme", '"><script>')
    assert "data-theme" not in _html_tag(client)


def test_redirect_stays_on_this_site(client):
    for target in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
        r = client.post("/theme", data={"theme": "dark", "next": target})
        assert r.status_code == 302 and "evil" not in r.headers["Location"]
        assert "javascript" not in r.headers["Location"]


def test_toggle_needs_csrf_token():
    c = _app(WTF_CSRF_ENABLED=True).test_client()
    assert c.post("/theme", data={"theme": "dark"}).status_code == 400


def test_cookie_is_secure_when_https_is_forced():
    c = _app(SESSION_COOKIE_SECURE=True).test_client()
    assert "Secure" in c.post("/theme", data={"theme": "dark"}).headers["Set-Cookie"]


def test_toggle_is_on_every_page(client):
    for path in ("/login", "/signup"):
        assert 'action="/theme"' in client.get(path).get_data(as_text=True)


def test_toggle_on_a_page_shown_after_a_post_returns_somewhere_loadable(client):
    # A login form shown again with an error is rendered by POST /login; a
    # form re-shown by a POST-only URL must not send the toggle back there.
    page = client.post("/login", data={"email": "", "password": ""},
                       headers={"Referer": "http://localhost/login?next=%2Flists%2F"}).get_data(as_text=True)
    assert 'name="next" value="/login?next=%2Flists%2F"' in page
    page = client.post("/login", data={"email": "", "password": ""},
                       headers={"Referer": "https://evil.example/x"}).get_data(as_text=True)
    assert 'name="next" value="/"' in page
