from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from sqlalchemy import func

from . import db
from .forms import ConfirmForm, ItemForm, ListNameForm
from .models import Item, TodoList

bp = Blueprint("lists", __name__, url_prefix="/lists")


@bp.app_template_filter("nice_date")
def nice_date(value, today=None):
    """e.g. "Wed 24 Dec", with the year added when it isn't this year."""
    if value is None:
        return ""
    text = f"{value:%a} {value.day} {value:%b}"
    if today is not None and value.year != today.year:
        text += f" {value.year}"
    return text


def _own_list_or_404(list_id):
    """Fetch a list only if it belongs to the current user.

    Someone else's list gives 404, not 403, so IDs can't be probed to learn
    which lists exist.
    """
    todo_list = db.session.scalar(
        db.select(TodoList).filter_by(id=list_id, user_id=current_user.id)
    )
    if todo_list is None:
        abort(404)
    return todo_list


def _own_item_or_404(list_id, item_id):
    """Fetch an item only if it is in this list and the list is the user's."""
    item = db.session.scalar(
        db.select(Item)
        .join(TodoList)
        .where(Item.id == item_id, Item.list_id == list_id, TodoList.user_id == current_user.id)
    )
    if item is None:
        abort(404)
    return item


def today():
    """Today's date in the app's time zone (APP_TIMEZONE)."""
    return datetime.now(ZoneInfo(current_app.config["APP_TIMEZONE"])).date()


def _own_lists_with_open_counts():
    """The user's lists with open and overdue item counts, in a single query."""
    open_count = (
        db.select(func.count(Item.id))
        .where(Item.list_id == TodoList.id, Item.done.is_(False))
        .correlate(TodoList)
        .scalar_subquery()
    )
    overdue_count = (
        db.select(func.count(Item.id))
        .where(Item.list_id == TodoList.id, Item.done.is_(False), Item.due_date < today())
        .correlate(TodoList)
        .scalar_subquery()
    )
    return db.session.execute(
        db.select(TodoList, open_count.label("open_count"), overdue_count.label("overdue_count"))
        .filter_by(user_id=current_user.id)
        .order_by(TodoList.created_at, TodoList.id)
    ).all()


FILTERS = ("all", "open", "done")


def _current_filter(value):
    """The list filter from a query string or form field; anything unknown is "all"."""
    return value if value in FILTERS else "all"


def _back_to_list(todo_list, show=None, anchor=None):
    show = _current_filter(show)
    args = {"list_id": todo_list.id, "_anchor": anchor}
    if show != "all":
        args["show"] = show
    return redirect(url_for("lists.show", **args))


def _render_list(todo_list, form, show="all", status=200):
    show = _current_filter(show)
    if show == "open":
        visible = [i for i in todo_list.items if not i.done]
    elif show == "done":
        visible = [i for i in todo_list.items if i.done]
    else:
        visible = list(todo_list.items)
    # First/last within its group (open or done), for the move buttons.
    edges = set()
    for group in ([i for i in todo_list.items if not i.done], [i for i in todo_list.items if i.done]):
        if group:
            edges.add(("first", group[0].id)); edges.add(("last", group[-1].id))
    return render_template(
        "lists/show.html", todo_list=todo_list, form=form, show=show, visible=visible,
        today=today(), edges=edges,
    ), status


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    form = ListNameForm()
    if form.validate_on_submit():
        todo_list = TodoList(name=form.name.data, user_id=current_user.id)
        db.session.add(todo_list)
        db.session.commit()
        flash(f"Created list “{todo_list.name}”.", "success")
        return redirect(url_for("lists.index"))

    status = 400 if request.method == "POST" else 200
    return render_template(
        "lists/index.html", form=form, lists=_own_lists_with_open_counts()
    ), status


@bp.route("/<int:list_id>")
@login_required
def show(list_id):
    todo_list = _own_list_or_404(list_id)
    return _render_list(todo_list, ItemForm(), request.args.get("show"))


@bp.route("/<int:list_id>/edit", methods=["GET", "POST"])
@login_required
def rename(list_id):
    todo_list = _own_list_or_404(list_id)
    form = ListNameForm(obj=todo_list)
    if form.validate_on_submit():
        todo_list.name = form.name.data
        db.session.commit()
        flash(f"Renamed list to “{todo_list.name}”.", "success")
        return redirect(url_for("lists.index"))

    status = 400 if request.method == "POST" else 200
    return render_template("lists/rename.html", form=form, todo_list=todo_list), status


@bp.route("/<int:list_id>/delete", methods=["GET", "POST"])
@login_required
def delete(list_id):
    # GET shows the confirmation page; only the confirmed POST deletes.
    todo_list = _own_list_or_404(list_id)
    form = ConfirmForm()
    if form.validate_on_submit():
        name = todo_list.name
        db.session.delete(todo_list)
        db.session.commit()
        flash(f"Deleted list “{name}”.", "info")
        return redirect(url_for("lists.index"))
    return render_template("lists/delete.html", form=form, todo_list=todo_list)


# --- Items -----------------------------------------------------------------


