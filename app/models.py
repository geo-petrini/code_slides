"""Modelli dati del dominio (vedi _docs/REQUISITI.md, sezione 2)."""

from flask_login import UserMixin

from .extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(32), nullable=False, default="author")
    active = db.Column(
        db.Boolean, nullable=False, default=True, server_default=db.true()
    )
    display_name = db.Column(db.String(80), nullable=False, default="")
    bio = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now())

    decks = db.relationship(
        "Deck", back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def is_active(self):
        """Flask-Login usa questa proprietà: un utente sospeso non può accedere."""
        return bool(self.active)

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def display_label(self):
        return self.display_name.strip() or self.email

    def set_password(self, password):
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        from werkzeug.security import check_password_hash

        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.email}>"


class Deck(db.Model):
    __tablename__ = "decks"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    theme = db.Column(db.String(64), nullable=False, default="github-dark")
    status = db.Column(db.String(16), nullable=False, default="draft", index=True)
    slug = db.Column(db.String(255), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now(),
        onupdate=db.func.now(),
    )

    owner = db.relationship("User", back_populates="decks")
    slides = db.relationship(
        "Slide",
        back_populates="deck",
        cascade="all, delete-orphan",
        order_by="Slide.position",
    )

    def __repr__(self):
        return f"<Deck {self.slug!r} ({self.status})>"


class Slide(db.Model):
    __tablename__ = "slides"

    id = db.Column(db.Integer, primary_key=True)
    deck_id = db.Column(
        db.Integer, db.ForeignKey("decks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(255), nullable=False, default="")
    code = db.Column(db.Text, nullable=False, default="")
    language = db.Column(db.String(64), nullable=False, default="python")
    comment = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.now(),
        onupdate=db.func.now(),
    )

    deck = db.relationship("Deck", back_populates="slides")
    assets = db.relationship(
        "Asset",
        back_populates="slide",
        cascade="all, delete-orphan",
        order_by="Asset.position",
    )

    def __repr__(self):
        return f"<Slide {self.position} of deck {self.deck_id}>"


class Asset(db.Model):
    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    slide_id = db.Column(
        db.Integer, db.ForeignKey("slides.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position = db.Column(db.Integer, nullable=False, default=1)
    path = db.Column(db.String(512), nullable=False)
    mime = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    original_name = db.Column(db.String(255), nullable=False)

    slide = db.relationship("Slide", back_populates="assets")

    @property
    def display(self):
        """Categoria di rendering, derivata dal MIME (image | audio | file)."""
        if self.mime.startswith("image/"):
            return "image"
        if self.mime.startswith("audio/"):
            return "audio"
        return "file"

    def __repr__(self):
        return f"<Asset {self.display} slide={self.slide_id} position={self.position}>"
