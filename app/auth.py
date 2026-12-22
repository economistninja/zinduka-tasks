from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from . import db, throttle
from .forms import LoginForm, SignupForm
from .models import User

bp = Blueprint("auth", __name__)


def _normalize_email(raw):
    return (raw or "").strip().lower()


def _safe_next(target):
    """Only allow redirects to paths on this site (blocks open redirects)."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def _start_session(user):
    session.clear()  # drop anything from before login (session fixation)
    session.permanent = True  # honour PERMANENT_SESSION_LIFETIME
    login_user(user)


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("lists.index"))

    form = SignupForm()
    if form.validate_on_submit():
        email = _normalize_email(form.email.data)
        if db.session.scalar(db.select(User).filter_by(email=email)):
            form.email.errors.append("An account with this email already exists. Log in instead.")
        else:
            user = User(email=email)
            user.set_password(form.password.data)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:  # two sign-ups racing for the same email
                db.session.rollback()
                form.email.errors.append("An account with this email already exists. Log in instead.")
            else:
                _start_session(user)
                flash("Welcome! Your account has been created.", "success")
                return redirect(url_for("lists.index"))

    status = 400 if request.method == "POST" else 200
    return render_template("auth/signup.html", form=form), status


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("lists.index"))

    form = LoginForm()
    error = None
    status = 400 if request.method == "POST" else 200
    if form.validate_on_submit():
        email = _normalize_email(form.email.data)
        key = (email, request.remote_addr)
        wait = throttle.seconds_until_allowed(key)
        if wait:
            minutes = max(1, round(wait / 60))
            error = (
                "Too many failed login attempts. "
                f"Please wait {minutes} minute{'s' if minutes != 1 else ''} and try again."
            )
            status = 429
        else:
            user = db.session.scalar(db.select(User).filter_by(email=email))
            # Same message for unknown email and wrong password, so attackers
            # can't use the login form to find out who has an account.
            if user is None or not user.check_password(form.password.data):
                throttle.record_failure(key)
                error = "Incorrect email or password."
            else:
                throttle.reset(key)
                next_url = _safe_next(request.args.get("next"))
                _start_session(user)
                return redirect(next_url or url_for("lists.index"))

    return render_template("auth/login.html", form=form, error=error), status


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
