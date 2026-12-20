"""Configurazione dell'applicazione.

Le variabili d'ambiente vengono caricate da .env all'import del modulo:
in questo modo sono disponibili sia per l'app sia per i comandi CLI Flask.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "instance" / "code_slides.sqlite3"


def _size_from_env(name, default):
    """Legge un limite in byte dall'ambiente, con fallback al default in byte."""
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _count_from_env(name, default):
    """Legge un conteggio positivo dall'ambiente, con fallback al default."""
    value = _size_from_env(name, default)
    return value if value > 0 else default


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "sviluppo-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True
    # I token restano validi per l'intera sessione: con il default di Flask-WTF
    # (3600s) l'autosave dell'editor falliva con "CSRF token has expired" se la
    # pagina restava aperta senza modifiche per più di un'ora.
    WTF_CSRF_TIME_LIMIT = None

    # Allegati M3: cartella e limiti configurabili da .env.
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or str(
        BASE_DIR / "instance" / "uploads"
    )
    MAX_IMAGE_BYTES = _size_from_env("MAX_IMAGE_BYTES", 5 * 1024 * 1024)
    MAX_AUDIO_BYTES = _size_from_env("MAX_AUDIO_BYTES", 10 * 1024 * 1024)
    MAX_ATTACHMENT_BYTES = _size_from_env(
        "MAX_ATTACHMENT_BYTES", 10 * 1024 * 1024
    )
    MAX_ATTACHMENTS_PER_SLIDE = _count_from_env("MAX_ATTACHMENTS_PER_SLIDE", 10)

    # Import M9: tetto all'archivio decompresso e cartella di staging.
    MAX_IMPORT_BYTES = _size_from_env("MAX_IMPORT_BYTES", 100 * 1024 * 1024)


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
