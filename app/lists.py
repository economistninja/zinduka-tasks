from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from . import db
from .forms import ConfirmForm, ListNameForm
from .models import TodoList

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


def _own_lists():
    return db.session.scalars(
        db.select(TodoList)
        .filter_by(user_id=current_user.id)
        .order_by(TodoList.created_at, TodoList.id)
    ).all()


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
    return render_template("lists/index.html", form=form, lists=_own_lists()), status


@bp.route("/<int:list_id>")
@login_required
def show(list_id):
    return render_template("lists/show.html", todo_list=_own_list_or_404(list_id))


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
