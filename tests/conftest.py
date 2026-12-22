"""pytest setup.

Tests build apps with an in-memory SQLite database. When TEST_DATABASE_URL
is set (CI does this for its Postgres job), those apps use that database
instead, so the whole suite also runs against real Postgres.
"""
import os

import app as app_package

_TEST_DB = os.environ.get("TEST_DATABASE_URL")

if _TEST_DB:
    _create_app = app_package.create_app

    def _create_app_on_test_db(config_overrides=None):
        overrides = dict(config_overrides or {})
        if overrides.get("SQLALCHEMY_DATABASE_URI") == "sqlite:///:memory:":
            overrides["SQLALCHEMY_DATABASE_URI"] = _TEST_DB
        return _create_app(overrides)

    # Test modules do `from app import create_app` after this runs.
    app_package.create_app = _create_app_on_test_db