@bp.route("/<int:list_id>/items", methods=["POST"])
@login_required
def add_item(list_id):
    todo_list = _own_list_or_404(list_id)
    form = ItemForm()
    show = _current_filter(request.form.get("show"))
    if form.validate_on_submit():
        db.session.add(Item(text=form.text.data, due_date=form.due_date.data, todo_list=todo_list))
        db.session.commit()
        announce(f"Added “{form.text.data}”.")
        # A new item is open, so don't return to a view that would hide it.
        return _back_to_list(todo_list, "all" if show == "done" else show)
    # Re-show the list page with the error under the "add item" box.
    return _render_list(todo_list, form, show, status=400)


@bp.route("/<int:list_id>/items/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_item(list_id, item_id):
    item = _own_item_or_404(list_id, item_id)
    form = ItemForm(obj=item)
    if form.validate_on_submit():
        item.text = form.text.data
        item.due_date = form.due_date.data  # empty field clears the date
        db.session.commit()
        flash(f"Updated “{item.text}”.", "success")
        return _back_to_list(item.todo_list, request.args.get("show"))

    status = 400 if request.method == "POST" else 200
    return render_template(
        "lists/edit_item.html", form=form, item=item, show=_current_filter(request.args.get("show"))
    ), status


@bp.route("/<int:list_id>/items/<int:item_id>/toggle", methods=["POST"])
@login_required
def toggle_item(list_id, item_id):
    item = _own_item_or_404(list_id, item_id)
    if not ConfirmForm().validate_on_submit():
        abort(400)
    item.done = not item.done
    db.session.commit()
    announce(f"Ticked off “{item.text}”." if item.done else f"Marked “{item.text}” as not done.")
    return _back_to_list(item.todo_list, request.form.get("show"))


@bp.route("/<int:list_id>/items/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(list_id, item_id):
    item = _own_item_or_404(list_id, item_id)
    if not ConfirmForm().validate_on_submit():
        abort(400)
    todo_list, text = item.todo_list, item.text
    db.session.delete(item)
    db.session.commit()
    flash(f"Deleted “{text}”.", "info")
    return _back_to_list(todo_list, request.form.get("show"))


@bp.route("/<int:list_id>/clear-completed", methods=["GET", "POST"])
@login_required
def clear_completed(list_id):
    # GET shows the confirmation page; only the confirmed POST deletes.
    todo_list = _own_list_or_404(list_id)
    done_items = [i for i in todo_list.items if i.done]
    form = ConfirmForm()
    if form.validate_on_submit():
        for item in done_items:
            db.session.delete(item)
        db.session.commit()
        n = len(done_items)
        flash(f"Cleared {n} completed item{'s' if n != 1 else ''}.", "info")
        return _back_to_list(todo_list)
    if not done_items:
        flash("There are no completed items to clear.", "info")
        return _back_to_list(todo_list)
    return render_template(
        "lists/clear_completed.html", form=form, todo_list=todo_list, done_items=done_items
    )


def announce(message):
    """A message for screen readers only (the change itself is visible)."""
    flash(message, "sr")


# --- Reordering --------------------------------------------------------------


def _save_order(items):
    """Number items 1..n in this order, open items always before done ones."""
    ordered = [i for i in items if not i.done] + [i for i in items if i.done]
    for n, item in enumerate(ordered, 1):
        item.position = n


@bp.route("/<int:list_id>/items/<int:item_id>/move", methods=["POST"])
@login_required
def move_item(list_id, item_id):
    """Move an item one place up or down within its group (works without JS)."""
    item = _own_item_or_404(list_id, item_id)
    if not ConfirmForm().validate_on_submit():
        abort(400)
    direction = request.form.get("direction")
    if direction not in ("up", "down"):
        abort(400)
    items = list(item.todo_list.items)
    group = [i for i in items if i.done == item.done]
    k = group.index(item)
    j = k - 1 if direction == "up" else k + 1
    if 0 <= j < len(group):
        group[k], group[j] = group[j], group[k]
        others = [i for i in items if i.done != item.done]
        _save_order(group + others)
        db.session.commit()
        announce(f"Moved “{item.text}” {direction}: {j + 1} of {len(group)}.")
    else:
        announce(f"“{item.text}” is already at the {'top' if direction == 'up' else 'bottom'}.")
    # Land back on the moved item, so keyboard users can keep moving it.
    return _back_to_list(item.todo_list, request.form.get("show"), anchor=f"item-{item.id}")


@bp.route("/<int:list_id>/reorder", methods=["POST"])
@login_required
def reorder(list_id):
    """Save a drag-and-drop order: `order` is the visible items' ids, top to bottom.

    Only items in this list are accepted. With a filter on, the visible
    items take each other's places and hidden items stay where they were.
    """
    todo_list = _own_list_or_404(list_id)
    if not ConfirmForm().validate_on_submit():
        abort(400)
    try:
        ids = [int(x) for x in request.form.get("order", "").split(",") if x.strip()]
    except ValueError:
        abort(400)
    items = list(todo_list.items)
    by_id = {i.id: i for i in items}
    if not ids or len(ids) != len(set(ids)) or not set(ids) <= by_id.keys():
        abort(400)
    slots = [k for k, i in enumerate(items) if i.id in set(ids)]
    for slot, item_id in zip(slots, ids):
        items[slot] = by_id[item_id]
    _save_order(items)
    db.session.commit()
    announce("New order saved.")
    return _back_to_list(todo_list, request.form.get("show"))
