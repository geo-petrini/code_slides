from pathlib import Path

from app.extensions import db
from app.models import Deck, Slide


def login(client, email="a@example.com", password="password-a"):
    return client.post(
        "/auth/login", data={"email": email, "password": password}
    )


def new_slide(client, deck_id, **fields):
    response = client.post(f"/studio/decks/{deck_id}/slides", json=fields)
    assert response.status_code == 201
    return response.get_json()


def test_crea_deck_con_slug_univoco(client, author_a):
    login(client)
    for _ in range(2):
        assert client.post("/studio/decks", data={"title": "Il mio deck"}).status_code == 302

    decks = Deck.query.filter_by(owner_id=author_a.id).order_by(Deck.id).all()
    assert [deck.slug for deck in decks] == ["il-mio-deck", "il-mio-deck-2"]
    assert all(deck.status == "draft" for deck in decks)
    assert all(deck.theme == "github-dark" for deck in decks)


def test_indice_con_form_e_solo_deck_propri(client, deck_of_a):
    login(client)
    page = client.get("/studio/")

    assert page.status_code == 200
    assert b'action="/studio/decks"' in page.data
    assert b"Deck di A" in page.data


def test_editor_a_tre_zone_con_moduli_pinnati(client, deck_of_a):
    login(client)
    db.session.add(
        Slide(deck_id=deck_of_a.id, position=1, title="Prima", code="print(1)")
    )
    db.session.commit()

    page = client.get(f"/studio/decks/{deck_of_a.id}")

    assert page.status_code == 200
    assert b'id="slide-list"' in page.data
    assert b'id="code-editor"' in page.data
    assert b'id="slide-language-field"' in page.data
    assert b"https://esm.sh/shiki@4.6.0" in page.data
    assert b"https://esm.sh/codemirror@6.0.2" in page.data
    assert b"https://esm.sh/@shikijs/magic-move@4.6.0/core" in page.data
    assert b"https://esm.sh/@shikijs/magic-move@4.6.0/renderer" in page.data
    assert b"https://esm.sh/marked@18.2.1" in page.data
    assert b"https://esm.sh/dompurify@3.5.0" in page.data


def test_editor_m3_con_tema_anteprima_e_allegati(client, deck_of_a):
    login(client)
    deck_of_a.theme = "github-light"
    db.session.commit()

    page = client.get(f"/studio/decks/{deck_of_a.id}")

    assert page.status_code == 200
    assert b'data-theme="github-light"' in page.data
    for field in (
        "deck-title-field", "deck-description-field", "deck-save-status",
        "preview-code", "preview-loop", "deck-theme-field",
        "comment-preview", "asset-upload-field", "asset-list",
        "asset-count", "preview-assets", "image-modal",
    ):
        assert f'id="{field}"'.encode() in page.data, field
    assert b'class="preview-code shiki-magic-move-container"' in page.data
    assert b'data-max-assets="10"' in page.data
    assert b'id="asset-upload-field" multiple' in page.data
    assert b'id="save-status"' not in page.data
    assert page.data.index(b'id="preview-code"') < page.data.index(b'id="comment-preview"')
    assert page.data.count(b'class="splitter splitter-x"') == 3
    assert b'class="splitter splitter-y"' in page.data
    for kind in ("thumb", "comment", "assets", "preview"):
        assert f'data-resize="{kind}"'.encode() in page.data
    assert b'<option value="github-light">' in page.data
    assert b'<option value="github-dark">' in page.data


