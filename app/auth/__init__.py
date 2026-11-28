"""Autenticazione degli autori."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User
from .forms import LoginForm, RegistrationForm

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _is_safe_next(url):
    """Accetta solo URL relativi: evita redirect aperti verso altri host.

    Werkzeug 3.1 non espone più url_has_allowed_host_and_scheme, quindi la
    validazione resta volutamente minima e restrittiva.
    """
    return bool(url) and url.startswith("/") and not url.startswith("//")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("studio.index"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(form.password.data):
            flash("Email o password non validi.", "error")
            return redirect(url_for("auth.login"))
        if not user.is_active:
            # Non confermiamo l'esistenza dell'account: il messaggio resta generico.
            flash("Account non disponibile o credenziali non valide.", "error")
            return redirect(url_for("auth.login"))

        login_user(user)
        next_url = request.args.get("next")
        if not _is_safe_next(next_url):
            next_url = url_for("studio.index")
        return redirect(next_url)

    return render_template("auth/login.html", form=form)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("studio.index"))

    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User(email=email, role="author")
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash("Account creato: benvenuto su Code Slides.", "success")
        return redirect(url_for("studio.index"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Hai effettuato il logout.", "info")
    return redirect(url_for("play.home"))
