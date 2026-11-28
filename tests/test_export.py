import hashlib
import io
import json
import zipfile

import pytest

from app.deck_format import (
    FORMAT_NAME,
    SCHEMA_VERSION,
    build_manifest,
    current_db_revision,
    export_zip,
    validate_manifest,
)
from app.extensions import db
from app.models import Asset, Slide
from app.uploads import upload_dir


def login(client, email="a@example.com", password="password-a"):
    return client.post(
        "/auth/login", data={"email": email, "password": password}
    )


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
def full_deck(app, deck_of_a):
    deck = deck_of_a
    deck.description = "Descrizione di prova"
    deck.theme = "github-light"
    first = Slide(
        deck_id=deck.id, position=1, title="Prima", code="print(1)",
        language="python", comment="",
    )
    second = Slide(
        deck_id=deck.id, position=2, title="Seconda", code="console.log(2)",
        language="javascript", comment="Una nota",
    )
    db.session.add_all([second, first])
    db.session.commit()

    add_asset(second, "doc-1.pdf", b"%PDF-1.4 documento", "note.pdf",
              "application/pdf", 1)
    add_asset(second, "file-2.png", b"\x89PNG\r\n\x1a\nimmagine", "foto.png",
              "image/png", 2)
    return deck


def test_manifest_versionato_senza_dati_locali(app, full_deck):
    manifest = build_manifest(full_deck, exported_at="2026-11-28T00:00:00Z")

    assert manifest["format"] == FORMAT_NAME
    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest["db_revision"] == current_db_revision()
    assert manifest["exported_at"] == "2026-11-28T00:00:00Z"
    assert manifest["generator"] == "code-slides"
    assert manifest["deck"] == {
        "title": "Deck di A",
        "description": "Descrizione di prova",
        "theme": "github-light",
        "status": "draft",
    }
    blob = json.dumps(manifest)
    for forbidden in ("slug", "owner", "created_at", "updated_at", '"id":'):
        assert forbidden not in blob
    assert [slide["position"] for slide in manifest["slides"]] == [1, 2]
    assert [slide["title"] for slide in manifest["slides"]] == ["Prima", "Seconda"]

    assets = manifest["slides"][1]["assets"]
    assert [asset["ref"] for asset in assets] == ["a1", "a2"]
    assert [asset["original_name"] for asset in assets] == ["note.pdf", "foto.png"]
    assert all(asset["path"].startswith("assets/") for asset in assets)
    assert assets[0]["size_bytes"] == len(b"%PDF-1.4 documento")
    assert assets[0]["sha256"] == hashlib.sha256(b"%PDF-1.4 documento").hexdigest()
    assert assets[1]["sha256"] == hashlib.sha256(b"\x89PNG\r\n\x1a\nimmagine").hexdigest()
    assert validate_manifest(manifest) is manifest


def test_export_zip_ispezionabile(app, full_deck):
    data = export_zip(full_deck)
    assert zipfile.is_zipfile(io.BytesIO(data))

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        assert names[0] == "manifest.json"
        assert set(names[1:]) == {"assets/doc-1.pdf", "assets/file-2.png"}
        manifest = json.loads(archive.read("manifest.json"))
        assert archive.read("assets/doc-1.pdf") == b"%PDF-1.4 documento"
        assert archive.read("assets/file-2.png") == b"\x89PNG\r\n\x1a\nimmagine"
        for asset in manifest["slides"][1]["assets"]:
            assert hashlib.sha256(archive.read(asset["path"])).hexdigest() == asset["sha256"]


def test_endpoint_export_e_protetto(client, full_deck, author_b):
    url = f"/studio/decks/{full_deck.id}/export"

    assert client.get(url).status_code == 302

    login(client, "b@example.com", "password-b")
    assert client.get(url).status_code == 404

    client.post("/auth/logout")
    login(client)
    response = client.get(url)
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/zip"
    assert "attachment" in response.headers["Content-Disposition"]
    assert "Deck_di_A.codeslides.zip" in response.headers["Content-Disposition"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert zipfile.is_zipfile(io.BytesIO(response.data))


def test_cli_export_deck(app, full_deck, tmp_path):
    runner = app.test_cli_runner()
    target = tmp_path / "esportato.zip"

    result = runner.invoke(args=["export-deck", str(full_deck.id), "-o", str(target)])

    assert result.exit_code == 0, result.output
    assert target.exists()
    assert zipfile.is_zipfile(target)
    with zipfile.ZipFile(target) as archive:
        assert json.loads(archive.read("manifest.json"))["deck"]["title"] == "Deck di A"


def test_cli_export_deck_sconosciuto(app):
    result = app.test_cli_runner().invoke(args=["export-deck", "9999"])

    assert result.exit_code != 0
    assert "non trovato" in result.output


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda m: m.update(format="altro"), "Formato sconosciuto"),
        (lambda m: m.update(schema_version=2), "non supportata"),
        (lambda m: m.update(deck="non un oggetto"), "metadati del deck"),
        (lambda m: m["slides"][1]["assets"][0].update(path="assets/../x.png"),
         "Percorso allegato non valido"),
        (lambda m: m["slides"][1]["assets"][0].update(path="assets/sub/x.png"),
         "Percorso allegato non valido"),
        (lambda m: m["slides"][1]["assets"][0].update(ref=m["slides"][1]["assets"][1]["ref"]),
         "ref duplicato"),
        (lambda m: m["slides"][1]["assets"][0].update(sha256="abc"),
         "sha256 non valido"),
        (lambda m: m["slides"][1].update(position=m["slides"][0]["position"]),
         "Posizioni slide duplicate"),
    ],
)
def test_manifest_rifiuta_dati_non_supportati(app, full_deck, mutate, message):
    manifest = build_manifest(full_deck)
    mutate(manifest)

    with pytest.raises(ValueError, match=message):
        validate_manifest(manifest)


def test_ui_offre_esportazione(client, deck_of_a):
    login(client)
    page = client.get("/studio/")

    assert f"/studio/decks/{deck_of_a.id}/export".encode() in page.data
    assert b"Esporta ZIP" in page.data
