"""Schema migrations must upgrade the live database without losing data.

Builds a database with the schema production had before migrations
existed (no items.due_date, no schema_migrations table), fills it with
data, then starts the app on it. Runs on SQLite, and on Postgres when
TEST_DATABASE_URL is set (CI).
"""
import os
import tempfile
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa

from app import create_app, db
from app.migrations import MIGRATIONS

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)


def _old_schema(md):
    """The tables exactly as the live database had them before 0001."""
    sa.Table("users", md,
             sa.Column("id", sa.Integer, primary_key=True),
             sa.Column("email", sa.String(254), nullable=False, unique=True),
             sa.Column("password_hash", sa.String(255), nullable=False),
             sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    sa.Table("lists", md,
             sa.Column("id", sa.Integer, primary_key=True),
             sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
             sa.Column("name", sa.String(100), nullable=False),
             sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    sa.Table("items", md,
             sa.Column("id", sa.Integer, primary_key=True),
             sa.Column("list_id", sa.Integer, sa.ForeignKey("lists.id", ondelete="CASCADE"), nullable=False),
             sa.Column("text", sa.String(500), nullable=False),
             sa.Column("done", sa.Boolean, nullable=False),
             sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    return md


@pytest.fixture
def old_db():
    url = os.environ.get("TEST_DATABASE_URL")
    path = None
    if not url:
        fd, path = tempfile.mkstemp(suffix=".db"); os.close(fd)
        url = "sqlite:///" + path.replace("\\", "/")
    engine = sa.create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    with engine.begin() as conn:
        for t in ("items", "lists", "users", "schema_migrations"):
            conn.execute(sa.text(f"DROP TABLE IF EXISTS {t}" + (" CASCADE" if conn.dialect.name == "postgresql" else "")))
        md = _old_schema(sa.MetaData())
        md.create_all(conn)
        conn.execute(md.tables["users"].insert(), [
            {"id": 1, "email": "judge@example.com", "password_hash": "hash", "created_at": NOW}])
        conn.execute(md.tables["lists"].insert(), [
            {"id": 1, "user_id": 1, "name": "ATF demo list", "created_at": NOW}])
        conn.execute(md.tables["items"].insert(), [
            {"id": i, "list_id": 1, "text": f"Item {i}", "done": i % 2 == 0, "created_at": NOW}
            for i in range(1, 6)])
        if conn.dialect.name == "postgresql":  # keep sequences past the inserted ids
            for t in ("users", "lists", "items"):
                conn.execute(sa.text(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), (SELECT MAX(id) FROM {t}))"))
    engine.dispose()
    yield url
    if path:
        os.remove(path)


def _start(url):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": url, "SECRET_KEY": "t"})
    return app


def test_upgrade_adds_column_and_keeps_every_row(old_db):
    app = _start(old_db)
    with app.app_context():
        cols = {c["name"] for c in sa.inspect(db.engine).get_columns("items")}
        assert {"due_date", "position"} <= cols
        assert db.session.execute(sa.text("SELECT COUNT(*) FROM items WHERE position IS NOT NULL")).scalar() == 0
        rows = db.session.execute(sa.text(
            "SELECT id, text, done, due_date FROM items ORDER BY id")).all()
        assert [(r.id, r.text, bool(r.done), r.due_date) for r in rows] == [
            (i, f"Item {i}", i % 2 == 0, None) for i in range(1, 6)]
        assert db.session.execute(sa.text("SELECT name FROM lists")).scalar() == "ATF demo list"
        assert db.session.execute(sa.text("SELECT email FROM users")).scalar() == "judge@example.com"
        versions = db.session.execute(sa.text("SELECT version FROM schema_migrations")).scalars().all()
        assert versions == [v for v, _ in MIGRATIONS]
        db.session.remove(); db.engine.dispose()


def test_upgraded_db_works_with_the_app(old_db):
    app = _start(old_db)
    with app.app_context():
        from app.models import Item
        item = db.session.get(Item, 1)
        item.due_date = datetime(2030, 1, 1).date()
        db.session.add(Item(text="New after upgrade", list_id=1))
        db.session.commit()
        assert db.session.get(Item, 1).due_date.year == 2030
        from app.models import TodoList
        # Never-reordered rows keep creation order; the new item is last.
        texts = [i.text for i in db.session.get(TodoList, 1).items if not i.done]
        assert texts == ["Item 1", "Item 3", "Item 5", "New after upgrade"]
        db.session.remove(); db.engine.dispose()


def test_migrations_run_once_and_restart_is_safe(old_db):
    for _ in range(3):  # every cold start runs this
        app = _start(old_db)
        with app.app_context():
            n = db.session.execute(sa.text("SELECT COUNT(*) FROM schema_migrations")).scalar()
            assert n == len(MIGRATIONS)
            assert db.session.execute(sa.text("SELECT COUNT(*) FROM items")).scalar() == 5
            db.session.remove(); db.engine.dispose()


def test_fresh_database_gets_full_schema_and_records_versions():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "t"})
    with app.app_context():
        assert "due_date" in {c["name"] for c in sa.inspect(db.engine).get_columns("items")}
        n = db.session.execute(sa.text("SELECT COUNT(*) FROM schema_migrations")).scalar()
        assert n == len(MIGRATIONS)
        db.session.remove(); db.drop_all(); db.engine.dispose()
