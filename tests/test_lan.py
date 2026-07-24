from fastapi.testclient import TestClient

from songhub.app import Config, create_app

HEADERS = {"X-SongHub": "1"}


def lan_client(config, password=None, hosts=()):
    config.lan_enabled = True
    config.lan_password = password
    config.allowed_hosts = config.allowed_hosts | frozenset(hosts)
    return TestClient(create_app(config), base_url="http://127.0.0.1")


def test_default_launch_has_no_lan_artifacts(client):
    status = client.get("/api/status").json()
    assert status["lan"] == {"enabled": False, "password_protected": False}
    assert client.get("/", follow_redirects=False).status_code == 200


def test_passwordless_lan_is_open_but_flagged_for_the_banner(config):
    with lan_client(config) as client:
        status = client.get("/api/status").json()
        assert status["lan"] == {"enabled": True, "password_protected": False}
        assert client.get("/", follow_redirects=False).status_code == 200


def test_password_mode_gates_everything_behind_login(config):
    with lan_client(config, password="secret123") as client:
        assert client.get("/", follow_redirects=False).status_code == 307
        assert client.get("/", follow_redirects=False).headers["location"] == "/login"
        assert client.get("/api/tracks").status_code == 401

        login_page = client.get("/login")
        assert login_page.status_code == 200
        assert "密碼" in login_page.text

        wrong = client.post("/api/login", json={"password": "nope"}, headers=HEADERS)
        assert wrong.status_code == 401

        ok = client.post("/api/login", json={"password": "secret123"}, headers=HEADERS)
        assert ok.status_code == 200
        set_cookie = ok.headers["set-cookie"]
        assert "HttpOnly" in set_cookie
        assert "SameSite=lax" in set_cookie or "samesite=lax" in set_cookie.lower()

        assert client.get("/", follow_redirects=False).status_code == 200
        assert client.get("/api/tracks").status_code == 200


def test_restart_invalidates_all_sessions(config):
    with lan_client(config, password="secret123") as client:
        ok = client.post("/api/login", json={"password": "secret123"}, headers=HEADERS)
        cookie = ok.cookies["songhub_session"]

    with TestClient(create_app(config), base_url="http://127.0.0.1") as restarted:
        restarted.cookies.set("songhub_session", cookie)
        assert restarted.get("/api/tracks").status_code == 401


def test_login_endpoint_refuses_when_not_needed(client):
    response = client.post("/api/login", json={"password": "x"}, headers=HEADERS)
    assert response.status_code == 400


def test_lan_host_allowlist_admits_the_lan_address_only_in_lan_mode(config):
    with lan_client(config, hosts={"192.168.1.50"}) as client:
        assert client.get("/api/status", headers={"Host": "192.168.1.50:8356"}).status_code == 200


def test_default_mode_rejects_lan_hosts(client):
    assert client.get("/api/status", headers={"Host": "192.168.1.50:8356"}).status_code == 400
