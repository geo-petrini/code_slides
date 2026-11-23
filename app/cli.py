"""Comandi CLI dell'applicazione."""

import os

import click
from flask import current_app

from .extensions import db
from .models import User
from .uploads import cleanup_orphans


def register_cli(app):
    @app.cli.command("create-author")
    def create_author():
        """Crea un autore leggendo AUTHOR_EMAIL e AUTHOR_PASSWORD dal .env."""
        email = os.environ.get("AUTHOR_EMAIL", "").strip().lower()
        password = os.environ.get("AUTHOR_PASSWORD", "")

        if not email or not password:
            raise click.ClickException(
                "Imposta AUTHOR_EMAIL e AUTHOR_PASSWORD nel file .env "
                "(vedi .env.example)."
            )

        if User.query.filter_by(email=email).first() is not None:
            raise click.ClickException(f"Esiste già un autore con email {email}.")

        author = User(email=email, role="author")
        author.set_password(password)
        db.session.add(author)
        db.session.commit()
        click.echo(f"Autore creato: {email}")

    @app.cli.command("cleanup-assets")
    def cleanup_assets_command():
        """Elimina dalla cartella upload i file non referenziati nel database."""
        removed = cleanup_orphans()
        click.echo(f"File orfani rimossi: {len(removed)}")
