import re
from pathlib import Path

from app.extensions import db

from test_assets import PDF, PNG, upload
from test_studio import login, new_slide


def publish(deck):
    deck.status = "published"
    db.session.commit()


def test_home_descrive_il_prodotto_senza_call_to_registrazione(client):
    page = client.get("/")
    assert page.status_code == 200

    html = page.get_data(as_text=True)
    main = html.split("<main", 1)[1]
    assert "bootstrap-icons@1.13.2/font/bootstrap-icons.min.css" in html
    for text in (
        "Slide di codice che si trasformano",
        "Code Slides trasforma",
        "lezione interattiva",
        "Cosa puoi fare",
        "Prepara la spiegazione",
        "Lascia guidare chi guarda",
        "Come funziona",
        "Pensato per l'apprendimento",
        "Per chi insegna",
        "Per chi impara",
        "Magic Move",
        "ufficiale=False",
        "Sfoglia i deck",
        "tasti, frecce o swipe, al ritmo che vuoi tu",
        "Crea il deck",
        "Aggiungi le slide",
        "Pubblica e condividi",
        "→",
    ):
        assert text in main

    for removed in (
        "Registrati",
        "non solo cambiano",
        "lezione di esempio",
        "autoplay",
        "Lo slug stabile",
    ):
        assert removed not in main

    assert 'href="/play/"' in main
    for name in (
        "bi-file-earmark-text home-step-icon",
        "bi-play-circle-fill home-step-icon",
        "bi-link-45deg home-step-icon",
    ):
        assert f'class="bi {name}"' in main, name

    root = Path(__file__).resolve().parents[1]
    css = (root / "app" / "static" / "app.css").read_text(encoding="utf-8")
    assert ".home-code .home-add" in css
    assert ".home-code .home-remove" in css


def test_gallery_mostra_solo_deck_pubblicati(client, deck_of_a, deck_of_b):
    publish(deck_of_a)

    page = client.get("/play/")

    assert page.status_code == 200
    assert b"Deck di A" in page.data
    assert b'href="/play/deck-di-a"' in page.data
    assert b"Deck di B" not in page.data
    assert b"deck-di-b" not in page.data


def test_player_pubblico_contiene_payload_e_import_map(client, deck_of_a):
    publish(deck_of_a)
    login(client)
    first = new_slide(client, deck_of_a.id, language="javascript")
    client.patch(
        f"/studio/slides/{first['id']}",
        json={
            "title": "Prima slide",
            "code": "const x = 1;",
            "comment": "**nota**",
        },
    )
    slide = new_slide(client, deck_of_a.id)
    client.patch(f"/studio/slides/{slide['id']}", json={"code": "print('ciao')"})
    upload(client, slide["id"], PNG, "shot.png", "image/png")
    client.post("/auth/logout")

    page = client.get("/play/deck-di-a")

    assert page.status_code == 200
    assert b'id="slides-data"' in page.data
    assert b'id="player-code"' in page.data
    assert b'player.js' in page.data
    assert b"shiki@4.6.0" in page.data
    assert b"const x = 1;" in page.data
    assert b"/play/assets/" in page.data
    assert b"/studio/assets/" not in page.data


def test_player_usa_slider_per_saltare_alle_slide(client, deck_of_a):
    publish(deck_of_a)
    login(client)
    for _ in range(3):
        new_slide(client, deck_of_a.id)
    client.post("/auth/logout")

    page = client.get("/play/deck-di-a")
    html = page.get_data(as_text=True)
    slider = re.search(r'<input[^>]*id="player-slide-slider"[^>]*>', html)

    assert page.status_code == 200
    assert slider is not None
    assert 'type="range"' in slider.group(0)
    assert 'min="1"' in slider.group(0)
    assert 'max="3"' in slider.group(0)
    assert 'step="1"' in slider.group(0)
    assert 'aria-label="Vai alla slide"' in slider.group(0)
    assert "disabled" not in slider.group(0)
    assert "player-progress-bar" not in html
    assert 'id="player-counter" class="small text-nowrap flex-shrink-0"' in html

    root = Path(__file__).resolve().parents[1]
    code = (root / "app" / "static" / "player.js").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "player.css").read_text(encoding="utf-8")
    assert 'slideSlider.addEventListener("input"' in code
    assert "showSlide(target, false)" in code
    assert "event.target === slideSlider" in code
    assert '"--range-fill"' in code
    assert "progressBar" not in code
    assert "#player-slide-slider::-webkit-slider-runnable-track" in css
    assert "#player-slide-slider::-moz-range-progress" in css
    assert "min-width: 0" in css


def test_player_senza_slide_disabilita_lo_slider(client, deck_of_a):
    publish(deck_of_a)

    html = client.get("/play/deck-di-a").get_data(as_text=True)
    slider = re.search(r'<input[^>]*id="player-slide-slider"[^>]*>', html)

    assert slider is not None
    assert 'max="1"' in slider.group(0)
    assert "disabled" in slider.group(0)


