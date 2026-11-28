"""Application factory di Code Slides."""

from pathlib import Path

from flask import Flask

from .config import Config, TestingConfig
from .extensions import csrf, db, login_manager, migrate


def create_app(config_object=None, config_overrides=None):
    """Crea e configura un'istanza dell'applicazione.

    ``config_object`` permette di scegliere una classe di configurazione
    (utile nei test); ``config_overrides`` applica override puntuali.
    """
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    if config_overrides:
        app.config.update(config_overrides)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            user = db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None
        # Un utente sospeso perde subito anche le sessioni già aperte.
        return user if user is not None and user.is_active else None

    from .admin import admin_bp
    from .auth import auth_bp
    from .play import play_bp
    from .studio import studio_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(studio_bp)
    app.register_blueprint(play_bp)
    app.register_blueprint(admin_bp)

    from .cli import register_cli

    register_cli(app)

    return app


__all__ = ["create_app", "Config", "TestingConfig"]
