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


def _back_to_list(todo_list, show=None):
    show = _current_filter(show)
    if show == "all":
        return redirect(url_for("lists.show", list_id=todo_list.id))
    return redirect(url_for("lists.show", list_id=todo_list.id, show=show))


def _render_list(todo_list, form, show="all", status=200):
    show = _current_filter(show)
    if show == "open":
        visible = [i for i in todo_list.items if not i.done]
    elif show == "done":
        visible = [i for i in todo_list.items if i.done]
    else:
        visible = list(todo_list.items)
    return render_template(
        "lists/show.html", todo_list=todo_list, form=form, show=show, visible=visible,
        today=today(),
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
        flash("Item updated.", "success")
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
    return _back_to_list(item.todo_list, request.form.get("show"))


@bp.route("/<int:list_id>/items/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(list_id, item_id):
    item = _own_item_or_404(list_id, item_id)
    if not ConfirmForm().validate_on_submit():
        abort(400)
    todo_list = item.todo_list
    db.session.delete(item)
    db.session.commit()
    flash("Item deleted.", "info")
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
