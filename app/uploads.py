"""Allegati delle slide: validazione, file su disco e pulizia degli orfani.

Il percorso salvato nel database è solo il nome file generato (UUID + estensione):
la cartella viene configurata con ``UPLOAD_FOLDER`` e non è mai esposta al browser.
"""

import mimetypes
import shutil
import uuid
from pathlib import Path
from urllib.parse import quote

from flask import current_app
from werkzeug.utils import secure_filename

from .extensions import db

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
}

# I file serviti inline potrebbero eseguire script o contenere markup attivo.
BLOCKED_EXTENSIONS = {
    ".html", ".htm", ".xhtml", ".shtml", ".svg", ".js", ".mjs", ".cjs",
    ".vbs", ".exe", ".dll", ".bat", ".cmd", ".com", ".ps1", ".sh", ".bash",
    ".php", ".phtml", ".jsp", ".asp", ".aspx", ".jar", ".class", ".msi",
    ".scr", ".hta", ".url", ".lnk",
}

BLOCKED_MIMES = {
    "text/html", "application/xhtml+xml", "image/svg+xml",
    "application/javascript", "text/javascript", "application/x-javascript",
    "application/ecmascript", "text/vbscript", "application/x-msdownload",
}


def upload_dir():
    """Restituisce la cartella degli allegati come ``Path``."""
    return Path(current_app.config["UPLOAD_FOLDER"])


def _magic_ok(mime, head):
    """Controlla i byte iniziali: estensione e MIME dichiarati non bastano."""
    if mime == "image/png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if mime == "image/gif":
        return head.startswith((b"GIF87a", b"GIF89a"))
    if mime == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if mime == "audio/wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if mime == "audio/ogg":
        return head.startswith(b"OggS")
    if mime == "audio/mp4":
        return head[4:8] == b"ftyp"
    if mime == "audio/mpeg":
        # ID3 oppure sync frame MPEG (0xFF seguito da tre bit a 1).
        return head.startswith(b"ID3") or (
            len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0
        )
    return False


def validate_upload(storage):
    """Valida il file e restituisce ``(estensione, mime, dimensione, nome)``.

    Il MIME di immagini e audio è sempre derivato dall'estensione e verificato
    con i byte iniziali; per gli altri tipi l'estensione determina il MIME,
    con una deny-list dei formati pericolosi da servire inline.
    """
    if storage is None or not storage.filename:
        raise ValueError("Nessun file selezionato.")

    original_name = Path(storage.filename.replace("\\", "/")).name
    extension = Path(original_name).suffix.lower()

    if extension in IMAGE_TYPES:
        mime = IMAGE_TYPES[extension]
        limit_key = "MAX_IMAGE_BYTES"
        check_magic = True
    elif extension in AUDIO_TYPES:
        mime = AUDIO_TYPES[extension]
        limit_key = "MAX_AUDIO_BYTES"
        check_magic = True
    else:
        if extension in BLOCKED_EXTENSIONS:
            raise ValueError("Tipo di file non consentito.")
        mime = mimetypes.guess_type(original_name)[0] or "application/octet-stream"
        if mime in BLOCKED_MIMES:
            raise ValueError("Tipo di file non consentito.")
        limit_key = "MAX_ATTACHMENT_BYTES"
        check_magic = False

    if check_magic and storage.mimetype and storage.mimetype.lower() != mime:
        raise ValueError("Il tipo del file non corrisponde all'estensione.")

    limit = current_app.config[limit_key]
    storage.stream.seek(0, 2)
    size = storage.stream.tell()
    storage.stream.seek(0)
    if size == 0:
        raise ValueError("Il file è vuoto.")
    if size > limit:
        raise ValueError(
            f"File troppo grande: il limite è {limit // (1024 * 1024)} MB."
        )

    if check_magic:
        head = storage.stream.read(12)
        storage.stream.seek(0)
        if not _magic_ok(mime, head):
            raise ValueError(
                "Il contenuto del file non corrisponde al formato dichiarato."
            )
    return extension, mime, size, original_name[:255]


def validate_asset_bytes(original_name, mime, content):
    """Applica le stesse regole d'upload ai file già presenti in uno ZIP importato."""
    original_name = Path(original_name.replace("\\", "/")).name
    extension = Path(original_name).suffix.lower()
    if extension in IMAGE_TYPES:
        expected = IMAGE_TYPES[extension]
        limit = current_app.config["MAX_IMAGE_BYTES"]
    elif extension in AUDIO_TYPES:
        expected = AUDIO_TYPES[extension]
        limit = current_app.config["MAX_AUDIO_BYTES"]
    else:
        if extension in BLOCKED_EXTENSIONS:
            raise ValueError("Tipo di file non consentito.")
        expected = mimetypes.guess_type(original_name)[0] or "application/octet-stream"
        if expected in BLOCKED_MIMES:
            raise ValueError("Tipo di file non consentito.")
        limit = current_app.config["MAX_ATTACHMENT_BYTES"]

    if mime != expected:
        raise ValueError("Il tipo del file non corrisponde all'estensione.")
    if not content:
        raise ValueError("Il file è vuoto.")
    if len(content) > limit:
        raise ValueError(
            f"File troppo grande: il limite è {limit // (1024 * 1024)} MB."
        )
    if expected in IMAGE_TYPES.values() or expected in AUDIO_TYPES.values():
        if not _magic_ok(expected, content[:12]):
            raise ValueError(
                "Il contenuto del file non corrisponde al formato dichiarato."
            )
    return original_name[:255]


def save_upload(storage):
    """Valida e scrive il file su disco; restituisce i metadati per il database."""
    extension, mime, size, original_name = validate_upload(storage)
    filename = f"{uuid.uuid4().hex}{extension}"
    folder = upload_dir()
    folder.mkdir(parents=True, exist_ok=True)
    storage.save(folder / filename)
    return {
        "path": filename,
        "mime": mime,
        "size_bytes": size,
        "original_name": original_name,
    }


def download_headers(mime, original_name, response):
    """Impedisce l'esecuzione inline dei file non immagine/audio."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    if mime.startswith(("image/", "audio/")):
        return response
    safe = secure_filename(original_name) or "download"
    response.headers["Content-Disposition"] = (
        f"attachment; filename=\"{safe}\"; "
        f"filename*=UTF-8''{quote(original_name)}"
    )
    return response


def safe_name(filename):
    """Nome file salvato nel DB: solo basename, mai un percorso."""
    return Path(filename).name


def remove_file(filename):
    """Cancella un file della cartella allegati, se esiste."""
    (upload_dir() / safe_name(filename)).unlink(missing_ok=True)


def copy_file(filename):
    """Copia un allegato con un nuovo nome, per la duplica slide."""
    source = upload_dir() / safe_name(filename)
    target = f"{uuid.uuid4().hex}{source.suffix.lower()}"
    shutil.copyfile(source, upload_dir() / target)
    return target


def cleanup_slide_files(slide):
    """Rimuove dal disco tutti gli allegati di una slide."""
    for asset in slide.assets:
        remove_file(asset.path)


def cleanup_deck_files(deck):
    """Rimuove dal disco tutti gli allegati di un deck."""
    for slide in deck.slides:
        cleanup_slide_files(slide)


def cleanup_orphans():
    """Elimina i file non referenziati dal database; restituisce i nomi rimossi."""
    from .models import Asset

    referenced = {row.path for row in db.session.query(Asset.path).all()}
    folder = upload_dir()
    if not folder.exists():
        return []
    removed = []
    for path in folder.iterdir():
        if path.is_file() and path.name not in referenced:
            path.unlink()
            removed.append(path.name)
    return removed