def test_player_ha_capitoli_filtrabili_e_pannello_agganciabile(client, deck_of_a):
    publish(deck_of_a)

    html = client.get("/play/deck-di-a").get_data(as_text=True)
    for marker in (
        'id="chapters-tab"',
        'aria-controls="chapters-panel"',
        'aria-expanded="false"',
        'id="chapters-backdrop"',
        'id="chapters-panel"',
        'id="chapters-pin"',
        '<i class="bi bi-pin" aria-hidden="true"></i>',
        '<i class="bi bi-x-lg" aria-hidden="true"></i>',
        'id="chapters-filter"',
        'aria-label="Cerca un capitolo"',
        'id="chapters-list"',
    ):
        assert marker in html

    root = Path(__file__).resolve().parents[1]
    code = (root / "app" / "static" / "player.js").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "player.css").read_text(encoding="utf-8")
    assert 'chaptersStorageKey = "code-slides-chapters"' in code
    assert "function renderChapters()" in code
    assert "chaptersFilter.addEventListener(\"input\", renderChapters)" in code
    assert 'chaptersList.addEventListener("click"' in code
    assert "showSlide(Number(link.dataset.index), false)" in code
    assert 'setAttribute("aria-current", "true")' in code
    assert 'event.key === "Escape"' in code
    assert (
        'chaptersPinIcon.className = pinned ? "bi bi-pin-angle-fill" : "bi bi-pin";'
    ) in code
    for glyph in ("📌", "📍", "📄"):
        assert glyph not in code, glyph
    assert ".chapters-panel {" in css
    assert ".chapters-tab {" in css
    assert "body.chapters-pinned .player" in css


def test_player_bozza_e_404_per_visitatori_e_altri_autori(
    client, deck_of_a, author_b
):
    assert client.get("/play/deck-di-a").status_code == 404

    login(client, "b@example.com", "password-b")
    assert client.get("/play/deck-di-a").status_code == 404

    client.post("/auth/logout")
    login(client)
    assert client.get("/play/deck-di-a").status_code == 200


def test_asset_pubblico_servito_ai_visitatori_solo_fino_al_unpublish(
    client, app, deck_of_a
):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    response = upload(client, slide["id"], PNG, "shot.png", "image/png")
    asset = response.get_json()["asset"]
    assert asset["url"].startswith("/studio/assets/")

    public_url = f"/play/assets/{asset['id']}"
    assert client.get(public_url).status_code == 200  # autore vede la propria bozza
    client.post("/auth/logout")
    assert client.get(public_url).status_code == 404

    publish(deck_of_a)
    public_page = client.get(public_url)
    assert public_page.status_code == 200
    assert public_page.data == PNG
    assert public_page.headers["Cache-Control"] == "private, no-store"

    login(client)
    response = client.post(
        f"/studio/decks/{deck_of_a.id}/status", data={"status": "draft"}
    )
    assert response.status_code == 302
    client.post("/auth/logout")
    assert client.get(public_url).status_code == 404


def test_allegato_generico_pubblico_scaricabile(client, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)
    asset = upload(
        client, slide["id"], PDF, "manuale.pdf", "application/pdf"
    ).get_json()["asset"]
    publish(deck_of_a)
    client.post("/auth/logout")

    page = client.get(f"/play/assets/{asset['id']}")

    assert page.status_code == 200
    assert page.data == PDF
    assert "attachment" in page.headers["Content-Disposition"]
    assert page.headers["X-Content-Type-Options"] == "nosniff"


def test_publish_e_unpublish_preservano_slug_e_sono_protetti(client, deck_of_a):
    client.post("/auth/login", data={"email": "a@example.com", "password": "password-a"})
    url = f"/studio/decks/{deck_of_a.id}/status"

    assert client.post(url, data={"status": "published"}).status_code == 302
    db.session.refresh(deck_of_a)
    assert deck_of_a.status == "published"
    assert deck_of_a.slug == "deck-di-a"

    assert client.post(url, data={"status": "bozza"}).status_code == 302
    db.session.refresh(deck_of_a)
    assert deck_of_a.status == "published"

    assert client.post(url, data={"status": "draft"}).status_code == 302
    db.session.refresh(deck_of_a)
    assert deck_of_a.status == "draft"

    client.post("/auth/logout")
    anonymous = client.post(url, data={"status": "published"})
    assert anonymous.status_code == 302
    assert "/auth/login" in anonymous.headers["Location"]


def test_csrf_su_publish(csrf_client):
    response = csrf_client.post("/studio/decks/1/status", data={"status": "published"})
    assert response.status_code == 400


def test_studio_mostra_controllo_pubblicazione(client, deck_of_a):
    login(client)
    page = client.get(f"/studio/decks/{deck_of_a.id}")

    assert page.status_code == 200
    assert f'action="/studio/decks/{deck_of_a.id}/status"'.encode() in page.data
    assert b'name="status" value="published"' in page.data
    assert b"Pubblica" in page.data

    publish(deck_of_a)
    page = client.get("/studio/")
    assert b'name="status" value="draft"' in page.data
    assert b'href="/play/deck-di-a"' in page.data


def test_player_non_ha_replay_automatico():
    source = Path(__file__).resolve().parents[1] / "app" / "static" / "player.js"
    code = source.read_text(encoding="utf-8")
    assert "setInterval" not in code
    assert "setTimeout" not in code


def test_player_prenota_altezza_del_codice_prima_dell_animazione():
    root = Path(__file__).resolve().parents[1]
    code = (root / "app" / "static" / "player.js").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "player.css").read_text(encoding="utf-8")

    assert "player-code-measure" in code
    assert ".player-code-measure {" in css
    assert code.index("reserveCodeHeight(to, animate)") < code.index("renderer.render(synced.to)")
    assert "Math.max(currentHeight, targetHeight)" in code
    assert 'codeEl.style.removeProperty("height")' in code
