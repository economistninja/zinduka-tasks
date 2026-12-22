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
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE") == "1"
    # We don't use Flask-Login's separate "remember me" cookie.
    REMEMBER_COOKIE_DURATION = timedelta(seconds=0)
