def test_autore_non_vede_deck_altrui(client, author_a, deck_of_a, author_b, deck_of_b):
    client.post("/auth/login", data={"email": "b@example.com", "password": "password-b"})

    assert client.get(f"/studio/decks/{deck_of_b.id}").status_code == 200
    assert client.get(f"/studio/decks/{deck_of_a.id}").status_code == 404


def test_elenco_mostra_solo_i_propri_deck(client, deck_of_a, deck_of_b):
    client.post("/auth/login", data={"email": "b@example.com", "password": "password-b"})

    page = client.get("/studio/")
    assert page.status_code == 200
    assert b"Deck di B" in page.data
    assert b"Deck di A" not in page.data
