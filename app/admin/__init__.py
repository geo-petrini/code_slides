"""Area amministratore: gestione degli account (M10)."""

from functools import wraps

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import Deck, User
from ..uploads import cleanup_deck_files

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ROLES = ("author", "admin")


def admin_required(view):
    """Richiede login e ruolo admin; agli altri restituisce 403."""

    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def _get_user(user_id):
    return db.session.get(User, user_id) or abort(404)


def _guard_self(user, action):
    if user.id == current_user.id:
        flash(f"Non puoi {action} il tuo stesso account.", "error")
        return True
    return False


def _guard_last_admin(user, new_role=None):
    if user.role == "admin" and new_role != "admin":
        if User.query.filter_by(role="admin").count() <= 1:
            flash("Non puoi rimuovere l'ultimo admin.", "error")
            return True
    return False


@admin_bp.route("/")
@admin_required
def index():
    query = request.args.get("q", "").strip()
    users = User.query.order_by(User.id)
    if query:
        like = f"%{query}%"
        users = users.filter(or_(User.email.like(like), User.display_name.like(like)))
    users = users.all()
    counts = {user.id: Deck.query.filter_by(owner_id=user.id).count() for user in users}
    return render_template("admin/users.html", users=users, counts=counts, q=query)


@admin_bp.route("/users/<int:user_id>/suspend", methods=["POST"])
@admin_required
def suspend(user_id):
    user = _get_user(user_id)
    if _guard_self(user, "sospendere") or _guard_last_admin(user):
        return redirect(url_for("admin.index"))
    user.active = False
    db.session.commit()
    flash(f"Account {user.email} sospeso.", "info")
    return redirect(url_for("admin.index"))


@admin_bp.route("/users/<int:user_id>/activate", methods=["POST"])
@admin_required
def activate(user_id):
    user = _get_user(user_id)
    user.active = True
    db.session.commit()
    flash(f"Account {user.email} riattivato.", "info")
    return redirect(url_for("admin.index"))


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@admin_required
def change_role(user_id):
    user = _get_user(user_id)
    role = request.form.get("role", "")
    if role not in ROLES:
        abort(400)
    if role == user.role:
        return redirect(url_for("admin.index"))
    if _guard_self(user, "cambiare il ruolo di") or _guard_last_admin(user, role):
        return redirect(url_for("admin.index"))
    user.role = role
    db.session.commit()
    flash(f"Ruolo di {user.email} aggiornato.", "info")
    return redirect(url_for("admin.index"))


@admin_bp.route("/users/<int:user_id>/delete", methods=["GET", "POST"])
@admin_required
def delete_user(user_id):
    user = _get_user(user_id)
    if _guard_self(user, "eliminare") or _guard_last_admin(user):
        return redirect(url_for("admin.index"))

    if request.method == "GET":
        deck_count = Deck.query.filter_by(owner_id=user.id).count()
        return render_template(
            "admin/confirm_delete.html", user=user, deck_count=deck_count
        )

    # I deck e i loro file vengono rimossi insieme all'account. Chi vuole
    # conservarli deve esportarli prima: la riassegnazione è una richiesta
    # futura, documentata in _docs/REQUISITI.md.
    for deck in user.decks:
        cleanup_deck_files(deck)
    db.session.delete(user)
    db.session.commit()
    flash(f"Account {user.email} eliminato.", "info")
    return redirect(url_for("admin.index"))
