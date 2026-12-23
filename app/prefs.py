"""Display preferences that don't need an account: the colour theme.

The choice lives in a cookie and is applied on the server (data-theme on
<html>), so it works without JavaScript and never flashes the wrong theme.
"auto" follows the device setting (prefers-color-scheme).
"""
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, redirect, request, url_for

from .auth import _safe_next
from .forms import ConfirmForm

bp = Blueprint("prefs", __name__)

THEMES = ("auto", "dark", "light")
LABELS = {"auto": "Auto", "dark": "Dark", "light": "Light"}
COOKIE = "theme"


def current_theme():
    value = request.cookies.get(COOKIE)
    return value if value in THEMES else "auto"


def next_theme(theme):
    return THEMES[(THEMES.index(theme) + 1) % len(THEMES)]


def back_path():
    """Where the toggle should return to: this page, if it can be loaded again.

    A page rendered from a POST (a form shown again with errors) can't be
    revisited with GET, so go back to the page the form was sent from.
    """
    if request.method == "GET":
        return request.full_path if request.query_string else request.path
    ref = urlsplit(request.referrer or "")
    if ref.netloc == request.host and ref.path.startswith("/"):
        return ref.path + (f"?{ref.query}" if ref.query else "")
    return url_for("index")


@bp.app_context_processor
def inject_theme():
    theme = current_theme()
    return {"theme": theme, "theme_label": LABELS[theme], "theme_next": next_theme(theme),
            "theme_next_label": LABELS[next_theme(theme)], "theme_back": back_path}


@bp.route("/theme", methods=["POST"])
def set_theme():
    if not ConfirmForm().validate_on_submit():
        abort(400)
    theme = request.form.get("theme")
    if theme not in THEMES:
        abort(400)
    target = _safe_next(request.form.get("next")) or url_for("index")
    response = redirect(target)
    response.set_cookie(
        COOKIE, theme, max_age=365 * 24 * 3600, httponly=True, samesite="Lax",
        secure=current_app.config["SESSION_COOKIE_SECURE"],
    )
    return response
