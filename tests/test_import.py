import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from app import deck_format
from app.deck_format import build_manifest, export_zip
from app.extensions import db
from app.models import Asset, Deck, Slide
from app.uploads import upload_dir


def login(client, email="a@example.com", password="password-a"):
    return client.post("/auth/login", data={"email": email, "password": password})


def add_asset(slide, filename, data, original_name, mime, position):
    folder = upload_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / filename).write_bytes(data)
    asset = Asset(
        slide_id=slide.id,
        position=position,
        path=filename,
        mime=mime,
        size_bytes=len(data),
        original_name=original_name,
    )
    db.session.add(asset)
    db.session.commit()
    return asset


@pytest.fixture
def source_deck(app, deck_of_a):
    deck = deck_of_a
    deck.description = "Descrizione di prova"
    deck.theme = "github-light"
    first = Slide(
        deck_id=deck.id, position=1, title="Prima", code="print(1)",
        language="python", comment="Nota",
    )
    second = Slide(
        deck_id=deck.id, position=2, title="Seconda", code="console.log(2)",
        language="javascript", comment="",
    )
    db.session.add_all([second, first])
    db.session.commit()
    add_asset(second, "doc-src.txt", b"testo di prova", "note.txt", "text/plain", 1)
    add_asset(
        second, "img-src.png", b"\x89PNG\r\n\x1a\nimmagine", "foto.png",
        "image/png", 2,
    )
    return deck


