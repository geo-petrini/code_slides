import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Asset, Deck, Slide, User


def test_password_hash_non_in_chiaro(app):
    user = User(email="hash@example.com")
    user.set_password("super-segreta")
    assert user.password_hash != "super-segreta"
    assert user.check_password("super-segreta")
    assert not user.check_password("sbagliata")


def test_email_unica(app):
    primo = User(email="dup@example.com")
    primo.set_password("password")
    secondo = User(email="dup@example.com")
    secondo.set_password("password")
    db.session.add(primo)
    db.session.commit()
    db.session.add(secondo)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_cascade_deck_slide_asset(app, author_a):
    deck = Deck(owner_id=author_a.id, title="Deck", slug="cascade")
    slide = Slide(deck=deck, position=1, title="Uno", code="print(1)", language="python")
    asset = Asset(
        slide=slide,
        kind="image",
        path="/tmp/fake.png",
        mime="image/png",
        size_bytes=10,
        original_name="fake.png",
    )
    db.session.add(deck)
    db.session.commit()

    db.session.delete(deck)
    db.session.commit()

    assert Deck.query.count() == 0
    assert Slide.query.count() == 0
    assert Asset.query.count() == 0


def test_al_massimo_un_asset_per_kind(app, author_a):
    deck = Deck(owner_id=author_a.id, title="Deck", slug="assets")
    slide = Slide(deck=deck, position=1)
    db.session.add(slide)
    db.session.commit()

    for nome in ("uno.png", "due.png"):
        db.session.add(
            Asset(
                slide_id=slide.id,
                kind="image",
                path=f"/tmp/{nome}",
                mime="image/png",
                size_bytes=1,
                original_name=nome,
            )
        )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
