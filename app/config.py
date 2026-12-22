import os
from datetime import timedelta


def normalize_database_url(url):
    """Point Postgres URLs at the psycopg 3 driver.

    Neon, Vercel, Render and Heroku hand out "postgres://" or "postgresql://";
    SQLAlchemy would read those as psycopg2, which isn't installed.
    """
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def engine_options(url):
    """Connection-pool settings suited to the database in use."""
    if not url.startswith("postgresql"):
        return {}  # SQLite (local dev and tests): SQLAlchemy's defaults are right.
    return {
        # Serverless instances freeze between requests, and Neon closes idle
        # connections; check each connection before use and recycle old ones.
        "pool_pre_ping": True,
        "pool_recycle": 300,
        # Small pool: each serverless instance keeps at most 1 idle connection
        # and opens up to 4 more under concurrent load, so many instances
        # don't exhaust Neon's connection limit.
        "pool_size": 1,
        "max_overflow": 4,
        "pool_timeout": 10,
        "connect_args": {
            "connect_timeout": 10,
            # Don't use server-side prepared statements, so Neon's pooled
            # (PgBouncer) connection string is safe to use as well.
            "prepare_threshold": None,
        },
    }


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = normalize_database_url(
        os.environ.get("DATABASE_URL", "sqlite:///app.db")
    )

    # Session: survives refreshes and browser restarts, expires after 7 days.
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # In production (FORCE_HTTPS=1): redirect HTTP to HTTPS, send HSTS, and
    # only send the session cookie over HTTPS.
    # On by default on Vercel (always HTTPS); FORCE_HTTPS=0 turns it off.
    FORCE_HTTPS = os.environ.get("FORCE_HTTPS", "1" if os.environ.get("VERCEL") == "1" else "0") == "1"
    SESSION_COOKIE_SECURE = FORCE_HTTPS
    # We don't use Flask-Login's separate "remember me" cookie.
    REMEMBER_COOKIE_DURATION = timedelta(seconds=0)

    # "Today" for due dates and overdue highlighting. The app has no
    # JavaScript to read each browser's time zone, so it uses this one.
    APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Africa/Nairobi")

    # Login throttling: this many failed attempts per email+IP inside the window
    # locks that pair out until the window passes.
    LOGIN_MAX_FAILURES = 5
    LOGIN_WINDOW_SECONDS = 15 * 60