def make_zip(manifest, files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        for path, content in files.items():
            archive.writestr(path, content)
    return buffer.getvalue()


def test_http_import_roundtrip(client, source_deck):
    original = export_zip(source_deck)
    login(client)

    page = client.get("/studio/")
    assert b"Importa ZIP" in page.data
    assert client.get("/studio/import").status_code == 200

    preview = client.post(
        "/studio/import",
        data={"archive": (io.BytesIO(original), "deck.codeslides.zip")},
        content_type="multipart/form-data",
    )
    assert preview.status_code == 200
    assert b"Anteprima dell'import" in preview.data
    assert b"Deck di A" in preview.data
    assert Deck.query.count() == 1

    confirm = client.post("/studio/import", data={"confirm": "1"})
    assert confirm.status_code == 302

    imported = Deck.query.filter(Deck.id != source_deck.id).one()
    assert imported.owner_id == source_deck.owner_id
    assert imported.title == "Deck di A"
    assert imported.description == "Descrizione di prova"
    assert imported.theme == "github-light"
    assert imported.status == "draft"
    assert imported.slug != source_deck.slug
    assert [slide.position for slide in imported.slides] == [1, 2]
    assert [slide.title for slide in imported.slides] == ["Prima", "Seconda"]

    assets = imported.slides[1].assets
    assert [asset.original_name for asset in assets] == ["note.txt", "foto.png"]
    assert [asset.mime for asset in assets] == ["text/plain", "image/png"]
    for asset in assets:
        assert (upload_dir() / asset.path).read_bytes() == (
            b"testo di prova" if asset.original_name == "note.txt"
            else b"\x89PNG\r\n\x1a\nimmagine"
        )

    reexported = export_zip(imported)
    with zipfile.ZipFile(io.BytesIO(reexported)) as archive:
        again = json.loads(archive.read("manifest.json"))
    before = build_manifest(source_deck)
    for field in ("exported_at", "db_revision"):
        again.pop(field)
        before.pop(field)
    again["deck"].pop("status")
    before["deck"].pop("status")
    for slide in again["slides"] + before["slides"]:
        for asset in slide["assets"]:
            asset.pop("path")
    assert again == before


def test_import_rifiuta_archivi_malevoli(client, source_deck):
    manifest = build_manifest(source_deck)
    files = {"assets/doc-src.txt": b"testo di prova", "assets/img-src.png": b"\x89PNG\r\n\x1a\nimmagine"}
    login(client)

    cases = [
        ("checksum", make_zip(manifest, {**files, "assets/doc-src.txt": b"altro di prova"}), "Checksum errato"),
        ("duplicate", make_zip({**manifest, "slides": [
            slide if index != 1 else {
                **slide,
                "assets": [
                    slide["assets"][0],
                    {**slide["assets"][1], "path": slide["assets"][0]["path"]},
                ],
            }
            for index, slide in enumerate(manifest["slides"])
        ]}, files), "Percorso allegato duplicato"),
        ("path", make_zip({**manifest, "slides": [
            slide if index != 1 else {
                **slide,
                "assets": [{**slide["assets"][0], "path": "assets/../evil.txt"}],
            }
            for index, slide in enumerate(manifest["slides"])
        ]}, files), "Percorso allegato non valido"),
    ]
    for label, data, message in cases:
        response = client.post(
            "/studio/import",
            data={"archive": (io.BytesIO(data), f"{label}.codeslides.zip")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 400
        assert message.encode() in response.data

    response = client.post(
        "/studio/import",
        data={"archive": (io.BytesIO(b"not a zip"), "deck.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert b"estensione" in response.data
    assert Deck.query.count() == 1


def test_import_protetto_e_anteprima_scaduta(client, source_deck, author_b):
    url = "/studio/import"
    assert client.get(url).status_code == 302
    login(client, "b@example.com", "password-b")
    assert client.post(
        url,
        data={"archive": (io.BytesIO(export_zip(source_deck)), "deck.codeslides.zip")},
        content_type="multipart/form-data",
    ).status_code == 200
    with client.session_transaction() as session:
        session.pop("import_token", None)
    assert client.post(url, data={"confirm": "1"}).status_code == 400
    assert Deck.query.count() == 1


def test_import_rifiuta_tipo_non_consentito(client, source_deck):
    manifest = build_manifest(source_deck)
    asset = dict(manifest["slides"][1]["assets"][0])
    asset.update(
        ref="evil", path="assets/evil.svg", original_name="evil.svg",
        mime="image/svg+xml", size_bytes=5, sha256=hashlib.sha256(b"<svg>").hexdigest(),
    )
    manifest["slides"][1]["assets"] = [asset]
    login(client)
    response = client.post(
        "/studio/import",
        data={"archive": (io.BytesIO(make_zip(manifest, {"assets/evil.svg": b"<svg>"})),
                          "deck.codeslides.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert b"non consentito" in response.data


def test_import_ruota_in_caso_di_errore(app, source_deck, monkeypatch):
    manifest = build_manifest(source_deck)
    deck_format.validate_manifest(manifest)
    files = {
        "assets/doc-src.txt": b"testo di prova",
        "assets/img-src.png": b"\x89PNG\r\n\x1a\nimmagine",
    }
    real_write = Path.write_bytes
    calls = []

    def failing_write(path, data):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("errore simulato")
        return real_write(path, data)

    monkeypatch.setattr(Path, "write_bytes", failing_write)
    with pytest.raises(OSError, match="errore simulato"):
        deck_format.import_deck_files(manifest, files, source_deck.owner_id)

    assert Deck.query.count() == 1
    assert Slide.query.count() == 2
    assert sorted(path.name for path in upload_dir().iterdir()) == [
        "doc-src.txt", "img-src.png",
    ]


def test_cli_import_deck(app, source_deck, tmp_path):
    archive = tmp_path / "deck.codeslides.zip"
    archive.write_bytes(export_zip(source_deck))
    result = app.test_cli_runner().invoke(
        args=["import-deck", str(archive), "--owner", "a@example.com"]
    )
    assert result.exit_code == 0, result.output
    imported = Deck.query.filter(Deck.id != source_deck.id).one()
    assert imported.title == "Deck di A"
    assert imported.status == "draft"


def test_cli_import_deck_senza_autore(app, source_deck, tmp_path):
    archive = tmp_path / "deck.codeslides.zip"
    archive.write_bytes(export_zip(source_deck))
    result = app.test_cli_runner().invoke(args=["import-deck", str(archive)])
    assert result.exit_code != 0
    assert "Autore non trovato" in result.output