def test_editor_usa_tutta_l_altezza_con_bootstrap():
    root = Path(__file__).resolve().parents[1]
    css = (root / "app" / "static" / "editor.css").read_text(encoding="utf-8")
    base = (root / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    template = (root / "app" / "templates" / "studio" / "deck.html").read_text(
        encoding="utf-8"
    )

    assert "bootstrap@5.3.3" in base
    assert "{% block body_class %}editor-page{% endblock %}" in template
    assert "{% block main_class %}container-fluid p-0 d-flex flex-column" in template
    assert 'class="editor d-flex flex-column flex-grow-1 min-h-0"' in template
    assert ".editor-page { display: flex; flex-direction: column; height: 100vh; overflow: hidden; }" in css
    assert ".editor-page > main { flex: 1 1 auto; min-height: 0; }" in css
    assert ".editor-row, .details-row { flex-direction: row; }" in css
    assert "flex-row" not in template
    assert "@media (max-width: 999.98px)" in css
    assert "--comment-height: 8rem;" in css
    assert "calc(100vh - 11rem)" not in css
    assert ".code-editor .cm-editor { height: 100%; min-height: 100%; font-size: .9rem; }" in css
    assert ".preview-code { height: auto !important; }" in css
    assert "overflow: visible;" in css  # mobile: una sola scrollbar di pagina


def test_anteprima_usa_un_unico_scroll():
    root = Path(__file__).resolve().parents[1]
    css = (root / "app" / "static" / "editor.css").read_text(encoding="utf-8")
    template = (root / "app" / "templates" / "studio" / "deck.html").read_text(
        encoding="utf-8"
    )

    assert 'class="preview-pane d-flex flex-column border rounded overflow-y-auto"' in template
    assert 'class="comment-preview small p-2 border-top"' in template
    assert 'class="preview-assets"' in template
    assert "comment-preview small p-2 border-top overflow-auto" not in template
    assert "preview-assets overflow-auto" not in template

    assert ".preview-pane { width: var(--preview-width); flex: 0 0 auto; overflow-x: hidden; }" in css
    assert ".preview-code {\n  flex: 0 0 auto;\n  min-height: 0;\n  overflow: visible;" in css
    assert ".preview-pane .comment-preview { flex: 0 0 auto; }" in css
    assert ".preview-assets { flex: 0 0 auto; }" in css
    assert ".preview-pane > :is(.pane-header, .theme-control) {" in css
    assert ".preview-pane > .pane-header { top: 0; }" in css
    assert ".preview-pane > .theme-control { bottom: 0; }" in css
    assert "max-height: 35%" not in css
    assert "max-height: 45%" not in css
    assert ".preview-pane { overflow: visible !important; }" in css
    assert ".preview-pane > :is(.pane-header, .theme-control) { position: static; }" in css


def test_commenti_markdown_renderizzano_tabelle():
    root = Path(__file__).resolve().parents[1]
    css = (root / "app" / "static" / "app.css").read_text(encoding="utf-8")

    for filename in ("editor.js", "player.js"):
        js = (root / "app" / "static" / filename).read_text(encoding="utf-8")
        assert '"table", "thead", "tbody", "tr", "th", "td",' in js, filename

    assert ".comment-preview table {" in css
    assert ".comment-preview :is(th, td) {" in css
    assert ".comment-preview th { background: var(--bs-tertiary-bg); font-weight: 600; }" in css


def test_icone_usano_bootstrap_icon_font():
    root = Path(__file__).resolve().parents[1]
    base = (root / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    template = (root / "app" / "templates" / "studio" / "deck.html").read_text(
        encoding="utf-8"
    )
    editor = (root / "app" / "static" / "editor.js").read_text(encoding="utf-8")

    assert "bootstrap-icons@1.13.2/font/bootstrap-icons.min.css" in base
    assert 'class="bi bi-person"' in base

    for cls in (
        "bi-grip-vertical",
        "bi-paperclip",
        "bi-chat-left-text",
        "bi-copy",
        "bi-x-lg",
        "bi-info-circle",
    ):
        assert cls in template, cls
    assert "function biIcon(name)" in editor
    for name in (
        "grip-vertical",
        "paperclip",
        "chat-left-text",
        "copy",
        "x-lg",
        "file-earmark-text",
    ):
        assert f'biIcon("{name}")' in editor, name
    assert (
        'const iconName = display === "image" ? "image" '
        ': display === "audio" ? "music-note-beamed" : "file-earmark-text";'
    ) in editor

    for glyph in ("📎", "💬", "⧉", "✕", "ⓘ", "⋮⋮", "🖼", "🎵", "📄"):
        assert glyph not in template, glyph
        assert glyph not in editor, glyph


def test_tema_ui_bootswatch_con_selettore_persistente():
    root = Path(__file__).resolve().parents[1]
    base = (root / "app" / "templates" / "base.html").read_text(encoding="utf-8")

    for theme in ("slate", "solar"):
        assert f'bootswatch@5.3.3/dist/{theme}/bootstrap.min.css' in base
        assert f'data-ui-theme="{theme}"' in base
    assert 'id="ui-theme-select"' in base
    for value in ("default", "slate", "solar"):
        assert f'<option value="{value}">' in base
    assert 'const valid = ["default", "slate", "solar"];' in base
    assert "if (theme && !valid.includes(theme)) write(selected);" in base
    assert "darkly" not in base
    assert 'localStorage.getItem("code-slides-ui-theme")' in base
    assert 'link.disabled = link.dataset.uiTheme !== selected' in base


def test_lista_slide_e_bottoni_usano_bootstrap():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "editor.js").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "editor.css").read_text(encoding="utf-8")
    template = (root / "app" / "templates" / "studio" / "deck.html").read_text(
        encoding="utf-8"
    )

    assert 'class="slide-select btn btn-sm btn-link' in js
    assert 'class="slide-duplicate btn btn-sm btn-outline-secondary border-0 p-1"' in js
    assert 'class="slide-delete btn btn-sm btn-outline-danger border-0 p-1"' in js
    assert 'class="asset-remove btn btn-sm btn-outline-danger border-0 p-1"' in js
    assert 'class="slide-select btn btn-sm btn-link' in template
    assert ".slide-item.is-active {" in css
    assert "var(--bs-border-color)" in css


