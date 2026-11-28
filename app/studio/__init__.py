"""Area autore: deck e slide di proprietà dell'utente autenticato.

Il CRUD, l'editor a tre zone, l'autosave, il riordino e la duplica slide
sono implementati qui in M2. Ogni risorsa è protetta dal controllo di
ownership: un deck o una slide altrui restituisce sempre 404.
"""

import re
import unicodedata

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from ..deck_format import EXPORT_SUFFIX, FormatError, export_zip
from ..extensions import db
from ..models import Asset, Deck, Slide
from ..uploads import (
    cleanup_deck_files,
    cleanup_slide_files,
    copy_file,
    download_headers,
    remove_file,
    safe_name,
    save_upload,
)

studio_bp = Blueprint("studio", __name__, url_prefix="/studio")

_LANGUAGE_RE = re.compile(r"^[A-Za-z0-9_+.#-]{1,64}$")
_JSON_FIELDS = ("title", "code", "language", "comment")
_MAX_CODE_CHARS = 200_000
THEMES = ("github-dark", "github-light")
DECK_STATUSES = ("draft", "published")


def get_owned_deck(deck_id):
    """Restituisce il deck solo se appartiene all'autore corrente, altrimenti 404."""
    if not current_user.is_authenticated:
        abort(404)
    deck = Deck.query.filter_by(id=deck_id, owner_id=current_user.id).first()
    if deck is None:
        abort(404)
    return deck


def get_owned_slide(slide_id):
    """Restituisce la slide solo se il suo deck appartiene all'autore corrente."""
    if not current_user.is_authenticated:
        abort(404)
    slide = (
        Slide.query.join(Deck)
        .filter(Slide.id == slide_id, Deck.owner_id == current_user.id)
        .first()
    )
    if slide is None:
        abort(404)
    return slide


def _json_body():
    """Corpo JSON di una richiesta PATCH; {} se vuoto, 400 se non è un oggetto."""
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        abort(400)
    return data


def _bad_request(message):
    if (
        request.path.startswith("/studio/api/")
        or "/assets" in request.path
        or request.is_json
    ):
        return jsonify(ok=False, error=message), 400
    flash(message, "error")
    return redirect(request.referrer or url_for("studio.index"))


def _slugify(value):
    """Slug ASCII semplice: Werkzeug 3 non espone più slugify."""
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    return slug or "deck"


def _unique_slug(title):
    base = _slugify(title)[:200] or "deck"
    candidate = base
    counter = 2
    while Deck.query.filter_by(slug=candidate).first() is not None:
        suffix = f"-{counter}"
        candidate = f"{base[: 255 - len(suffix)]}{suffix}"
        counter += 1
    return candidate


def _clean_text(value, field):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} deve essere una stringa")
    value = value.strip() if field in ("title", "language", "theme") else value
    if field == "title" and len(value) > 255:
        raise ValueError("Il titolo è troppo lungo")
    if field == "language":
        if not value or not _LANGUAGE_RE.fullmatch(value):
            raise ValueError("Linguaggio non valido")
    if field == "code" and len(value) > _MAX_CODE_CHARS:
        raise ValueError("Il codice è troppo lungo")
    return value


def _apply_slide_fields(slide, data):
    """Applica i campi ammessi a una slide; solleva ValueError se non validi."""
    updates = {key: _clean_text(data[key], key) for key in _JSON_FIELDS if key in data}
    for key, value in updates.items():
        setattr(slide, key, value)
    return updates


def _asset_payload(asset):
    return {
        "id": asset.id,
        "position": asset.position,
        "display": asset.display,
        "mime": asset.mime,
        "size_bytes": asset.size_bytes,
        "original_name": asset.original_name,
        "url": url_for("studio.serve_asset", asset_id=asset.id),
    }


def _slide_payload(slide):
    return {
        "id": slide.id,
        "position": slide.position,
        "title": slide.title,
        "code": slide.code,
        "language": slide.language,
        "comment": slide.comment,
        "assets": [_asset_payload(asset) for asset in slide.assets],
    }


def _slides_payload(deck):
    return {"slides": [_slide_payload(slide) for slide in deck.slides]}


@studio_bp.route("/")
@login_required
def index():
    decks = (
        Deck.query.filter_by(owner_id=current_user.id)
        .order_by(Deck.updated_at.desc())
        .all()
    )
    return render_template("studio/index.html", decks=decks)


@studio_bp.route("/decks", methods=["POST"])
@login_required
def create_deck():
    title = request.form.get("title", "").strip()
    if not title or len(title) > 255:
        return _bad_request("Inserisci un titolo per il deck.")
    deck = Deck(
        owner_id=current_user.id,
        title=title,
        description=request.form.get("description", "").strip(),
        slug=_unique_slug(title),
    )
    db.session.add(deck)
    db.session.commit()
    flash("Deck creato.", "info")
    return redirect(url_for("studio.deck_detail", deck_id=deck.id))


