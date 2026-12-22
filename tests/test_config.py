"""Hosting configuration: database URLs, pool settings, Vercel entrypoint."""
import importlib
import os
import sys
import unittest
from unittest import mock

from flask import Flask

from app import create_app
from app.config import engine_options, normalize_database_url


class DatabaseUrlTests(unittest.TestCase):
    def test_postgres_scheme_is_converted(self):
        self.assertEqual(normalize_database_url("postgres://u:p@h/db?sslmode=require"),
                         "postgresql+psycopg://u:p@h/db?sslmode=require")

    def test_postgresql_scheme_is_converted(self):
        self.assertEqual(normalize_database_url("postgresql://u:p@h:5432/db"),
                         "postgresql+psycopg://u:p@h:5432/db")

    def test_other_urls_untouched(self):
        for url in ("postgresql+psycopg://u@h/db", "sqlite:///app.db", "sqlite:///:memory:"):
            self.assertEqual(normalize_database_url(url), url)

    def test_create_app_converts_url_and_applies_pool_settings(self):
        with mock.patch("app._create_tables"):  # don't connect; no Postgres here
            app = create_app({"TESTING": True, "SECRET_KEY": "t",
                              "SQLALCHEMY_DATABASE_URI": "postgresql://u:p@db.example/x"})
        self.assertEqual(app.config["SQLALCHEMY_DATABASE_URI"],
                         "postgresql+psycopg://u:p@db.example/x")
        self.assertEqual(app.config["SQLALCHEMY_ENGINE_OPTIONS"]["pool_size"], 1)
        self.assertTrue(app.config["SQLALCHEMY_ENGINE_OPTIONS"]["pool_pre_ping"])


class EngineOptionTests(unittest.TestCase):
    def test_postgres_gets_small_pre_pinged_pool(self):
        opts = engine_options("postgresql+psycopg://u@h/db")
        self.assertTrue(opts["pool_pre_ping"])
        self.assertEqual(opts["pool_size"], 1)
        self.assertLessEqual(opts["pool_size"] + opts["max_overflow"], 5)
        self.assertLessEqual(opts["pool_recycle"], 300)
        self.assertIsNone(opts["connect_args"]["prepare_threshold"])

    def test_sqlite_keeps_defaults(self):
        self.assertEqual(engine_options("sqlite:///:memory:"), {})


class VercelTests(unittest.TestCase):
    def test_refuses_to_start_on_vercel_without_database_url(self):
        env = {"VERCEL": "1", "SECRET_KEY": "x"}
        with mock.patch.dict(os.environ, env), mock.patch("app.load_dotenv"):
            os.environ.pop("DATABASE_URL", None)
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                create_app()

    def test_force_https_defaults_on_for_vercel(self):
        import importlib
        import app.config as cfg
        try:
            for env, expected in [({"VERCEL": "1"}, True), ({"VERCEL": "1", "FORCE_HTTPS": "0"}, False),
                                  ({}, False), ({"FORCE_HTTPS": "1"}, True)]:
                with mock.patch.dict(os.environ, env, clear=False):
                    for k in ("VERCEL", "FORCE_HTTPS"):
                        if k not in env:
                            os.environ.pop(k, None)
                    importlib.reload(cfg)
                    self.assertIs(cfg.Config.FORCE_HTTPS, expected, env)
                    self.assertIs(cfg.Config.SESSION_COOKIE_SECURE, expected, env)
        finally:
            importlib.reload(cfg)

    def test_wsgi_module_exposes_flask_app(self):
        # Config reads the environment at import time, so patch it directly.
        with mock.patch("app.config.Config.SECRET_KEY", "x"), \
             mock.patch("app.config.Config.SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:"), \
             mock.patch("app.load_dotenv"):
            sys.modules.pop("wsgi", None)
            wsgi = importlib.import_module("wsgi")
        self.assertIsInstance(wsgi.app, Flask)
        self.assertEqual(wsgi.app.test_client().get("/healthz").status_code, 200)
        sys.modules.pop("wsgi", None)

    def test_startup_does_not_write_instance_folder_for_postgres(self):
        # Vercel's filesystem is read-only; only SQLite may create instance/.
        with mock.patch("os.makedirs") as makedirs:
            create_app({"TESTING": True, "SECRET_KEY": "t",
                        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
        makedirs.assert_not_called()


if __name__ == "__main__":
    unittest.main()
