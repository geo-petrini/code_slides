"""Area pubblica: gallery dei deck pubblicati e player visitatore (M4)."""

from flask import (
    Blueprint,
    abort,
    current_app,
    render_template,
    send_from_directory,
    url_for,
)
from flask_login import current_user

from ..models import Asset, Deck, Slide, User
from ..uploads import download_headers, safe_name

play_bp = Blueprint("play", __name__)


def _can_view(deck):
    """Un deck pubblico è visibile a tutti; una bozza solo al suo autore."""
    return deck.status == "published" or (
        current_user.is_authenticated and deck.owner_id == current_user.id
    )


def _public_asset_payload(asset):
    return {
        "id": asset.id,
        "position": asset.position,
        "display": asset.display,
        "mime": asset.mime,
        "size_bytes": asset.size_bytes,
        "original_name": asset.original_name,
        "url": url_for("play.serve_public_asset", asset_id=asset.id),
    }


def _public_slides_payload(deck):
    slides = []
    for slide in deck.slides:
        slides.append(
            {
                "id": slide.id,
                "position": slide.position,
                "title": slide.title,
                "code": slide.code,
                "language": slide.language,
                "comment": slide.comment,
                "assets": [_public_asset_payload(asset) for asset in slide.assets],
            }
        )
    return slides


@play_bp.route("/")
def home():
    return render_template("play/home.html")


@play_bp.route("/play/")
def play_index():
    decks = (
        Deck.query.filter_by(status="published")
        .order_by(Deck.updated_at.desc())
        .all()
    )
    return render_template("play/gallery.html", decks=decks)


@play_bp.route("/play/<slug>")
def play_deck(slug):
    deck = Deck.query.filter_by(slug=slug).first_or_404()
    if not _can_view(deck):
        abort(404)
    return render_template(
        "play/deck.html",
        deck=deck,
        slides_payload=_public_slides_payload(deck),
    )


@play_bp.route("/u/<int:user_id>")
def public_profile(user_id):
    """Profilo pubblico: solo account attivi, senza email."""
    user = User.query.filter_by(id=user_id, active=True).first_or_404()
    decks = Deck.query.filter_by(owner_id=user.id, status="published").all()
    return render_template("play/public_profile.html", user=user, decks=decks)


@play_bp.route("/play/assets/<int:asset_id>")
def serve_public_asset(asset_id):
    """Serve un allegato se il suo deck è pubblicato o l'utente è l'autore."""
    asset = (
        Asset.query.join(Slide)
        .join(Deck)
        .filter(Asset.id == asset_id)
        .first_or_404()
    )
    if not _can_view(asset.slide.deck):
        abort(404)
    filename = safe_name(asset.path)
    if filename != asset.path:
        abort(404)
    response = send_from_directory(
        current_app.config["UPLOAD_FOLDER"], filename, mimetype=asset.mime
    )
    response.headers["Cache-Control"] = "private, no-store"
    return download_headers(asset.mime, asset.original_name, response)