def test_splitter_allegati_ridimensiona_larghezza():
    js = (
        Path(__file__).resolve().parents[1] / "app" / "static" / "editor.js"
    ).read_text(encoding="utf-8")

    assert 'assets: document.querySelector(".slide-attachments")' in js
    assert 'assets: { property: "--assets-width"' in js
    assert 'splitter: { property: "--comment-height"' not in js
    assert "for (const splitter of document.querySelectorAll(\".splitter\"))" in js


def test_replay_anteprima_solo_se_loop_attivo():
    js = (
        Path(__file__).resolve().parents[1] / "app" / "static" / "editor.js"
    ).read_text(encoding="utf-8")

    assert "function scheduleReplay()" in js
    assert "if (loopToggle.checked) previewTimer = setTimeout(startReplay, 1000);" in js
    # Il timer non può essere avviato in modo incondizionato: una sola sorgente.
    assert js.count("setTimeout(startReplay") == 1
    assert "previewTimer = setTimeout(startReplay, 1000);" not in js.replace(
        "if (loopToggle.checked) previewTimer = setTimeout(startReplay, 1000);", ""
    )


def test_anteprima_prenota_altezza_del_codice_prima_dell_animazione():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "editor.js").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "editor.css").read_text(encoding="utf-8")

    assert "preview-code-measure" in js
    assert ".preview-code-measure {" in css
    assert js.index("reservePreviewHeight(from, to, animate)") < js.index(
        "renderer.render(synced.to)"
    )
    assert "Math.max(previewCodeEl.getBoundingClientRect().height, measure(from), targetHeight)" in js
    assert 'previewCodeEl.style.removeProperty("height")' in js


def test_aggiunta_e_autosave_slide(client, deck_of_a):
    login(client)
    slide = new_slide(client, deck_of_a.id)

    response = client.patch(
        f"/studio/slides/{slide['id']}",
        json={
            "title": "Calcolo",
            "code": "def somma(a, b):\n    return a + b\n",
            "language": "python",
            "comment": "Somma due numeri",
        },
    )
    assert response.status_code == 200

    saved = db.session.get(Slide, slide["id"])
    assert saved.title == "Calcolo"
    assert saved.code == "def somma(a, b):\n    return a + b\n"
    assert saved.language == "python"
    assert saved.comment == "Somma due numeri"
    assert saved.position == 1


def test_duplica_slide_copia_campi_e_sposta_le_posizioni(client, deck_of_a):
    login(client)
    first = new_slide(client, deck_of_a.id)
    second = new_slide(client, deck_of_a.id)
    client.patch(
        f"/studio/slides/{first['id']}",
        json={"title": "Originale", "code": "x = 1", "language": "python", "comment": "nota"},
    )

    response = client.post(f"/studio/slides/{first['id']}/duplicate")
    assert response.status_code == 201
    payload = response.get_json()

    assert payload["new_id"] != first["id"]
    assert len(payload["slides"]) == 3
    copy = next(item for item in payload["slides"] if item["id"] == payload["new_id"])
    assert copy["position"] == 2
    assert copy["title"] == "Originale"
    assert copy["code"] == "x = 1"
    assert copy["language"] == "python"
    assert copy["comment"] == "nota"
    assert next(item for item in payload["slides"] if item["id"] == second["id"])["position"] == 3


def test_riordino_slide_persistente(client, deck_of_a):
    login(client)
    slides = [new_slide(client, deck_of_a.id) for _ in range(3)]
    ids = [slide["id"] for slide in slides]

    response = client.patch(
        f"/studio/decks/{deck_of_a.id}/slides/reorder",
        json={"ids": list(reversed(ids))},
    )
    assert response.status_code == 200

    deck = db.session.get(Deck, deck_of_a.id)
    assert [slide.id for slide in deck.slides] == list(reversed(ids))
    assert [slide.position for slide in deck.slides] == [1, 2, 3]


