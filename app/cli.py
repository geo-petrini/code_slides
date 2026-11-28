"""Comandi CLI dell'applicazione."""

import os
import uuid
from pathlib import Path

import click
from flask import current_app
from werkzeug.utils import secure_filename

from .deck_format import (
    EXPORT_SUFFIX,
    FormatError,
    export_zip,
    import_deck_files,
    read_archive,
    unique_slug,
)
from .extensions import db
from .models import Deck, User
from .uploads import cleanup_orphans


def register_cli(app):
    @app.cli.command("create-admin")
    def create_admin():
        """Crea il primo admin leggendo ADMIN_EMAIL e ADMIN_PASSWORD dal .env."""
        email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        password = os.environ.get("ADMIN_PASSWORD", "")

        if not email or not password:
            raise click.ClickException(
                "Imposta ADMIN_EMAIL e ADMIN_PASSWORD nel file .env "
                "(vedi .env.example)."
            )

        if User.query.filter_by(email=email).first() is not None:
            raise click.ClickException(f"Esiste già un account con email {email}.")

        admin = User(email=email, role="admin")
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Admin creato: {email}")

    @app.cli.command("set-role")
    @click.argument("email")
    @click.argument("role", type=click.Choice(["author", "admin"]))
    def set_role(email, role):
        """Cambia il ruolo di un account esistente (author o admin)."""
        user = User.query.filter_by(email=email.strip().lower()).first()
        if user is None:
            raise click.ClickException(f"Account non trovato: {email}.")
        if (
            user.role == "admin"
            and role == "author"
            and User.query.filter_by(role="admin").count() == 1
        ):
            raise click.ClickException("Non puoi rimuovere l'ultimo admin.")
        user.role = role
        db.session.commit()
        click.echo(f"{user.email} è ora {role}.")

    @app.cli.command("export-deck")
    @click.argument("deck_id", type=int)
    @click.option(
        "-o", "--output", type=click.Path(path_type=Path),
        help="File ZIP di destinazione (default: <titolo>.codeslides.zip).",
    )
    def export_deck_command(deck_id, output):
        """Esporta un deck come ZIP .codeslides.zip."""
        deck = db.session.get(Deck, deck_id)
        if deck is None:
            raise click.ClickException(f"Deck {deck_id} non trovato.")
        try:
            data = export_zip(deck)
        except FormatError as error:
            raise click.ClickException(str(error)) from error
        name = secure_filename(deck.title) or "deck"
        target = output or Path.cwd() / f"{name}{EXPORT_SUFFIX}"
        try:
            target.write_bytes(data)
        except OSError as error:
            raise click.ClickException(f"Impossibile scrivere {target}: {error}") from error
        click.echo(f"Esportato: {target}")

    @app.cli.command("import-deck")
    @click.argument("archive", type=click.Path(exists=True, path_type=Path))
    @click.option(
        "--owner", "owner_email",
        help="Email dell'autore che possiederà il deck (default: ADMIN_EMAIL).",
    )
    def import_deck_command(archive, owner_email):
        """Importa uno ZIP .codeslides.zip come nuovo deck in bozza."""
        email = (owner_email or os.environ.get("ADMIN_EMAIL", "")).strip().lower()
        owner = User.query.filter_by(email=email).first() if email else None
        if owner is None:
            raise click.ClickException("Autore non trovato: imposta --owner o ADMIN_EMAIL.")
        try:
            manifest, files = read_archive(archive.read_bytes())
            deck = import_deck_files(manifest, files, owner.id)
        except (OSError, FormatError) as error:
            raise click.ClickException(str(error)) from error
        click.echo(f"Importato deck {deck.id}: {deck.title}")

    @app.cli.command("cleanup-assets")
    def cleanup_assets_command():
        """Elimina dalla cartella upload i file non referenziati nel database."""
        removed = cleanup_orphans()
        click.echo(f"File orfani rimossi: {len(removed)}")
