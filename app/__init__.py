import os

from dotenv import load_dotenv
from flask import Flask, redirect, url_for
from flask_login import LoginManager, current_user
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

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

    os.makedirs(app.instance_path, exist_ok=True)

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

    @app.after_request
    def no_cache_for_private_pages(response):
        # Stop the browser's back button from showing list pages after logout.
        if current_user.is_authenticated:
            response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    with app.app_context():
        db.create_all()

    return app
