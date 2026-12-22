from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from sqlalchemy import func

from . import db
from .forms import ConfirmForm, ItemForm, ListNameForm
from .models import Item, TodoList

bp = Blueprint("lists", __name__, url_prefix="/lists")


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


def _own_lists_with_open_counts():
    """The user's lists with their open-item counts, in a single query."""
    open_count = (
        db.select(func.count(Item.id))
        .where(Item.list_id == TodoList.id, Item.done.is_(False))
        .correlate(TodoList)
        .scalar_subquery()
    )
    return db.session.execute(
        db.select(TodoList, open_count.label("open_count"))
        .filter_by(user_id=current_user.id)
        .order_by(TodoList.created_at, TodoList.id)
    ).all()


def _back_to_list(todo_list):
    return redirect(url_for("lists.show", list_id=todo_list.id))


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
    return render_template(
        "lists/show.html", todo_list=todo_list, form=ItemForm()
    )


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
    if form.validate_on_submit():
        db.session.add(Item(text=form.text.data, todo_list=todo_list))
        db.session.commit()
        return _back_to_list(todo_list)
    # Re-show the list page with the error under the "add item" box.
    return render_template(
        "lists/show.html", todo_list=todo_list, form=form
    ), 400


@bp.route("/<int:list_id>/items/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_item(list_id, item_id):
    item = _own_item_or_404(list_id, item_id)
    form = ItemForm(obj=item)
    if form.validate_on_submit():
        item.text = form.text.data
        db.session.commit()
        flash("Item updated.", "success")
        return _back_to_list(item.todo_list)

    status = 400 if request.method == "POST" else 200
    return render_template("lists/edit_item.html", form=form, item=item), status


@bp.route("/<int:list_id>/items/<int:item_id>/toggle", methods=["POST"])
@login_required
def toggle_item(list_id, item_id):
    item = _own_item_or_404(list_id, item_id)
    if not ConfirmForm().validate_on_submit():
        abort(400)
    item.done = not item.done
    db.session.commit()
    return _back_to_list(item.todo_list)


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
    return _back_to_list(todo_list)