def test_cancellazione_slide_ricompone_le_posizioni(client, deck_of_a):
    login(client)
    slides = [new_slide(client, deck_of_a.id) for _ in range(3)]
    middle = slides[1]["id"]

    response = client.post(f"/studio/slides/{middle}/delete")
    assert response.status_code == 200

    assert db.session.get(Slide, middle) is None
    deck = db.session.get(Deck, deck_of_a.id)
    assert [slide.id for slide in deck.slides] == [slides[0]["id"], slides[2]["id"]]
    assert [slide.position for slide in deck.slides] == [1, 2]


def test_patch_deck_non_cambia_slug(client, deck_of_a):
    login(client)
    slug_before = deck_of_a.slug

    response = client.patch(
        f"/studio/decks/{deck_of_a.id}",
        json={"title": "Nuovo titolo", "description": "Nuova descrizione"},
    )
    assert response.status_code == 200
    assert response.get_json()["slug"] == slug_before

    deck = db.session.get(Deck, deck_of_a.id)
    assert deck.title == "Nuovo titolo"
    assert deck.description == "Nuova descrizione"
    assert deck.slug == slug_before


def test_deck_di_dieci_slide_con_linguaggi_diversi(client, deck_of_a):
    login(client)
    languages = [
        "python", "javascript", "typescript", "html", "css",
        "sql", "java", "rust", "go", "yaml",
    ]
    for index, language in enumerate(languages, start=1):
        slide = new_slide(client, deck_of_a.id, language=language)
        assert client.patch(
            f"/studio/slides/{slide['id']}",
            json={"title": f"Slide {index}", "code": f"// step {index}\n"},
        ).status_code == 200

    page = client.get(f"/studio/decks/{deck_of_a.id}")
    assert page.status_code == 200
    for index, language in enumerate(languages, start=1):
        assert f"Slide {index}".encode() in page.data
        assert language.encode() in page.data

    deck = db.session.get(Deck, deck_of_a.id)
    assert len(deck.slides) == 10
    assert [slide.position for slide in deck.slides] == list(range(1, 11))
    assert [slide.language for slide in deck.slides] == languages


def test_ownership_su_tutti_gli_endpoint_slide(
    client, author_a, deck_of_a, author_b
):
    slide = Slide(deck_id=deck_of_a.id, position=1, code="segreto")
    db.session.add(slide)
    db.session.commit()

    login(client, "b@example.com", "password-b")
    endpoints = [
        ("PATCH", f"/studio/decks/{deck_of_a.id}", {"title": "furto"}),
        ("POST", f"/studio/decks/{deck_of_a.id}/slides", {}),
        ("PATCH", f"/studio/decks/{deck_of_a.id}/slides/reorder", {"ids": [slide.id]}),
        ("PATCH", f"/studio/slides/{slide.id}", {"code": "furto"}),
        ("POST", f"/studio/slides/{slide.id}/duplicate", None),
        ("POST", f"/studio/slides/{slide.id}/delete", None),
    ]
    for method, url, payload in endpoints:
        kwargs = {"json": payload} if payload is not None else {}
        assert client.open(url, method=method, **kwargs).status_code == 404, url

    assert client.get(f"/studio/decks/{deck_of_a.id}/slides").status_code == 404


def test_csrf_su_patch_senza_token(csrf_client):
    assert csrf_client.patch("/studio/slides/1", json={"code": "x"}).status_code == 400


def test_token_csrf_resta_valido_dopo_un_ora(csrf_client, monkeypatch):
    """Il token della pagina Studio non scade dopo un'ora di inattività."""
    import re
    import time

    from app.models import User

    user = User(email="a@example.com")
    user.set_password("password-a")
    db.session.add(user)
    db.session.commit()
    deck = Deck(owner_id=user.id, title="Deck", slug="deck")
    db.session.add(deck)
    db.session.commit()
    slide = Slide(deck_id=deck.id, position=1, code="print(1)")
    db.session.add(slide)
    db.session.commit()

    with csrf_client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True

    page = csrf_client.get(f"/studio/decks/{deck.id}")
    assert page.status_code == 200
    token = re.search(
        r'data-csrf-token="([^"]+)"', page.get_data(as_text=True)
    ).group(1)

    # Simula il salvataggio due ore dopo l'apertura della pagina: il token
    # firmato ha più di un'ora e con il limite predefinito verrebbe rifiutato.
    real_time = time.time
    with monkeypatch.context() as patch:
        patch.setattr(time, "time", lambda: real_time() + 7200)
        response = csrf_client.patch(
            f"/studio/slides/{slide.id}",
            json={"code": "print(2)"},
            headers={"X-CSRFToken": token},
        )
    assert response.status_code == 200
    assert response.get_json()["code"] == "print(2)"


