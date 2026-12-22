from flask import Blueprint, render_template
from flask_login import login_required

bp = Blueprint("lists", __name__, url_prefix="/lists")


@bp.route("/")
@login_required
def index():
    # Placeholder until the to-do list feature lands.
    return render_template("lists/index.html")
