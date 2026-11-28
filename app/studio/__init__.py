"""Area autore: deck e slide di proprietà dell'utente autenticato.

Il CRUD, l'editor a tre zone, l'autosave, il riordino e la duplica slide
sono implementati qui in M2. Ogni risorsa è protetta dal controllo di
ownership: un deck o una slide altrui restituisce sempre 404.
"""

import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path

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
    session,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from ..deck_format import (
    DECK_THEMES as THEMES,
    LANGUAGE_RE as _LANGUAGE_RE,
    MAX_CODE_CHARS as _MAX_CODE_CHARS,
    EXPORT_SUFFIX,
    FormatError,
    clean_text as _clean_text,
    export_zip,
    import_deck_files,
    read_archive,
    unique_slug as _unique_slug,
    validate_manifest as _validate_manifest,
)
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
    upload_dir,
)
from .forms import ProfileForm

studio_bp = Blueprint("studio", __name__, url_prefix="/studio")

_JSON_FIELDS = ("title", "code", "language", "comment")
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


@studio_bp.route("/profile")
@login_required
def profile():
    form = ProfileForm(obj=current_user)
    published = Deck.query.filter_by(
        owner_id=current_user.id, status="published"
    ).count()
    return render_template(
        "studio/profile.html", user=current_user, form=form, published=published
    )


@studio_bp.route("/profile/edit", methods=["POST"])
@login_required
def edit_profile():
    form = ProfileForm()
    if not form.validate_on_submit():
        flash("Controlla i campi del profilo.", "error")
        return redirect(url_for("studio.profile"))
    current_user.display_name = form.display_name.data.strip()
    current_user.bio = form.bio.data.strip()
    db.session.commit()
    flash("Profilo aggiornato.", "success")
    return redirect(url_for("studio.profile"))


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


def _import_summary(manifest):
    """Riepilogo sicuro da mostrare nella pagina di anteprima."""
    return {
        "title": manifest["deck"]["title"],
        "description": manifest["deck"]["description"],
        "theme": manifest["deck"]["theme"],
        "slides": [
            {
                "position": slide["position"],
                "title": slide["title"],
                "language": slide["language"],
                "assets": [asset["original_name"] for asset in slide["assets"]],
            }
            for slide in manifest["slides"]
        ],
    }


def _read_import_file():
    """Legge il file caricato, verificando estensione e dimensione."""
    storage = request.files.get("archive")
    if storage is None or not storage.filename:
        raise FormatError("Seleziona un archivio .codeslides.zip.")
    name = Path(storage.filename.replace("\\", "/")).name
    if not name.lower().endswith(EXPORT_SUFFIX):
        raise FormatError("Il file deve avere l'estensione .codeslides.zip.")
    storage.stream.seek(0, 2)
    size = storage.stream.tell()
    storage.stream.seek(0)
    if size > current_app.config["MAX_IMPORT_BYTES"]:
        raise FormatError("L'archivio supera la dimensione massima consentita.")
    return storage.read()


def _staging_root():
    """Cartella temporanea fuori dal percorso pubblico degli allegati."""
    return upload_dir() / ".import-staging"


def _discard_staged():
    session.pop("import_owner", None)
    token = session.pop("import_token", None)
    if isinstance(token, str) and re.fullmatch(r"[0-9a-f]{32}", token):
        shutil.rmtree(_staging_root() / token, ignore_errors=True)


def _stage_import(manifest, files):
    _discard_staged()
    token = uuid.uuid4().hex
    folder = _staging_root() / token
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    for path, content in files.items():
        (folder / Path(path).name).write_bytes(content)
    session["import_token"] = token
    session["import_owner"] = current_user.id


def _load_staged():
    """Rilegge e riverifica l'anteprima salvata sul server."""
    token = session.get("import_token")
    if session.get("import_owner") != current_user.id:
        return None, None
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
        return None, None
    folder = _staging_root() / token
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        _validate_manifest(manifest)
        expected = {
            asset["path"]: asset
            for slide in manifest["slides"]
            for asset in slide["assets"]
        }
        files = {}
        for path, asset in expected.items():
            content = (folder / Path(path).name).read_bytes()
            if len(content) != asset["size_bytes"]:
                return None, None
            if hashlib.sha256(content).hexdigest() != asset["sha256"].lower():
                return None, None
            files[path] = content
    except (OSError, ValueError, KeyError):
        return None, None
    return manifest, files


@studio_bp.route("/import", methods=["GET", "POST"])
@login_required
def import_deck():
    """Validazione e anteprima dell'archivio, poi creazione del nuovo deck."""
    if request.method == "GET":
        _discard_staged()
        return render_template("studio/import.html", summary=None, error=None)

    if request.form.get("confirm") == "1":
        manifest, files = _load_staged()
        if manifest is None:
            _discard_staged()
            return render_template(
                "studio/import.html", summary=None,
                error="Anteprima scaduta: ricarica il file e riprova.",
            ), 400
    else:
        try:
            manifest, files = read_archive(_read_import_file())
        except FormatError as error:
            _discard_staged()
            return render_template(
                "studio/import.html", summary=None, error=str(error)
            ), 400
        _stage_import(manifest, files)

    summary = _import_summary(manifest)
    if request.form.get("confirm") != "1":
        return render_template("studio/import.html", summary=summary, error=None)

    try:
        deck = import_deck_files(manifest, files, current_user.id)
    except FormatError as error:
        _discard_staged()
        return render_template("studio/import.html", summary=None, error=str(error)), 400
    _discard_staged()
    flash("Deck importato come bozza.", "success")
    return redirect(url_for("studio.deck_detail", deck_id=deck.id))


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
