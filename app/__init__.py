import os

from dotenv import load_dotenv
from flask import Flask, redirect, request, url_for
from flask_login import LoginManager, current_user
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import text
from werkzeug.middleware.proxy_fix import ProxyFix

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()


def create_app(config_overrides=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)

    from .config import Config

    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    if not app.config.get("SECRET_KEY"):
        if os.environ.get("FLASK_DEBUG") == "1" or app.config.get("TESTING"):
            app.config["SECRET_KEY"] = "dev-only-insecure-key"
        else:
            raise RuntimeError("SECRET_KEY must be set in production.")

    # Render (and most hosts) terminate HTTPS at a proxy and forward plain HTTP.
    # Trust one hop of X-Forwarded-* so the app sees the real scheme and client IP.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.instance_path, exist_ok=True)

    if app.config.get("TESTING"):
        from . import throttle

        throttle.reset_all()  # each test app starts with a clean login-failure count

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to see your lists."
    login_manager.login_message_category = "info"

    from . import models  # noqa: F401  (register models)
    from .auth import bp as auth_bp
    from .lists import bp as lists_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(lists_bp)

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for("lists.index"))
        return redirect(url_for("auth.login"))

    @app.route("/healthz")
    def healthz():
        # Used by the host's health check: proves the app and database are reachable.
        db.session.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.before_request
    def force_https():
        if app.config["FORCE_HTTPS"] and not request.is_secure and request.path != "/healthz":
            return redirect(request.url.replace("http://", "https://", 1), code=301)

    @app.after_request
    def security_headers(response):
        # Stop the browser's back button from showing list pages after logout.
        if current_user.is_authenticated:
            response.headers["Cache-Control"] = "no-store"
        if app.config["FORCE_HTTPS"]:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'none'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        )
        return response

    with app.app_context():
        db.create_all()
        # Close the connections used for setup so forked gunicorn workers
        # (with --preload) each open their own instead of sharing a socket.
        # (Not for in-memory SQLite, used by tests: closing it erases it.)
        if db.engine.url.database not in (None, "", ":memory:"):
            db.engine.dispose()

    return app
