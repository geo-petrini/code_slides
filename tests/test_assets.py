import io
from pathlib import Path

from app.extensions import db
from app.models import Asset, Deck, Slide
from app.uploads import cleanup_orphans

from test_studio import login, new_slide

PNG = b"\x89PNG\r\n\x1a\n" + b"immagine fittizia"
WAV = b"RIFF\x00\x00\x00\x00WAVEaudio fittizia"
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


def upload(client, slide_id, payload, name, mime):
    return client.post(
        f"/studio/slides/{slide_id}/assets",
        data={"file": (io.BytesIO(payload), name, mime)},
    )


def stored_paths(app):
    folder = Path(app.config["UPLOAD_FOLDER"])
    if not folder.exists():
        return []
    return sorted(path.name for path in folder.iterdir())


def test_upload_immagine_e_servizio_protetto(client, app, deck_of_a, author_b):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    response = upload(client, slide["id"], PNG, "shot.png", "image/png")

    assert response.status_code == 201
    asset = response.get_json()["asset"]
    assert asset["display"] == "image"
    assert asset["position"] == 1
    assert asset["original_name"] == "shot.png"
    assert asset["mime"] == "image/png"
    assert len(stored_paths(app)) == 1

    page = client.get(asset["url"])
    assert page.status_code == 200
    assert page.data == PNG
    assert page.headers["Cache-Control"] == "private, no-store"
    assert "attachment" not in page.headers["Content-Disposition"]

    client.post("/auth/logout")
    login(client, "b@example.com", "password-b")
    assert client.get(asset["url"]).status_code == 404
    assert upload(client, slide["id"], PNG, "furto.png", "image/png").status_code == 404
    assert (
        client.delete(
            f"/studio/slides/{slide['id']}/assets/{asset['id']}"
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/studio/slides/{slide['id']}/assets/reorder",
            json={"ids": [asset["id"]]},
        ).status_code
        == 404
    )


def test_upload_rifiuta_formati_non_validi(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)

    assert upload(client, slide["id"], b"testo", "script.exe", "application/octet-stream").status_code == 400
    assert upload(client, slide["id"], b"<svg/>", "x.svg", "image/svg+xml").status_code == 400
    assert upload(client, slide["id"], b"<html/>", "x.html", "text/html").status_code == 400
    assert upload(client, slide["id"], b"testo qualunque", "fake.png", "image/png").status_code == 400
    assert upload(client, slide["id"], PNG, "fake.wav", "audio/wav").status_code == 400
    assert upload(client, slide["id"], b"", "vuoto.txt", "text/plain").status_code == 400
    assert stored_paths(app) == []


def test_limite_dimensione_configurabile(client, app, deck_of_a):
    app.config["MAX_IMAGE_BYTES"] = 16
    login(client)
    slide = new_slide(client, deck_of_a.id)

    assert upload(client, slide["id"], PNG, "grande.png", "image/png").status_code == 400
    app.config["MAX_IMAGE_BYTES"] = len(PNG)
    assert upload(client, slide["id"], PNG, "ok.png", "image/png").status_code == 201


def test_limite_allegati_per_slide(client, app, deck_of_a):
    app.config["MAX_ATTACHMENTS_PER_SLIDE"] = 2
    login(client)
    slide = new_slide(client, deck_of_a.id)

    assert upload(client, slide["id"], PNG, "uno.png", "image/png").status_code == 201
    assert upload(client, slide["id"], WAV, "due.wav", "audio/wav").status_code == 201
    response = upload(client, slide["id"], PDF, "tre.pdf", "application/pdf")

    assert response.status_code == 400
    assert "allegati" in response.get_json()["error"]
    assert len(stored_paths(app)) == 2


