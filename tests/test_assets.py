import io
from pathlib import Path

from app.extensions import db
from app.models import Asset, Deck, Slide
from app.uploads import cleanup_orphans

from test_studio import login, new_slide

PNG = b"\x89PNG\r\n\x1a\n" + b"immagine fittizia"
WAV = b"RIFF\x00\x00\x00\x00WAVEaudio fittizia"


def upload(client, slide_id, kind, payload, name, mime):
    return client.post(
        f"/studio/slides/{slide_id}/assets",
        data={"kind": kind, "file": (io.BytesIO(payload), name, mime)},
    )


def stored_paths(app):
    folder = Path(app.config["UPLOAD_FOLDER"])
    if not folder.exists():
        return []
    return sorted(path.name for path in folder.iterdir())


def test_upload_immagine_e_servizio_protetto(client, app, deck_of_a, author_b):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    response = upload(client, slide["id"], "image", PNG, "shot.png", "image/png")

    assert response.status_code == 201
    asset = response.get_json()["asset"]
    assert asset["kind"] == "image"
    assert asset["original_name"] == "shot.png"
    assert asset["mime"] == "image/png"
    assert len(stored_paths(app)) == 1

    page = client.get(asset["url"])
    assert page.status_code == 200
    assert page.data == PNG
    assert page.headers["Cache-Control"] == "private, no-store"

    client.post("/auth/logout")
    login(client, "b@example.com", "password-b")
    assert client.get(asset["url"]).status_code == 404
    assert upload(client, slide["id"], "image", PNG, "furto.png", "image/png").status_code == 404
    assert (
        client.delete(f"/studio/slides/{slide['id']}/assets/image").status_code == 404
    )


def test_upload_rifiuta_formati_non_validi(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)

    assert upload(client, slide["id"], "image", PNG, "script.exe", "image/png").status_code == 400
    assert upload(client, slide["id"], "image", b"testo qualunque", "fake.png", "image/png").status_code == 400
    assert upload(client, slide["id"], "audio", PNG, "fake.wav", "audio/wav").status_code == 400
    assert upload(client, slide["id"], "video", PNG, "fake.png", "image/png").status_code == 400
    assert stored_paths(app) == []


def test_limite_dimensione_configurabile(client, app, deck_of_a):
    app.config["MAX_IMAGE_BYTES"] = 16
    login(client)
    slide = new_slide(client, deck_of_a.id)

    assert upload(client, slide["id"], "image", PNG, "grande.png", "image/png").status_code == 400
    app.config["MAX_IMAGE_BYTES"] = len(PNG)
    assert upload(client, slide["id"], "image", PNG, "ok.png", "image/png").status_code == 201


def test_sostituzione_e_rimozione_cancellano_i_file(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    first = upload(client, slide["id"], "image", PNG, "prima.png", "image/png").get_json()["asset"]
    first_path = Path(app.config["UPLOAD_FOLDER"]) / db.session.get(Asset, first["id"]).path

    second = upload(client, slide["id"], "image", PNG, "seconda.png", "image/png").get_json()["asset"]
    assert not first_path.exists()
    assert Asset.query.count() == 1
    assert Asset.query.first().original_name == "seconda.png"

    second_path = Path(app.config["UPLOAD_FOLDER"]) / db.session.get(Asset, second["id"]).path
    response = client.delete(f"/studio/slides/{slide['id']}/assets/image")
    assert response.status_code == 200
    assert response.get_json()["slides"][0]["assets"] == []
    assert not second_path.exists()
    assert Asset.query.count() == 0


def test_duplica_slide_copia_gli_allegati(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    upload(client, slide["id"], "image", PNG, "immagine.png", "image/png")
    upload(client, slide["id"], "audio", WAV, "audio.wav", "audio/wav")

    response = client.post(f"/studio/slides/{slide['id']}/duplicate")
    assert response.status_code == 201
    assert len(stored_paths(app)) == 4
    copied = next(
        item for item in response.get_json()["slides"] if item["id"] == response.get_json()["new_id"]
    )
    assert {asset["kind"] for asset in copied["assets"]} == {"image", "audio"}
    assert all(
        asset["url"] != original["url"]
        for asset in copied["assets"]
        for original in response.get_json()["slides"][0]["assets"]
    )


def test_cancellazione_slide_e_deck_rimuove_i_file(client, app, deck_of_a):
    login(client)
    first = new_slide(client, deck_of_a.id)
    second = new_slide(client, deck_of_a.id)
    upload(client, first["id"], "image", PNG, "uno.png", "image/png")
    upload(client, second["id"], "audio", WAV, "due.wav", "audio/wav")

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


def test_cleanup_orfani_rimuove_solo_file_non_referenziati(client, app, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    upload(client, slide["id"], "image", PNG, "referenziato.png", "image/png")
    folder = Path(app.config["UPLOAD_FOLDER"])
    orphan = folder / "orfano.png"
    orphan.write_bytes(PNG)

    removed = cleanup_orphans()

    assert removed == ["orfano.png"]
    assert len(stored_paths(app)) == 1
