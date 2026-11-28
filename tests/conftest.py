import pytest

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import Deck, User


@pytest.fixture
def app(tmp_path):
    application = create_app(
        TestingConfig, {"UPLOAD_FOLDER": str(tmp_path / "uploads")}
    )
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def csrf_client(tmp_path):
    """Client con CSRF attivo, per verificare che le POST siano protette."""
    application = create_app(
        TestingConfig,
        {
            "WTF_CSRF_ENABLED": True,
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        },
    )
    with application.app_context():
        db.create_all()
        yield application.test_client()
        db.session.remove()
        db.drop_all()


@pytest.fixture
def author_a(app):
    user = User(email="a@example.com")
    user.set_password("password-a")
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def author_b(app):
    user = User(email="b@example.com")
    user.set_password("password-b")
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def admin_user(app):
    user = User(email="admin@example.com", role="admin")
    user.set_password("password-admin")
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def deck_of_a(app, author_a):
    deck = Deck(owner_id=author_a.id, title="Deck di A", slug="deck-di-a")
    db.session.add(deck)
    db.session.commit()
    return deck


@pytest.fixture
def deck_of_b(app, author_b):
    deck = Deck(owner_id=author_b.id, title="Deck di B", slug="deck-di-b")
    db.session.add(deck)
    db.session.commit()
    return deck
