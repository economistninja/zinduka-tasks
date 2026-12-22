import os
from datetime import timedelta


def _database_url():
    url = os.environ.get("DATABASE_URL", "sqlite:///app.db")
    # Hosts like Render/Heroku hand out "postgres://"; SQLAlchemy needs the driver name.
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Session: survives refreshes and browser restarts, expires after 7 days.
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # In production (FORCE_HTTPS=1): redirect HTTP to HTTPS, send HSTS, and
    # only send the session cookie over HTTPS.
    FORCE_HTTPS = os.environ.get("FORCE_HTTPS") == "1"
    SESSION_COOKIE_SECURE = FORCE_HTTPS
    # We don't use Flask-Login's separate "remember me" cookie.
    REMEMBER_COOKIE_DURATION = timedelta(seconds=0)

    # Login throttling: this many failed attempts per email+IP inside the window
    # locks that pair out until the window passes.
    LOGIN_MAX_FAILURES = 5
    LOGIN_WINDOW_SECONDS = 15 * 60
