"""Area autore: solo i deck di proprietà dell'utente autenticato.

Il CRUD completo e l'editor arrivano in M2; qui c'è il controllo di
ownership e una vista di sola lettura che lo rende verificabile.
"""

from flask import Blueprint, abort, render_template
from flask_login import current_user, login_required

from ..models import Deck

studio_bp = Blueprint("studio", __name__, url_prefix="/studio")


def get_owned_deck(deck_id):
    """Restituisce il deck solo se appartiene all'autore corrente, altrimenti 404."""
    if not current_user.is_authenticated:
        abort(404)
    deck = Deck.query.filter_by(id=deck_id, owner_id=current_user.id).first()
    if deck is None:
        abort(404)
    return deck


@studio_bp.route("/")
@login_required
def index():
    decks = (
        Deck.query.filter_by(owner_id=current_user.id)
        .order_by(Deck.updated_at.desc())
        .all()
    )
    return render_template("studio/index.html", decks=decks)


@studio_bp.route("/decks/<int:deck_id>")
@login_required
def deck_detail(deck_id):
    deck = get_owned_deck(deck_id)
    return render_template("studio/deck.html", deck=deck)
