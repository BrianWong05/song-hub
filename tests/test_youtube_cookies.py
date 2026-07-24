import pytest

from songhub import source as source_module
from songhub.source import YtDlpProvider, browser_youtube_session

HEADERS = {"X-SongHub": "1"}


class FakeCookie:
    def __init__(self, name, domain=".youtube.com"):
        self.name = name
        self.domain = domain


def fake_jar(names):
    return [FakeCookie(name) for name in names]


def test_signed_in_session_is_detected(monkeypatch):
    monkeypatch.setattr(source_module, "_extract_browser_cookies",
                        lambda browser: fake_jar(["SID", "__Secure-1PSID", "PREF"]))
    session = browser_youtube_session("chrome")
    assert session == {"browser": "chrome", "available": True, "signed_in": True, "detail": None}


def test_browser_without_login_is_available_but_not_signed_in(monkeypatch):
    monkeypatch.setattr(source_module, "_extract_browser_cookies",
                        lambda browser: fake_jar(["PREF", "VISITOR_INFO1_LIVE"]))
    session = browser_youtube_session("chrome")
    assert session["available"] is True
    assert session["signed_in"] is False


def test_unreadable_browser_reports_unavailable_with_reason(monkeypatch):
    def boom(browser):
        raise PermissionError("Operation not permitted: Cookies.binarycookies")

    monkeypatch.setattr(source_module, "_extract_browser_cookies", boom)
    session = browser_youtube_session("safari")
    assert session["available"] is False
    assert session["signed_in"] is False
    assert "Operation not permitted" in session["detail"]


def test_detection_never_exposes_cookie_values(monkeypatch):
    monkeypatch.setattr(source_module, "_extract_browser_cookies",
                        lambda browser: fake_jar(["SID"]))
    session = browser_youtube_session("chrome")
    assert set(session) == {"browser", "available", "signed_in", "detail"}


def test_provider_options_omit_cookies_by_default():
    assert "cookiesfrombrowser" not in YtDlpProvider()._options()


def test_provider_options_include_cookies_when_enabled():
    provider = YtDlpProvider(cookies_browser=lambda: "chrome")
    assert provider._options()["cookiesfrombrowser"] == ("chrome", None, None, None)


def test_provider_reads_the_toggle_per_call():
    current = {"value": None}
    provider = YtDlpProvider(cookies_browser=lambda: current["value"])
    assert "cookiesfrombrowser" not in provider._options()
    current["value"] = "chrome"  # toggled at runtime, no restart
    assert provider._options()["cookiesfrombrowser"] == ("chrome", None, None, None)


def test_status_reports_toggle_without_probing_the_cookie_store(client, monkeypatch):
    def must_not_run(browser):
        raise AssertionError("/api/status must not read the cookie store")

    monkeypatch.setattr(source_module, "_extract_browser_cookies", must_not_run)
    youtube = client.get("/api/status").json()["youtube"]
    assert youtube == {"cookies_enabled": False, "browser": "chrome"}


def test_session_probe_is_its_own_endpoint(client, monkeypatch):
    monkeypatch.setattr(source_module, "_extract_browser_cookies",
                        lambda browser: fake_jar(["SID"]))
    session = client.get("/api/youtube/session").json()
    assert session["signed_in"] is True
    assert session["available"] is True


def test_toggle_persists_and_survives_restart(client, config, monkeypatch):
    monkeypatch.setattr(source_module, "_extract_browser_cookies",
                        lambda browser: fake_jar(["SID"]))
    response = client.post("/api/settings/youtube-cookies",
                           json={"enabled": True}, headers=HEADERS)
    assert response.status_code == 200
    assert client.get("/api/status").json()["youtube"]["cookies_enabled"] is True

    from fastapi.testclient import TestClient

    from songhub.app import create_app

    with TestClient(create_app(config), base_url="http://127.0.0.1") as restarted:
        assert restarted.get("/api/status").json()["youtube"]["cookies_enabled"] is True
        off = restarted.post("/api/settings/youtube-cookies",
                             json={"enabled": False}, headers=HEADERS)
        assert off.status_code == 200
        assert restarted.get("/api/status").json()["youtube"]["cookies_enabled"] is False


@pytest.mark.parametrize("browser", ["chrome", "safari", "firefox", "edge", "brave"])
def test_supported_browsers_are_accepted(client, browser, monkeypatch):
    monkeypatch.setattr(source_module, "_extract_browser_cookies",
                        lambda b: fake_jar(["SID"]))
    response = client.post("/api/settings/youtube-cookies",
                           json={"enabled": True, "browser": browser}, headers=HEADERS)
    assert response.status_code == 200


def test_unknown_browser_is_rejected(client):
    response = client.post("/api/settings/youtube-cookies",
                           json={"enabled": True, "browser": "netscape"}, headers=HEADERS)
    assert response.status_code == 422
