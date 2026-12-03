def test_healthz_is_public(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_security_headers_are_set_on_every_response(client):
    for path in ("/healthz", "/notes", "/does-not-exist"):
        headers = client.get(path).headers
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Cache-Control"] == "no-store"
        assert headers["Referrer-Policy"] == "no-referrer"
        assert "default-src 'none'" in headers["Content-Security-Policy"]
        assert "max-age=" in headers["Strict-Transport-Security"]


def test_errors_are_json_and_do_not_leak_internals(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.get_json() == {"error": "Not Found"}

    response = client.patch("/notes")
    assert response.status_code == 405
    assert "Traceback" not in response.get_data(as_text=True)
