def test_disallowed_host_is_rejected(client):
    response = client.get("/", headers={"Host": "evil.example"})
    assert response.status_code == 400


def test_dns_rebind_style_host_rejected_on_api(client):
    response = client.get("/api/status", headers={"Host": "evil.example:8356"})
    assert response.status_code == 400


def test_host_check_is_case_insensitive(client):
    response = client.get("/api/status", headers={"Host": "LOCALHOST:8356"})
    assert response.status_code == 200


def test_state_change_without_custom_header_is_rejected(client):
    response = client.post("/api/jobs")
    assert response.status_code == 403


def test_state_change_with_foreign_origin_is_rejected(client):
    response = client.post(
        "/api/jobs",
        headers={"X-SongHub": "1", "Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_state_change_with_own_origin_passes_middleware(client):
    response = client.post(
        "/api/jobs",
        headers={"X-SongHub": "1", "Origin": "http://127.0.0.1:8356"},
    )
    assert response.status_code != 403


def test_read_request_with_foreign_origin_is_allowed(client):
    response = client.get("/api/status", headers={"Origin": "https://evil.example"})
    assert response.status_code == 200


def test_cors_preflight_is_never_approved(client):
    response = client.options(
        "/api/jobs",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-SongHub",
        },
    )
    assert "access-control-allow-origin" not in response.headers