def test_upload_generico_scaricabile_con_header_sicuri(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    response = upload(client, slide["id"], PDF, "manuale.pdf", "application/pdf")

    assert response.status_code == 201
    asset = response.get_json()["asset"]
    assert asset["display"] == "file"
    assert asset["mime"] == "application/pdf"

    served = client.get(asset["url"])
    assert served.status_code == 200
    assert served.data == PDF
    assert "attachment" in served.headers["Content-Disposition"]
    assert "manuale.pdf" in served.headers["Content-Disposition"]
    assert served.headers["X-Content-Type-Options"] == "nosniff"


def test_rimozione_per_id_compatta_le_posizioni(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    first = upload(client, slide["id"], PNG, "prima.png", "image/png").get_json()["asset"]
    second = upload(client, slide["id"], PNG, "seconda.png", "image/png").get_json()["asset"]
    first_path = Path(app.config["UPLOAD_FOLDER"]) / db.session.get(Asset, first["id"]).path

    response = client.delete(f"/studio/slides/{slide['id']}/assets/{first['id']}")

    assert response.status_code == 200
    assets = response.get_json()["slides"][0]["assets"]
    assert [item["id"] for item in assets] == [second["id"]]
    assert [item["position"] for item in assets] == [1]
    assert not first_path.exists()
    assert Asset.query.count() == 1


def test_riordino_allegati(client, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    ids = [
        upload(client, slide["id"], PNG, f"{name}.png", "image/png").get_json()["asset"]["id"]
        for name in ("uno", "due", "tre")
    ]

    response = client.patch(
        f"/studio/slides/{slide['id']}/assets/reorder",
        json={"ids": list(reversed(ids))},
    )

    assert response.status_code == 200
    assets = response.get_json()["slides"][0]["assets"]
    assert [item["id"] for item in assets] == list(reversed(ids))
    assert [item["position"] for item in assets] == [1, 2, 3]


def test_duplica_slide_copia_gli_allegati(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    upload(client, slide["id"], PNG, "immagine.png", "image/png")
    upload(client, slide["id"], PDF, "manuale.pdf", "application/pdf")

    response = client.post(f"/studio/slides/{slide['id']}/duplicate")
    assert response.status_code == 201
    assert len(stored_paths(app)) == 4
    copied = next(
        item for item in response.get_json()["slides"] if item["id"] == response.get_json()["new_id"]
    )
    assert {asset["display"] for asset in copied["assets"]} == {"image", "file"}
    assert [asset["position"] for asset in copied["assets"]] == [1, 2]
    assert all(
        asset["url"] != original["url"]
        for asset in copied["assets"]
        for original in response.get_json()["slides"][0]["assets"]
    )


def test_cancellazione_slide_e_deck_rimuove_i_file(client, app, deck_of_a):
    login(client)
    first = new_slide(client, deck_of_a.id)
    second = new_slide(client, deck_of_a.id)
    upload(client, first["id"], PNG, "uno.png", "image/png")
    upload(client, second["id"], WAV, "due.wav", "audio/wav")

    assert client.post(f"/studio/slides/{first['id']}/delete").status_code == 200
    assert len(stored_paths(app)) == 1
    assert client.post(f"/studio/decks/{deck_of_a.id}/delete").status_code == 302
    assert stored_paths(app) == []
    assert Asset.query.count() == 0


def test_patch_tema_accetta_solo_i_due_temi(client, deck_of_a):
    login(client)
    assert client.patch(
        f"/studio/decks/{deck_of_a.id}", json={"theme": "github-light"}
    ).status_code == 200
    assert db.session.get(Deck, deck_of_a.id).theme == "github-light"
    assert client.patch(
        f"/studio/decks/{deck_of_a.id}", json={"theme": "nord"}
    ).status_code == 400
    assert db.session.get(Deck, deck_of_a.id).theme == "github-light"


def test_frontend_usa_display_e_lista_unificata():
    root = Path(__file__).resolve().parents[1]
    static = root / "app" / "static"
    for name in ("editor.js", "player.js"):
        code = (static / name).read_text(encoding="utf-8")
        assert "asset.kind" not in code
        assert "assetDisplay" in code

    editor = (root / "app" / "templates" / "studio" / "deck.html").read_text(
        encoding="utf-8"
    )
    player = (root / "app" / "templates" / "play" / "deck.html").read_text(
        encoding="utf-8"
    )
    assert 'id="asset-list"' in editor
    assert 'id="preview-assets"' in editor
    assert 'id="player-assets"' in player
    assert 'id="image-upload-field"' not in editor
    assert 'id="player-audio-wrap"' not in player


def test_cleanup_orfani_rimuove_solo_file_non_referenziati(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    upload(client, slide["id"], PNG, "referenziato.png", "image/png")
    folder = Path(app.config["UPLOAD_FOLDER"])
    orphan = folder / "orfano.png"
    orphan.write_bytes(PNG)

    removed = cleanup_orphans()

    assert removed == ["orfano.png"]
    assert len(stored_paths(app)) == 1