@studio_bp.route("/decks/<int:deck_id>")
@login_required
def deck_detail(deck_id):
    deck = get_owned_deck(deck_id)
    return render_template(
        "studio/deck.html",
        deck=deck,
        slides_payload=_slides_payload(deck)["slides"],
        max_assets=current_app.config["MAX_ATTACHMENTS_PER_SLIDE"],
    )


@studio_bp.route("/decks/<int:deck_id>/export")
@login_required
def export_deck(deck_id):
    """Scarica il deck come archivio ZIP versionato (solo per il proprietario)."""
    deck = get_owned_deck(deck_id)
    try:
        data = export_zip(deck)
    except FormatError as error:
        return _bad_request(str(error))
    name = secure_filename(deck.title) or "deck"
    response = make_response(data)
    response.headers["Content-Type"] = "application/zip"
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{name}{EXPORT_SUFFIX}"'
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@studio_bp.route("/decks/<int:deck_id>", methods=["PATCH"])
@login_required
def update_deck(deck_id):
    deck = get_owned_deck(deck_id)
    data = _json_body()
    try:
        if "title" in data:
            title = _clean_text(data["title"], "title")
            if not title:
                raise ValueError("Il titolo non può essere vuoto")
            deck.title = title
        if "description" in data:
            deck.description = _clean_text(data["description"], "description")
        if "theme" in data:
            theme = _clean_text(data["theme"], "theme")
            if theme not in THEMES:
                raise ValueError("Tema non valido")
            deck.theme = theme
    except ValueError as exc:
        return _bad_request(str(exc))
    db.session.commit()
    # Lo slug è immutabile: i link pubblici non devono cambiare.
    return jsonify(
        ok=True, id=deck.id, title=deck.title, slug=deck.slug, theme=deck.theme
    )


@studio_bp.route("/decks/<int:deck_id>/status", methods=["POST"])
@login_required
def set_deck_status(deck_id):
    """Pubblica o ritira un deck; lo slug resta immutabile."""
    deck = get_owned_deck(deck_id)
    status = request.form.get("status", "")
    if status not in DECK_STATUSES:
        return _bad_request("Stato del deck non valido.")
    deck.status = status
    db.session.commit()
    flash(
        "Deck pubblicato." if status == "published" else "Deck tornato in bozza.",
        "info",
    )
    return redirect(request.referrer or url_for("studio.index"))


@studio_bp.route("/decks/<int:deck_id>/delete", methods=["POST"])
@login_required
def delete_deck(deck_id):
    deck = get_owned_deck(deck_id)
    cleanup_deck_files(deck)
    db.session.delete(deck)
    db.session.commit()
    flash("Deck eliminato.", "info")
    return redirect(url_for("studio.index"))


@studio_bp.route("/decks/<int:deck_id>/slides")
@login_required
def list_slides(deck_id):
    deck = get_owned_deck(deck_id)
    return jsonify(_slides_payload(deck))


@studio_bp.route("/assets/<int:asset_id>")
@login_required
def serve_asset(asset_id):
    """Serve un allegato solo all'autore proprietario della slide."""
    asset = (
        Asset.query.join(Slide)
        .join(Deck)
        .filter(Asset.id == asset_id, Deck.owner_id == current_user.id)
        .first_or_404()
    )
    filename = safe_name(asset.path)
    if filename != asset.path:
        abort(404)
    response = send_from_directory(
        current_app.config["UPLOAD_FOLDER"], filename, mimetype=asset.mime
    )
    response.headers["Cache-Control"] = "private, no-store"
    return download_headers(asset.mime, asset.original_name, response)


@studio_bp.route("/slides/<int:slide_id>/assets", methods=["POST"])
@login_required
def upload_asset(slide_id):
    """Aggiunge un allegato, rispettando il limite configurato per la slide."""
    slide = get_owned_slide(slide_id)
    maximum = current_app.config["MAX_ATTACHMENTS_PER_SLIDE"]
    if len(slide.assets) >= maximum:
        return _bad_request(f"Massimo {maximum} allegati per slide.")
    try:
        metadata = save_upload(request.files.get("file"))
    except ValueError as exc:
        return _bad_request(str(exc))

    position = max((asset.position for asset in slide.assets), default=0) + 1
    asset = Asset(slide_id=slide.id, position=position, **metadata)
    db.session.add(asset)
    db.session.commit()
    return jsonify(ok=True, asset=_asset_payload(asset), **_slides_payload(slide.deck)), 201