def test_navbar_ordine_hamburger_e_dropdown_utente():
    root = Path(__file__).resolve().parents[1]
    base = (root / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "app.css").read_text(encoding="utf-8")

    assert 'class="navbar navbar-expand-lg' in base
    assert 'data-bs-target="#mainNavbar"' in base
    assert 'id="mainNavbar"' in base
    assert 'bootstrap.bundle.min.js' in base
    assert 'integrity="sha384-YvpcrYf0tY3lHB60NNkmXc5s9fDVZLESaAA55NDzOxhy9GkcIdslK1eN7N6jIeHz"' in base
    assert 'class="modal fade" id="ui-settings-modal"' in base
    assert 'data-bs-dismiss="modal" aria-label="Chiudi"' in base
    assert 'class="navbar-toggler ms-auto"' in base
    assert (
        '<a class="btn btn-sm btn-outline-primary" href="{{ url_for(\'auth.login\') }}">Accedi</a>'
        in base
    )
    assert (
        '<a class="btn btn-sm btn-outline-primary" href="{{ url_for(\'auth.register\') }}">Registrati</a>'
        in base
    )

    order = [
        base.index("navbar-brand brand-chip"),
        base.index('class="navbar-toggler ms-auto"'),
        base.index('id="mainNavbar"'),
        base.index(">Gallery</a>"),
        base.index(">Studio</a>"),
        base.index("{% block nav_extra %}"),
        base.index('id="ui-settings-button"'),
        base.index('id="userMenu"'),
        base.index("</nav>"),
        base.index("</main>"),
        base.index('id="ui-settings-modal"'),
        base.index('id="ui-theme-select"'),
    ]
    assert order == sorted(order)
    assert base.index('id="ui-theme-select"') > base.index('data-bs-dismiss="modal"')

    # Brand sempre fuori dal collapse; su desktop ingranaggio solo icona e
    # utente con email; nel menu collassato entrambi estesi con testo.
    collapse = base.split('id="mainNavbar"', 1)[1].split("</nav>", 1)[0]
    assert "navbar-brand" not in collapse
    assert '<span class="d-lg-none">Impostazioni UI</span>' in collapse
    assert '<span>{{ current_user.email }}</span>' in collapse
    assert "d-none d-lg-inline" not in base

    assert "url_for('studio.profile')" in base
    assert 'class="dropdown-item" href="{{ url_for(\'studio.profile\') }}">Profilo</a>' in base
    assert '<button type="submit" class="dropdown-item">Esci</button>' in base
    assert ".navbar-brand.brand-chip {" in css
    assert "background: #212529;" in css
    assert "color: #fff;" in css
    assert "@media (max-width: 991.98px)" in css
    assert ".navbar .navbar-brand.brand-chip { margin-right: 0; }" in css
    assert ".navbar #userMenu { width: 100%; }" in css
    assert ".navbar #userMenu > span {" in css
    assert ".navbar .nav-link {" in css
    assert "padding: .5rem .75rem;" in css
    assert "border: 0;" in css


def test_pagina_profilo_minima(client, author_a):
    assert client.get("/studio/profile").status_code == 302

    login(client)
    page = client.get("/studio/profile")
    assert page.status_code == 200
    assert b"Profilo" in page.data
    assert b"a@example.com" in page.data
    assert b"Torna ai deck" in page.data


def test_anteprima_nasconde_il_codice_se_la_slide_non_ne_ha(client, deck_of_a):
    import re

    login(client)
    slide = Slide(
        deck_id=deck_of_a.id,
        position=1,
        title="Introduzione",
        code="",
        comment="Solo commento",
    )
    db.session.add(slide)
    db.session.commit()

    page = client.get(f"/studio/decks/{deck_of_a.id}")
    preview = re.search(rb'<div id="preview-code"[^>]*>', page.data)
    assert preview is not None
    assert b" hidden" in preview.group(0)

    slide.code = "print(1)"
    db.session.commit()
    page = client.get(f"/studio/decks/{deck_of_a.id}")
    preview = re.search(rb'<div id="preview-code"[^>]*>', page.data)
    assert preview is not None
    assert b" hidden" not in preview.group(0)

    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "editor.js").read_text(encoding="utf-8")
    css = (root / "app" / "static" / "editor.css").read_text(encoding="utf-8")
    assert "function hasCode(snapshot)" in js
    assert "previewCodeEl.hidden = !hasCode(snapshot)" in js
    assert "if (!hasCode(to))" in js
    assert ".preview-code[hidden] { display: none !important; }" in css
