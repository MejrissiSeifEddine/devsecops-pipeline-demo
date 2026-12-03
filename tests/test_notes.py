def _create(client, headers, title="shopping", body="milk"):
    response = client.post("/notes", json={"title": title, "body": body}, headers=headers)
    assert response.status_code == 201
    return response.get_json()


def test_crud_happy_path(client, alice):
    note = _create(client, alice)
    assert note["title"] == "shopping"

    assert client.get(f"/notes/{note['id']}", headers=alice).get_json() == note
    assert client.get("/notes", headers=alice).get_json() == [note]

    updated = client.put(
        f"/notes/{note['id']}", json={"title": "todo", "body": "eggs"}, headers=alice
    )
    assert updated.status_code == 200
    assert updated.get_json()["body"] == "eggs"

    assert client.delete(f"/notes/{note['id']}", headers=alice).status_code == 204
    assert client.get(f"/notes/{note['id']}", headers=alice).status_code == 404


def test_create_note_validates_input(client, alice):
    for payload in (
        {},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
        {"title": "ok", "body": "x" * 10_001},
        {"title": 42},
        ["not", "an", "object"],
    ):
        response = client.post("/notes", json=payload, headers=alice)
        assert response.status_code == 400, payload


def test_sql_metacharacters_are_stored_as_plain_text(client, alice):
    payload = "'); DROP TABLE notes; --"
    note = _create(client, alice, title=payload, body=payload)
    assert client.get(f"/notes/{note['id']}", headers=alice).get_json()["title"] == payload
    assert len(client.get("/notes", headers=alice).get_json()) == 1


# --- Ownership (IDOR) tests: bob must never reach alice's note -------------


def test_user_cannot_read_another_users_note(client, alice, bob):
    note = _create(client, alice)
    assert client.get(f"/notes/{note['id']}", headers=bob).status_code == 404


def test_user_cannot_list_another_users_notes(client, alice, bob):
    _create(client, alice)
    assert client.get("/notes", headers=bob).get_json() == []


def test_user_cannot_update_another_users_note(client, alice, bob):
    note = _create(client, alice)
    response = client.put(
        f"/notes/{note['id']}", json={"title": "hacked", "body": "hacked"}, headers=bob
    )
    assert response.status_code == 404
    assert client.get(f"/notes/{note['id']}", headers=alice).get_json() == note


def test_user_cannot_delete_another_users_note(client, alice, bob):
    note = _create(client, alice)
    assert client.delete(f"/notes/{note['id']}", headers=bob).status_code == 404
    assert client.get(f"/notes/{note['id']}", headers=alice).status_code == 200


def test_owner_id_in_request_body_is_ignored(client, alice, bob):
    """Mass-assignment check: the owner always comes from the token."""
    response = client.post(
        "/notes", json={"title": "mine", "body": "", "owner_id": 1}, headers=bob
    )
    assert response.status_code == 201
    assert client.get("/notes", headers=alice).get_json() == []


def test_foreign_and_missing_notes_are_indistinguishable(client, alice, bob):
    note = _create(client, alice)
    foreign = client.get(f"/notes/{note['id']}", headers=bob)
    missing = client.get("/notes/999999", headers=bob)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.get_json() == missing.get_json()
