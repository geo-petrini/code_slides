from app.extensions import db
from app.models import Deck, User


def login(client, email="a@example.com", password="password-a"):
    return client.post(
        "/auth/login", data={"email": email, "password": password}
    )


def test_registrazione_crea_autore_e_accede(client):
    response = client.post(
        "/auth/register",
        data={
            "email": "Nuovo@Example.com",
            "password": "password-nuova",
            "confirm": "password-nuova",
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/studio/")

    user = User.query.filter_by(email="nuovo@example.com").one()
    assert user.role == "author"
    assert user.is_active
    assert user.display_name == ""
    assert user.check_password("password-nuova")
    assert client.get("/studio/").status_code == 200


def test_registrazione_rifiuta_email_duplicata(client, author_a):
    response = client.post(
        "/auth/register",
        data={
            "email": "A@EXAMPLE.COM",
            "password": "password-nuova",
            "confirm": "password-nuova",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Esiste gi" in response.data
    assert User.query.count() == 1


def test_registrazione_rifiuta_password_corta_e_non_coincidente(client):
    response = client.post(
        "/auth/register",
        data={"email": "x@example.com", "password": "breve", "confirm": "altra"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"almeno 8 caratteri" in response.data
    assert b"non coincidono" in response.data
    assert User.query.count() == 0


def test_utente_sospeso_non_accede_e_perde_la_sessione(client, author_a):
    author_a.active = False
    db.session.commit()

    response = client.post(
        "/auth/login",
        data={"email": "a@example.com", "password": "password-a"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Account non disponibile" in response.data
    assert client.get("/studio/").status_code == 302

    author_a.active = True
    db.session.commit()
    login(client)
    assert client.get("/studio/").status_code == 200

    author_a.active = False
    db.session.commit()
    assert client.get("/studio/").status_code == 302


def test_admin_richiede_ruolo_admin(client, author_a, admin_user):
    assert client.get("/admin/").status_code == 302
    login(client)
    assert client.get("/admin/").status_code == 403

    client.post("/auth/logout")
    login(client, "admin@example.com", "password-admin")
    page = client.get("/admin/")
    assert page.status_code == 200
    assert b"Gestione utenti" in page.data


def test_admin_cerca_utenti(client, author_a, admin_user):
    login(client, "admin@example.com", "password-admin")
    def table(page):
        return page.split("<tbody>", 1)[1].split("</tbody>", 1)[0]

    page = client.get("/admin/?q=a@example").get_data(as_text=True)
    assert "a@example.com" in table(page)
    assert "admin@example.com" not in table(page)

    page = client.get("/admin/?q=nessuno").get_data(as_text=True)
    assert "Gestione utenti" in page
    assert "a@example.com" not in table(page)


def test_admin_sospende_e_riattiva(client, author_a, admin_user):
    login(client, "admin@example.com", "password-admin")
    assert client.post(f"/admin/users/{author_a.id}/suspend").status_code == 302
    assert not author_a.is_active
    assert client.post(f"/admin/users/{author_a.id}/activate").status_code == 302
    assert author_a.is_active


def test_admin_promuove_e_retrocede(client, author_a, admin_user):
    login(client, "admin@example.com", "password-admin")
    response = client.post(
        f"/admin/users/{author_a.id}/role", data={"role": "admin"}
    )
    assert response.status_code == 302
    assert author_a.role == "admin"

    response = client.post(
        f"/admin/users/{author_a.id}/role", data={"role": "author"}
    )
    assert response.status_code == 302
    assert author_a.role == "author"


def test_admin_non_puo_toccare_se_stesso_nel_proprio_account(
    client, author_a, admin_user
):
    login(client, "admin@example.com", "password-admin")
    for path in ("suspend", "delete", "role"):
        data = {"role": "author"} if path == "role" else {}
        response = client.post(
            f"/admin/users/{admin_user.id}/{path}", data=data
        )
        assert response.status_code == 302
    assert admin_user.is_active
    assert admin_user.role == "admin"
    assert db.session.get(User, admin_user.id) is not None


def test_admin_non_puo_rimuovere_lultimo_admin(client, author_a, admin_user):
    login(client, "admin@example.com", "password-admin")
    response = client.post(
        f"/admin/users/{admin_user.id}/role", data={"role": "author"}
    )
    assert response.status_code == 302
    assert admin_user.role == "admin"
    assert client.get(f"/admin/users/{admin_user.id}/delete").status_code == 302


def test_admin_elimina_utente_con_i_suoi_deck(client, author_a, admin_user):
    deck = Deck(owner_id=author_a.id, title="Deck da eliminare", slug="da-eliminare")
    db.session.add(deck)
    db.session.commit()
    deck_id = deck.id
    user_id = author_a.id

    login(client, "admin@example.com", "password-admin")
    confirm = client.get(f"/admin/users/{user_id}/delete")
    assert confirm.status_code == 200
    assert b"Deck da eliminare" not in confirm.data  # il titolo non serve nella conferma
    assert b"1 deck" in confirm.data

    assert client.post(f"/admin/users/{user_id}/delete").status_code == 302
    assert db.session.get(User, user_id) is None
    assert db.session.get(Deck, deck_id) is None


def test_profilo_modificabile_e_pubblico_senza_email(client, author_a, deck_of_a):
    deck_of_a.status = "published"
    db.session.commit()

    login(client)
    response = client.post(
        "/studio/profile/edit",
        data={"display_name": "Ada Lovelace", "bio": "Prima programmatrice."},
    )
    assert response.status_code == 302

    own = client.get("/studio/profile").get_data(as_text=True)
    assert "Ada Lovelace" in own
    assert "Prima programmatrice." in own

    client.post("/auth/logout")
    public = client.get(f"/u/{author_a.id}").get_data(as_text=True)
    assert "Ada Lovelace" in public
    assert "Deck di A" in public
    assert "a@example.com" not in public


def test_profilo_pubblico_esclude_utenti_sospesi(client, author_a):
    author_a.active = False
    db.session.commit()
    assert client.get(f"/u/{author_a.id}").status_code == 404


def test_csrf_su_registrazione_senza_token(csrf_client):
    response = csrf_client.post(
        "/auth/register",
        data={"email": "csrf@example.com", "password": "password-x", "confirm": "password-x"},
    )
    assert response.status_code == 400


def test_cli_create_admin_e_set_role(app, monkeypatch):
    runner = app.test_cli_runner()
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "password-admin")

    result = runner.invoke(args=["create-admin"])
    assert result.exit_code == 0, result.output
    assert User.query.filter_by(email="admin@example.com", role="admin").count() == 1

    result = runner.invoke(args=["set-role", "admin@example.com", "author"])
    assert result.exit_code != 0
    assert "ultimo admin" in result.output

    author = User(email="autore@example.com", role="author")
    author.set_password("password")
    db.session.add(author)
    db.session.commit()

    result = runner.invoke(args=["set-role", "autore@example.com", "admin"])
    assert result.exit_code == 0, result.output
    assert User.query.filter_by(email="autore@example.com").one().role == "admin"
