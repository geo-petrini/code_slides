"""Formato di scambio dei deck (M8): manifest versionato e ZIP con allegati.

Il manifest non contiene slug, owner, ID del database né timestamp del DB:
sono dati locali all'installazione e non devono comparire nel file esportato.
L'unica data presente è ``exported_at``, cioè quando è stato creato l'archivio.
"""

from __future__ import annotations

import hashlib
import io
import json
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


class FormatError(ValueError):
    """Manifest incomprensibile, incompleto o non supportato."""


def current_db_revision():
    """Restituisce la revisione head delle migrazioni, cioè lo schema usato."""
    ini = Path(__file__).resolve().parent.parent / "migrations" / "alembic.ini"
    try:
        config = Config(str(ini))
        config.set_main_option("script_location", str(ini.parent))
        return ScriptDirectory.from_config(config).get_current_head() or "unknown"
    except Exception:  # installazione senza file di migrazione
        return "unknown"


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

    slides = manifest.get("slides")
    if not isinstance(slides, list):
        raise FormatError("Il manifest deve contenere una lista di slides.")
    positions = []
    refs = set()
    for index, slide in enumerate(slides, start=1):
        label = f"slide {index}"
        if not isinstance(slide, dict):
            raise FormatError(f"{label}: deve essere un oggetto.")
        positions.append(_integer(slide, "position", label, minimum=1))
        for key in ("title", "code", "language", "comment"):
            _string(slide, key, label)
        assets = slide.get("assets")
        if not isinstance(assets, list):
            raise FormatError(f"{label}: assets deve essere una lista.")
        for asset in assets:
            if not isinstance(asset, dict):
                raise FormatError(f"{label}: ogni allegato deve essere un oggetto.")
            ref = _string(asset, "ref", f"allegato in {label}", allow_empty=False)
            if ref in refs:
                raise FormatError(f"ref duplicato: {ref!r}.")
            refs.add(ref)
            path = _string(asset, "path", f"allegato {ref}", allow_empty=False)
            _validate_asset_path(path)
            _string(asset, "original_name", f"allegato {ref}", allow_empty=False)
            _string(asset, "mime", f"allegato {ref}", allow_empty=False)
            _integer(asset, "size_bytes", f"allegato {ref}", minimum=0)
            digest = _string(asset, "sha256", f"allegato {ref}", allow_empty=False)
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest.lower()):
                raise FormatError(f"sha256 non valido per l'allegato {ref!r}.")
    if len(set(positions)) != len(positions):
        raise FormatError("Posizioni slide duplicate nel manifest.")
    return manifest
