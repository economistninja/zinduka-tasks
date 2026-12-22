"""Small, additive schema migrations, run automatically at start-up.

Why not just db.create_all()? It creates missing *tables* but never changes
existing ones, so a new column on `items` would never reach the live
database. Each migration here runs once per database and is recorded in
the `schema_migrations` table.

Rules for adding one:
- Additive only: new nullable columns, new tables or indexes. Never drop,
  rename or rewrite existing data; old app instances still running during
  a deploy must keep working against the new schema.
- Idempotent: check before changing, so a database that create_all built
  with the column already in place just records the version.

They run inside the same transaction and Postgres advisory lock as
create_all (see app._create_tables), so concurrent cold starts take turns.
"""
from sqlalchemy import inspect, text


def _add_column(table, column, ddl_type):
    def migrate(conn):
        existing = {c["name"] for c in inspect(conn).get_columns(table)}
        if column not in existing:
            # Nullable with no default: instant in Postgres (no table rewrite),
            # and every existing row simply gets NULL.
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}"))
    return migrate


# (version, function). Append only; never edit or reorder applied ones.
MIGRATIONS = [
    ("0001_items_due_date", _add_column("items", "due_date", "DATE")),
    # NULL means "not reordered yet": such items sort by id, i.e. creation order.
    ("0002_items_position", _add_column("items", "position", "INTEGER")),
]


def run_migrations(conn):
    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version VARCHAR(100) PRIMARY KEY,"
        " applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    ))
    done = {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))}
    applied = []
    for version, migrate in MIGRATIONS:
        if version in done:
            continue
        migrate(conn)
        conn.execute(text("INSERT INTO schema_migrations (version) VALUES (:v)"), {"v": version})
        applied.append(version)
    return applied
