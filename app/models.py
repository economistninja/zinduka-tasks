from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy import event, func
from sqlalchemy.engine import Engine
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, login_manager


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    lists = db.relationship(
        "TodoList", back_populates="owner", cascade="all, delete-orphan"
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class TodoList(db.Model):
    __tablename__ = "lists"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    owner = db.relationship("User", back_populates="lists")
    items = db.relationship(
        "Item",
        back_populates="todo_list",
        cascade="all, delete-orphan",
        # Open items first, done items at the bottom; within each group the
        # user's manual order, and creation order for items never moved.
        order_by=lambda: (Item.done, func.coalesce(Item.position, Item.id), Item.id),
    )

    @property
    def open_count(self):
        return sum(1 for item in self.items if not item.done)

    @property
    def done_count(self):
        return sum(1 for item in self.items if item.done)


class Item(db.Model):
    __tablename__ = "items"

    id = db.Column(db.Integer, primary_key=True)
    list_id = db.Column(
        db.Integer, db.ForeignKey("lists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text = db.Column(db.String(500), nullable=False)
    done = db.Column(db.Boolean, nullable=False, default=False)
    # Added by migration 0001_items_due_date; nullable, so old rows stay valid.
    due_date = db.Column(db.Date, nullable=True)
    # Added by migration 0002_items_position. NULL sorts as the item's id,
    # which keeps never-reordered items (and new ones, at the bottom) in
    # creation order. Reordering numbers every item in the list 1..n.
    position = db.Column(db.Integer, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    todo_list = db.relationship("TodoList", back_populates="items")

    def due_status(self, today):
        """"overdue", "today", "upcoming" or None (no date, or already done)."""
        if self.due_date is None or self.done:
            return None
        if self.due_date < today:
            return "overdue"
        if self.due_date == today:
            return "today"
        return "upcoming"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record):
    # SQLite ignores foreign keys unless asked; make local dev behave like Postgres.
    if type(dbapi_connection).__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
