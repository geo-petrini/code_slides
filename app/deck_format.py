"""Formato di scambio dei deck (M8): manifest versionato e ZIP con allegati.

Il manifest non contiene slug, owner, ID del database né timestamp del DB:
sono dati locali all'installazione e non devono comparire nel file esportato.
L'unica data presente è ``exported_at``, cioè quando è stato creato l'archivio.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from .uploads import upload_dir

FORMAT_NAME = "code-slides"
SCHEMA_VERSION = 1
GENERATOR = "code-slides"
ASSETS_PREFIX = "assets/"
MANIFEST_NAME = "manifest.json"
EXPORT_SUFFIX = ".codeslides.zip"
DECK_STATUSES = ("draft", "published")
DECK_THEMES = ("github-dark", "github-light")
MAX_CODE_CHARS = 200_000
LANGUAGE_RE = re.compile(r"^[A-Za-z0-9_+.#-]{1,64}$")


class FormatError(ValueError):
    """Manifest incomprensibile, incompleto o non supportato."""


def _alembic_script():
    ini = Path(__file__).resolve().parent.parent / "migrations" / "alembic.ini"
    config = Config(str(ini))
    config.set_main_option("script_location", str(ini.parent))
    return ScriptDirectory.from_config(config)


def current_db_revision():
    """Restituisce la revisione head delle migrazioni, cioè lo schema usato."""
    try:
        return _alembic_script().get_current_head() or "unknown"
    except Exception:  # installazione senza file di migrazione
        return "unknown"


def known_db_revisions():
    """Tutte le revisioni Alembic note: serve a rifiutare revisioni inventate."""
    try:
        return {rev.revision for rev in _alembic_script().walk_revisions()}
    except Exception:
        return {"unknown"}


def clean_text(value, field):
    """Normalizza un campo di testo con le stesse regole del CRUD."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise FormatError(f"{field} deve essere una stringa")
    value = value.strip() if field in ("title", "language", "theme") else value
    if field == "title" and len(value) > 255:
        raise FormatError("Il titolo è troppo lungo")
    if field == "language" and (not value or not LANGUAGE_RE.fullmatch(value)):
        raise FormatError("Linguaggio non valido")
    if field == "code" and len(value) > MAX_CODE_CHARS:
        raise FormatError("Il codice è troppo lungo")
    return value


def slugify(value):
    """Slug ASCII semplice: Werkzeug 3 non espone più slugify."""
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-") or "deck"


def unique_slug(title):
    """Slug non usato; import e creazione locale usano la stessa regola."""
    from .models import Deck

    base = slugify(title)[:200] or "deck"
    candidate = base
    counter = 2
    while Deck.query.filter_by(slug=candidate).first() is not None:
        suffix = f"-{counter}"
        candidate = f"{base[: 255 - len(suffix)]}{suffix}"
        counter += 1
    return candidate


def _string(obj, key, label, allow_empty=True):
    value = obj.get(key)
    if not isinstance(value, str) or (not allow_empty and not value):
        suffix = "" if allow_empty else " non vuota"
        raise FormatError(f"{label}: {key} deve essere una stringa{suffix}.")
    return value


def _integer(obj, key, label, minimum=0):
    value = obj.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise FormatError(f"{label}: {key} deve essere un intero >= {minimum}.")
    return value


def _validate_asset_path(path):
    """I file devono stare direttamente sotto ``assets/``: niente traversal."""
    name = path[len(ASSETS_PREFIX):]
    if (
        "\\" in path
        or path.startswith("/")
        or not path.startswith(ASSETS_PREFIX)
        or not name
        or ".." in Path(path).parts
        or Path(path).name != name
    ):
        raise FormatError(f"Percorso allegato non valido: {path!r}.")