@studio_bp.route("/slides/<int:slide_id>/assets/<int:asset_id>", methods=["DELETE"])
@login_required
def delete_asset(slide_id, asset_id):
    """Rimuove un allegato, compatta le posizioni e cancella il file su disco."""
    slide = get_owned_slide(slide_id)
    asset = Asset.query.filter_by(slide_id=slide.id, id=asset_id).first_or_404()
    remove_file(asset.path)
    db.session.delete(asset)
    db.session.flush()
    remaining = Asset.query.filter_by(slide_id=slide.id).order_by(Asset.position).all()
    for position, item in enumerate(remaining, start=1):
        item.position = position
    db.session.commit()
    return jsonify(ok=True, **_slides_payload(slide.deck))


@studio_bp.route("/slides/<int:slide_id>/assets/reorder", methods=["PATCH"])
@login_required
def reorder_assets(slide_id):
    """Riordina gli allegati con lo stesso schema delle slide."""
    slide = get_owned_slide(slide_id)
    ids = _json_body().get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return _bad_request("Elenco allegati non valido.")
    current_ids = {asset.id for asset in slide.assets}
    if len(ids) != len(current_ids) or set(ids) != current_ids:
        return _bad_request("L'ordine deve includere tutti gli allegati della slide.")
    by_id = {asset.id: asset for asset in slide.assets}
    for position, asset_id in enumerate(ids, start=1):
        by_id[asset_id].position = position
    db.session.commit()
    return jsonify(ok=True, **_slides_payload(slide.deck))


@studio_bp.route("/decks/<int:deck_id>/slides", methods=["POST"])
@login_required
def create_slide(deck_id):
    deck = get_owned_deck(deck_id)
    position = max((slide.position for slide in deck.slides), default=0) + 1
    slide = Slide(deck_id=deck.id, position=position)
    if "language" in _json_body():
        try:
            slide.language = _clean_text(request.get_json()["language"], "language")
        except ValueError as exc:
            return _bad_request(str(exc))
    db.session.add(slide)
    db.session.commit()
    return jsonify(ok=True, **_slide_payload(slide)), 201


@studio_bp.route("/decks/<int:deck_id>/slides/reorder", methods=["PATCH"])
@login_required
def reorder_slides(deck_id):
    deck = get_owned_deck(deck_id)
    data = _json_body()
    ids = data.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return _bad_request("Elenco slide non valido.")
    current_ids = {slide.id for slide in deck.slides}
    if len(ids) != len(current_ids) or set(ids) != current_ids:
        return _bad_request("L'ordine deve includere tutte le slide del deck.")
    by_id = {slide.id: slide for slide in deck.slides}
    for position, slide_id in enumerate(ids, start=1):
        by_id[slide_id].position = position
    db.session.commit()
    return jsonify(ok=True, **_slides_payload(deck))


@studio_bp.route("/slides/<int:slide_id>", methods=["PATCH"])
@login_required
def update_slide(slide_id):
    slide = get_owned_slide(slide_id)
    try:
        updates = _apply_slide_fields(slide, _json_body())
    except ValueError as exc:
        return _bad_request(str(exc))
    if not updates:
        return jsonify(ok=True, **_slide_payload(slide))
    db.session.commit()
    return jsonify(ok=True, **_slide_payload(slide))


@studio_bp.route("/slides/<int:slide_id>/duplicate", methods=["POST"])
@login_required
def duplicate_slide(slide_id):
    original = get_owned_slide(slide_id)
    deck = original.deck
    Slide.query.filter(
        Slide.deck_id == deck.id, Slide.position > original.position
    ).update(
        {Slide.position: Slide.position + 1}, synchronize_session=False
    )
    copy = Slide(
        deck_id=deck.id,
        position=original.position + 1,
        title=original.title,
        code=original.code,
        language=original.language,
        comment=original.comment,
    )
    db.session.add(copy)
    db.session.flush()
    for source in original.assets:
        db.session.add(
            Asset(
                slide_id=copy.id,
                position=source.position,
                path=copy_file(source.path),
                mime=source.mime,
                size_bytes=source.size_bytes,
                original_name=source.original_name,
            )
        )
    db.session.commit()
    return jsonify(ok=True, new_id=copy.id, **_slides_payload(deck)), 201


@studio_bp.route("/slides/<int:slide_id>/delete", methods=["POST"])
@login_required
def delete_slide(slide_id):
    slide = get_owned_slide(slide_id)
    deck = slide.deck
    cleanup_slide_files(slide)
    db.session.delete(slide)
    db.session.flush()
    for position, remaining in enumerate(
        sorted(deck.slides, key=lambda item: item.position), start=1
    ):
        remaining.position = position
    db.session.commit()
    return jsonify(ok=True, **_slides_payload(deck))
