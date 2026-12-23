import os

from dotenv import load_dotenv
from flask import Flask, redirect, request, url_for, render_template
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

    from .config import Config, engine_options, normalize_database_url

    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    on_vercel = os.environ.get("VERCEL") == "1"
    if on_vercel and not os.environ.get("DATABASE_URL"):
        # Serverless disks are ephemeral: SQLite data would silently vanish.
        raise RuntimeError("DATABASE_URL must be set on Vercel (use the Neon connection string).")

    uri = normalize_database_url(app.config["SQLALCHEMY_DATABASE_URI"])
    app.config["SQLALCHEMY_DATABASE_URI"] = uri
    app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS", engine_options(uri))

    if not app.config.get("SECRET_KEY"):
        if os.environ.get("FLASK_DEBUG") == "1" or app.config.get("TESTING"):
            app.config["SECRET_KEY"] = "dev-only-insecure-key"
        else:
            raise RuntimeError("SECRET_KEY must be set in production.")

    # Vercel and Render terminate HTTPS at a proxy and forward plain HTTP.
    # Trust one hop of X-Forwarded-* so the app sees the real scheme and client IP.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # No os.makedirs(instance_path) here: Vercel's filesystem is read-only, and
    # Flask-SQLAlchemy creates the instance folder itself when SQLite needs it.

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
    from .prefs import bp as prefs_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(lists_bp)
    app.register_blueprint(prefs_bp)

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

    from werkzeug.exceptions import HTTPException

    @app.errorhandler(HTTPException)
    def http_error(error):
        # Our own styled page (with the header and a way back) instead of the
        # bare default, for 400/403/404/405 and friends.
        if error.code is None or error.code < 400:
            return error
        return render_template("error.html", error=error), error.code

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
            "default-src 'self'; script-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        )
        return response

    with app.app_context():
        _create_tables()
        # Close the connections used for setup so forked gunicorn workers
        # (with --preload) each open their own instead of sharing a socket.
        # (Not for in-memory SQLite, used by tests: closing it erases it.)
        if db.engine.url.database not in (None, "", ":memory:"):
            db.engine.dispose()

    return app


# Arbitrary constant identifying this app's "create tables" lock in Postgres.
_SCHEMA_LOCK_ID = 7_240_001


def _create_tables():
    """Create any missing tables. Safe when many instances start at once.

    On a serverless cold start several instances can run this concurrently;
    a Postgres advisory lock makes them take turns, so two never try to
    create the same table. Existing tables are left untouched; additive
    column changes for them come from app/migrations.py, in the same
    transaction, so a failed migration rolls back completely.
    """
    from .migrations import run_migrations

    with db.engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _SCHEMA_LOCK_ID})
        db.metadata.create_all(conn)
        run_migrations(conn)