def build_manifest(deck, exported_at=None):
    """Costruisce il manifest di un deck, leggendo i file per gli hash."""
    if exported_at is None:
        exported_at = (
            datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        )

    slides = []
    ref_counter = 0
    for slide in deck.slides:
        assets = []
        for asset in slide.assets:
            source = upload_dir() / Path(asset.path).name
            try:
                data = source.read_bytes()
            except OSError as error:
                raise FormatError(
                    f"Allegato mancante per '{asset.original_name}': {error}"
                ) from error
            ref_counter += 1
            assets.append(
                {
                    "ref": f"a{ref_counter}",
                    "path": f"{ASSETS_PREFIX}{asset.path}",
                    "original_name": asset.original_name,
                    "mime": asset.mime,
                    "size_bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )
        slides.append(
            {
                "position": slide.position,
                "title": slide.title,
                "code": slide.code,
                "language": slide.language,
                "comment": slide.comment,
                "assets": assets,
            }
        )

    return {
        "format": FORMAT_NAME,
        "schema_version": SCHEMA_VERSION,
        "db_revision": current_db_revision(),
        "exported_at": exported_at,
        "generator": GENERATOR,
        "deck": {
            "title": deck.title,
            "description": deck.description,
            "theme": deck.theme,
            "status": deck.status,
        },
        "slides": slides,
    }


def read_archive(data, max_bytes=None):
    """Legge uno ZIP di import, validando manifest, percorsi e checksum.

    Restituisce ``(manifest, files)`` dove ``files`` mappa il percorso sotto
    ``assets/`` ai byte del file. Non scrive nulla sul disco dell'app.
    """
    if max_bytes is None:
        from flask import current_app

        max_bytes = current_app.config.get("MAX_IMPORT_BYTES", 100 * 1024 * 1024)
    if len(data) > max_bytes:
        raise FormatError("L'archivio supera la dimensione massima consentita.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError) as error:
        raise FormatError("Il file non è uno ZIP valido.") from error

    with archive:
        infos = archive.infolist()
        total = sum(info.file_size for info in infos)
        if total > max_bytes or len(infos) > 1000:
            raise FormatError("L'archivio decompresso è troppo grande.")
        if any(info.is_dir() for info in infos):
            raise FormatError("L'archivio contiene cartelle non attese.")
        names = [info.filename for info in infos]
        if names.count(MANIFEST_NAME) != 1:
            raise FormatError("L'archivio deve contenere un solo manifest.json.")
        for info in infos:
            if info.filename != MANIFEST_NAME:
                _validate_asset_path(info.filename)
        try:
            manifest = json.loads(archive.read(MANIFEST_NAME))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise FormatError("manifest.json non è JSON valido.") from error
        validate_manifest(manifest)

        expected = {}
        for slide in manifest["slides"]:
            for asset in slide["assets"]:
                expected[asset["path"]] = asset
        if set(names) - {MANIFEST_NAME} != set(expected):
            raise FormatError("L'archivio contiene allegati mancanti o in eccesso.")
        files = {}
        for path, asset in expected.items():
            try:
                content = archive.read(path)
            except (RuntimeError, OSError, zipfile.BadZipFile) as error:
                raise FormatError(
                    f"Impossibile leggere l'allegato {asset['ref']!r}."
                ) from error
            if len(content) != asset["size_bytes"]:
                raise FormatError(f"Dimensione errata per l'allegato {asset['ref']!r}.")
            if hashlib.sha256(content).hexdigest() != asset["sha256"].lower():
                raise FormatError(f"Checksum errato per l'allegato {asset['ref']!r}.")
            from .uploads import validate_asset_bytes

            try:
                validate_asset_bytes(asset["original_name"], asset["mime"], content)
            except ValueError as error:
                raise FormatError(
                    f"Allegato {asset['ref']!r} non valido: {error}"
                ) from error
            files[path] = content
        return manifest, files


def import_deck_files(manifest, files, owner_id):
    """Crea un deck in transazione dai dati già validati di ``read_archive``."""
    from flask import current_app

    from .extensions import db
    from .models import Asset, Deck, Slide

    max_assets = current_app.config["MAX_ATTACHMENTS_PER_SLIDE"]
    for slide in manifest["slides"]:
        if len(slide["assets"]) > max_assets:
            raise FormatError("Troppi allegati in una slide.")

    destination = upload_dir()
    destination.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        deck = Deck(
            owner_id=owner_id,
            title=manifest["deck"]["title"],
            description=manifest["deck"]["description"],
            slug=unique_slug(manifest["deck"]["title"]),
            theme=manifest["deck"]["theme"],
            status="draft",
        )
        db.session.add(deck)
        db.session.flush()
        for data_slide in sorted(manifest["slides"], key=lambda item: item["position"]):
            slide = Slide(
                deck_id=deck.id,
                position=data_slide["position"],
                title=data_slide["title"],
                code=data_slide["code"],
                language=data_slide["language"],
                comment=data_slide["comment"],
            )
            db.session.add(slide)
            db.session.flush()
            for data_asset in data_slide["assets"]:
                name = f"{uuid.uuid4().hex}{Path(data_asset['original_name']).suffix.lower()}"
                target = destination / name
                content = files[data_asset["path"]]
                target.write_bytes(content)
                written.append(target)
                db.session.add(
                    Asset(
                        slide_id=slide.id,
                        position=data_asset["position"],
                        path=name,
                        mime=data_asset["mime"],
                        size_bytes=len(content),
                        original_name=data_asset["original_name"],
                    )
                )
        db.session.commit()
    except Exception:
        db.session.rollback()
        for target in written:
            target.unlink(missing_ok=True)
        raise
    return deck


def export_zip(deck):
    """Restituisce i byte dello ZIP ``.codeslides.zip`` del deck."""
    manifest = build_manifest(deck)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2)
        )
        for slide in deck.slides:
            for asset in slide.assets:
                source = upload_dir() / Path(asset.path).name
                try:
                    archive.write(source, f"{ASSETS_PREFIX}{asset.path}")
                except OSError as error:
                    raise FormatError(
                        f"Impossibile esportare '{asset.original_name}': {error}"
                    ) from error
    return buffer.getvalue()


def validate_manifest(manifest):
    """Verifica struttura e versioni; solleva ``FormatError`` con motivo chiaro."""
    if not isinstance(manifest, dict):
        raise FormatError("Il manifest deve essere un oggetto JSON.")

    found_format = manifest.get("format")
    if found_format != FORMAT_NAME:
        raise FormatError(
            f"Formato sconosciuto: {found_format!r}; atteso {FORMAT_NAME!r}."
        )
    version = manifest.get("schema_version")
    if isinstance(version, bool) or version != SCHEMA_VERSION:
        raise FormatError(
            f"Versione del manifest non supportata: {version!r}; attesa {SCHEMA_VERSION}."
        )
    for key in ("db_revision", "exported_at", "generator"):
        _string(manifest, key, "manifest", allow_empty=False)

    deck = manifest.get("deck")
    if not isinstance(deck, dict):
        raise FormatError("Il manifest non contiene i metadati del deck.")
    for key in ("title", "description", "theme"):
        _string(deck, key, "deck")
    status = _string(deck, "status", "deck", allow_empty=False)
    if status not in DECK_STATUSES:
        raise FormatError(f"Stato del deck non valido: {status!r}.")
    theme = clean_text(deck["theme"], "theme")
    if theme not in DECK_THEMES:
        raise FormatError(f"Tema del deck non supportato: {theme!r}.")
    clean_text(deck["title"], "title")
    for key in ("description",):
        clean_text(deck[key], key)

    revision = manifest["db_revision"]
    if revision != "unknown" and revision not in known_db_revisions():
        raise FormatError(f"Revisione del database sconosciuta: {revision!r}.")

    slides = manifest.get("slides")
    if not isinstance(slides, list):
        raise FormatError("Il manifest deve contenere una lista di slides.")
    positions = []
    refs = set()
    asset_paths = set()
    for index, slide in enumerate(slides, start=1):
        label = f"slide {index}"
        if not isinstance(slide, dict):
            raise FormatError(f"{label}: deve essere un oggetto.")
        positions.append(_integer(slide, "position", label, minimum=1))
        for key in ("title", "code", "language", "comment"):
            clean_text(_string(slide, key, label), key)
        assets = slide.get("assets")
        if not isinstance(assets, list):
            raise FormatError(f"{label}: assets deve essere una lista.")
        for asset_position, asset in enumerate(assets, start=1):
            if not isinstance(asset, dict):
                raise FormatError(f"{label}: ogni allegato deve essere un oggetto.")
            ref = _string(asset, "ref", f"allegato in {label}", allow_empty=False)
            if ref in refs:
                raise FormatError(f"ref duplicato: {ref!r}.")
            refs.add(ref)
            if "position" in asset:
                _integer(asset, "position", f"allegato {ref}", minimum=1)
            else:
                asset["position"] = asset_position
            path = _string(asset, "path", f"allegato {ref}", allow_empty=False)
            _validate_asset_path(path)
            if path in asset_paths:
                raise FormatError(f"Percorso allegato duplicato: {path!r}.")
            asset_paths.add(path)
            _string(asset, "original_name", f"allegato {ref}", allow_empty=False)
            _string(asset, "mime", f"allegato {ref}", allow_empty=False)
            _integer(asset, "size_bytes", f"allegato {ref}", minimum=0)
            digest = _string(asset, "sha256", f"allegato {ref}", allow_empty=False)
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest.lower()):
                raise FormatError(f"sha256 non valido per l'allegato {ref!r}.")
    if len(set(positions)) != len(positions):
        raise FormatError("Posizioni slide duplicate nel manifest.")
    return manifest
