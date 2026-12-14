"""Area pubblica: gallery dei deck pubblicati e player visitatore (M4)."""

from datetime import datetime, time, timedelta

from flask import (
    Blueprint,
    abort,
    current_app,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user
from sqlalchemy import and_, func, or_

from ..models import Asset, Deck, Slide, User
from ..uploads import download_headers, safe_name

play_bp = Blueprint("play", __name__)

# Nome pubblico dell'autore: display_name se valorizzato, altrimenti email.
_OWNER_LABEL = func.coalesce(func.nullif(func.trim(User.display_name), ""), User.email)

SORT_OPTIONS = (
    ("title", "Titolo"),
    ("owner", "Autore"),
    ("created_at", "Data creazione"),
    ("updated_at", "Ultimo aggiornamento"),
)
SORT_COLUMNS = {
    "title": Deck.title,
    "owner": _OWNER_LABEL,
    "created_at": Deck.created_at,
    "updated_at": Deck.updated_at,
}
DEFAULT_SORT = "updated_at"
DEFAULT_ORDER = "desc"

_SEARCH_DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y")


def _parse_search_date(text):
    """Riconosce una data nel testo cercato, per filtrare created_at."""
    for fmt in _SEARCH_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _filter_decks(query, text):
    """Cerca nel titolo, nel nome/email dell'autore o nella data di creazione."""
    like = f"%{text}%"
    filters = [
        Deck.title.ilike(like),
        User.display_name.ilike(like),
        User.email.ilike(like),
    ]
    day = _parse_search_date(text)
    if day:
        start = datetime.combine(day, time.min)
        filters.append(
            and_(Deck.created_at >= start, Deck.created_at < start + timedelta(days=1))
        )
    return query.filter(or_(*filters))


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
    query = request.args.get("q", "").strip()

    sort = request.args.get("sort", DEFAULT_SORT)
    if sort not in SORT_COLUMNS:
        sort = DEFAULT_SORT

    order = request.args.get("order", "")
    if order not in ("asc", "desc"):
        order = "asc" if sort in ("title", "owner") else DEFAULT_ORDER

    decks_query = Deck.query.join(User).filter(Deck.status == "published")
    if query:
        decks_query = _filter_decks(decks_query, query)

    column = SORT_COLUMNS[sort]
    direction = column.asc() if order == "asc" else column.desc()
    decks = decks_query.order_by(direction, Deck.id.asc()).all()

    return render_template(
        "play/gallery.html",
        decks=decks,
        q=query,
        sort=sort,
        order=order,
        sort_options=SORT_OPTIONS,
    )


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
