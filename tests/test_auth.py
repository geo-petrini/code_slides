def test_login_con_credenziali_valide(client, author_a):
    response = client.post(
        "/auth/login", data={"email": "a@example.com", "password": "password-a"}
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/studio/")

    page = client.get("/studio/")
    assert page.status_code == 200
    assert b"a@example.com" in page.data


def test_login_con_password_sbagliata(client, author_a):
    response = client.post(
        "/auth/login",
        data={"email": "a@example.com", "password": "sbagliata"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Email o password non validi" in response.data


def test_area_studio_richiede_login(client):
    response = client.get("/studio/")
    assert response.status_code == 302
    assert "/auth/login?next=" in response.headers["Location"]


def test_logout_requires_post(client, author_a):
    client.post("/auth/login", data={"email": "a@example.com", "password": "password-a"})
    assert client.get("/auth/logout").status_code == 405
    client.post("/auth/logout")
    assert client.get("/studio/").status_code == 302


def test_next_esterno_viene_ignorato(client, author_a):
    for next_url in ("https://evil.example", "//evil.example"):
        response = client.post(
            f"/auth/login?next={next_url}",
            data={"email": "a@example.com", "password": "password-a"},
        )
        assert response.headers["Location"].endswith("/studio/")
        client.post("/auth/logout")


def test_csrf_su_post_senza_token(csrf_client):
    response = csrf_client.post(
        "/auth/login", data={"email": "a@example.com", "password": "password-a"}
    )
    assert response.status_code == 400
