import time

import pytest
from fastapi.testclient import TestClient

from songhub.app import create_app
from songhub.session import (
    AUTH_COOKIE_NAMES,
    cookie_names,
    has_youtube_session,
    write_netscape,
)

HEADERS = {"X-SongHub": "1"}


def wait_for_session(client, timeout=5.0):
    """Sign-in runs in a background thread; poll as the UI does."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        session = client.get("/api/youtube/session").json()
        if session["status"] != "waiting":
            return session
        time.sleep(0.02)
    raise AssertionError("sign-in still waiting")


# --- the credential file -----------------------------------------------------


def test_netscape_file_is_written_in_the_format_ytdlp_reads(tmp_path):
    path = tmp_path / "cookies.txt"
    write_netscape(path, [
        {"name": "SID", "value": "abc", "domain": ".youtube.com",
         "path": "/", "secure": True, "expires": 2000000000},
    ])
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# Netscape HTTP Cookie File"
    assert lines[-1].split("\t") == [
        ".youtube.com", "TRUE", "/", "TRUE", "2000000000", "SID", "abc",
    ]


def test_session_cookies_are_written_with_zero_expiry(tmp_path):
    path = tmp_path / "cookies.txt"
    # CDP spells a session cookie -1; Netscape spells it 0
    write_netscape(path, [{"name": "YSC", "value": "x", "domain": ".youtube.com", "expires": -1}])
    assert path.read_text(encoding="utf-8").splitlines()[-1].split("\t")[4] == "0"


def test_yt_dlp_can_load_what_we_write(tmp_path):
    """The load-bearing contract: our writer against yt-dlp's own parser."""
    path = tmp_path / "cookies.txt"
    write_netscape(path, [
        {"name": "SID", "value": "g.a000abc", "domain": ".youtube.com", "path": "/",
         "secure": True, "httpOnly": False, "expires": 1788000000.123456},
        {"name": "YSC", "value": "sessiononly", "domain": ".youtube.com", "path": "/",
         "secure": True, "httpOnly": True, "expires": -1},
        {"name": "PREF", "value": "tz=Asia.Taipei", "domain": ".youtube.com", "path": "/"},
    ])
    from yt_dlp import YoutubeDL

    with YoutubeDL({"cookiefile": str(path), "quiet": True, "no_warnings": True}) as ydl:
        loaded = {cookie.name: cookie for cookie in ydl.cookiejar}
    assert set(loaded) == {"SID", "YSC", "PREF"}
    assert loaded["SID"].value == "g.a000abc"
    assert loaded["SID"].expires == 1788000000  # fractional seconds truncated, not rejected
    assert loaded["YSC"].discard is True  # CDP's -1 became a session cookie
    assert loaded["SID"].secure is True and loaded["PREF"].secure is False


def test_reading_the_file_exposes_names_but_never_values(tmp_path):
    path = tmp_path / "cookies.txt"
    write_netscape(path, [{"name": "SID", "value": "top-secret", "domain": ".youtube.com"}])
    assert cookie_names(path) == {"SID"}
    assert "top-secret" not in repr(cookie_names(path))


def test_a_jar_without_auth_cookies_is_not_a_session(tmp_path):
    path = tmp_path / "cookies.txt"
    write_netscape(path, [{"name": "VISITOR_INFO1_LIVE", "value": "x", "domain": ".youtube.com"}])
    assert has_youtube_session(path) is False


def test_a_missing_file_is_not_a_session(tmp_path):
    assert has_youtube_session(tmp_path / "absent.txt") is False


@pytest.mark.parametrize("name", sorted(AUTH_COOKIE_NAMES))
def test_each_auth_cookie_name_marks_a_session(tmp_path, name):
    path = tmp_path / "cookies.txt"
    write_netscape(path, [{"name": name, "value": "x", "domain": ".youtube.com"}])
    assert has_youtube_session(path) is True


# --- how Chrome is launched --------------------------------------------------


class FakeProcess:
    def __init__(self, exits_after=0):
        self._polls = 0
        self._exits_after = exits_after

    def poll(self):
        self._polls += 1
        return 0 if self._polls > self._exits_after else None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


def capture_launches(tmp_path, monkeypatch, process=None):
    """Record the argv of every Chrome launch, without starting one."""
    from songhub import session as session_module

    launches = []

    def fake_popen(arguments, **kwargs):
        launches.append(arguments)
        return process or FakeProcess()

    monkeypatch.setattr(session_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(session_module, "find_chrome", lambda: tmp_path / "chrome")
    monkeypatch.setattr(session_module, "SIGNIN_POLL_SECONDS", 0.01)
    return launches


def write_chrome_cookie_db(profile, names):
    """A Chrome-shaped Cookies database holding only names and opaque values."""
    import sqlite3

    default = profile / "Default"
    default.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(default / "Cookies")
    connection.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, encrypted_value BLOB)")
    connection.executemany(
        "INSERT INTO cookies VALUES (?, ?, ?)",
        [(".youtube.com", name, b"\x01\x00encrypted") for name in names],
    )
    connection.commit()
    connection.close()


def test_profile_names_are_readable_without_decrypting_values(tmp_path):
    from songhub.session import CdpSessionCapturer

    profile = tmp_path / "profile"
    write_chrome_cookie_db(profile, ["SID", "PREF"])
    assert CdpSessionCapturer(profile)._profile_cookie_names() == {"SID", "PREF"}


def test_a_missing_profile_database_yields_no_names(tmp_path):
    from songhub.session import CdpSessionCapturer

    assert CdpSessionCapturer(tmp_path / "absent")._profile_cookie_names() == set()


def test_sign_in_is_detected_while_chrome_stays_open(tmp_path, monkeypatch):
    """macOS keeps Chrome alive after its last window closes (#25)."""
    from songhub.session import CdpSessionCapturer

    profile = tmp_path / "profile"
    write_chrome_cookie_db(profile, ["SID", "__Secure-1PSID"])
    never_exits = FakeProcess(exits_after=10**9)
    capture_launches(tmp_path, monkeypatch, process=never_exits)

    capturer = CdpSessionCapturer(profile)
    assert capturer._await_sign_in(deadline=time.monotonic() + 5.0) is True


def test_waiting_gives_up_when_no_session_ever_appears(tmp_path, monkeypatch):
    from songhub.session import CdpSessionCapturer

    profile = tmp_path / "profile"
    write_chrome_cookie_db(profile, ["PREF", "VISITOR_INFO1_LIVE"])  # never signed in
    capture_launches(tmp_path, monkeypatch, process=FakeProcess(exits_after=10**9))

    capturer = CdpSessionCapturer(profile)
    assert capturer._await_sign_in(deadline=time.monotonic() + 0.2) is False


def test_sign_in_never_exposes_a_debug_port(tmp_path, monkeypatch):
    """Google refuses sign-in to a Chrome with --remote-debugging-port."""
    from songhub.session import CdpSessionCapturer

    launches = capture_launches(tmp_path, monkeypatch)
    capturer = CdpSessionCapturer(tmp_path / "profile")
    capturer._await_sign_in(deadline=time.monotonic() + 1.0)

    assert len(launches) == 1
    signin = launches[0]
    assert not any("remote-debugging-port" in argument for argument in signin)
    assert not any("headless" in argument for argument in signin)
    assert signin[-1] == "https://www.youtube.com"


def test_reading_the_session_uses_a_headless_debug_port(tmp_path, monkeypatch):
    from songhub.session import CdpSessionCapturer

    launches = capture_launches(tmp_path, monkeypatch)
    capturer = CdpSessionCapturer(tmp_path / "profile")
    # no DevToolsActivePort ever appears, so this gives up rather than hanging
    capturer._read_session(tmp_path / "cookies.txt", deadline=time.monotonic() + 0.5)

    assert len(launches) == 1
    read = launches[0]
    assert "--remote-debugging-port=0" in read
    assert "--headless=new" in read


def test_renewal_skips_the_sign_in_window_entirely(tmp_path, monkeypatch):
    from songhub.session import CdpSessionCapturer

    launches = capture_launches(tmp_path, monkeypatch)
    capturer = CdpSessionCapturer(tmp_path / "profile")
    capturer.capture(tmp_path / "cookies.txt", headless=True, timeout=0.5)

    # a renewal signs nobody in, so Google's block does not apply to it
    assert len(launches) == 1
    assert "--remote-debugging-port=0" in launches[0]


# --- the HTTP seam -----------------------------------------------------------


def test_a_fresh_install_reports_no_session(client):
    session = client.get("/api/youtube/session").json()
    assert session["status"] == "signed_out"
    assert session["signed_in"] is False


def test_status_reports_the_session_without_launching_chrome(client, capturer):
    assert client.get("/api/status").json()["youtube"] == {
        "signed_in": False, "status": "signed_out",
    }
    assert capturer.calls == []


def test_signing_in_captures_the_session(client, capturer):
    started = client.post("/api/youtube/signin", headers=HEADERS)
    assert started.status_code == 202
    session = wait_for_session(client)
    assert session["status"] == "signed_in"
    assert session["signed_in"] is True
    assert capturer.visible_calls, "sign-in must open a visible window"


def test_a_captured_session_survives_restart(client, config, capturer):
    client.post("/api/youtube/signin", headers=HEADERS)
    wait_for_session(client)
    with TestClient(create_app(config), base_url="http://127.0.0.1") as restarted:
        assert restarted.get("/api/status").json()["youtube"]["signed_in"] is True


@pytest.mark.parametrize("capturer", [{"succeeds": False}], indirect=True)
def test_a_failed_sign_in_reports_why(client, capturer):
    client.post("/api/youtube/signin", headers=HEADERS)
    session = wait_for_session(client)
    assert session["status"] == "failed"
    assert session["signed_in"] is False
    assert session["detail"]


def test_a_second_sign_in_is_refused_while_one_is_running(client, config):
    from tests.fake_session import FakeSessionCapturer

    release = {"go": False}

    def block(_fake):
        while not release["go"]:
            time.sleep(0.01)

    config.session_capturer = FakeSessionCapturer(on_capture=block)
    with TestClient(create_app(config), base_url="http://127.0.0.1") as slow:
        assert slow.post("/api/youtube/signin", headers=HEADERS).status_code == 202
        second = slow.post("/api/youtube/signin", headers=HEADERS)
        release["go"] = True
        assert second.status_code == 409


def test_signing_out_forgets_the_credential_and_the_profile(client, config, capturer):
    client.post("/api/youtube/signin", headers=HEADERS)
    wait_for_session(client)
    profile = config.data_dir / "youtube-profile"
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "Cookies").write_bytes(b"the same live session")
    assert (config.data_dir / "cookies.txt").is_file()

    assert client.delete("/api/youtube/session", headers=HEADERS).status_code == 200
    assert not (config.data_dir / "cookies.txt").exists()
    # the profile holds the same secret — deleting only the jar is not forgetting
    assert not profile.exists()
    assert client.get("/api/youtube/session").json()["status"] == "signed_out"


def test_signing_out_is_refused_while_chrome_is_busy(client, config):
    from tests.fake_session import FakeSessionCapturer

    release = {"go": False}

    def block(_fake):
        while not release["go"]:
            time.sleep(0.01)

    config.session_capturer = FakeSessionCapturer(on_capture=block)
    with TestClient(create_app(config), base_url="http://127.0.0.1") as busy:
        busy.post("/api/youtube/signin", headers=HEADERS)
        refused = busy.delete("/api/youtube/session", headers=HEADERS)
        release["go"] = True
        # a sign-out mid-capture would be undone by the capture that follows it
        assert refused.status_code == 409


def test_a_silent_renewal_never_looks_like_an_open_window(client, config, capturer):
    from songhub.session import YoutubeSession

    client.post("/api/youtube/signin", headers=HEADERS)
    wait_for_session(client)

    seen = []
    session = YoutubeSession(config.data_dir, capturer)
    capturer.on_capture = lambda _fake: seen.append(session.state()["status"])
    assert session.renew() is True
    assert seen == ["signed_in"], "a headless renewal must not tell the operator to wait"


def test_shutdown_stops_a_browser_left_running(config, capturer):
    with TestClient(create_app(config), base_url="http://127.0.0.1"):
        pass
    assert capturer.closed is True


def test_missing_chrome_is_reported_not_crashed(client, config):
    from songhub.session import ChromeNotFound

    class NoChrome:
        def capture(self, cookies_path, *, headless, timeout):
            raise ChromeNotFound("找不到 Google Chrome")

        def close(self):
            pass

    config.session_capturer = NoChrome()
    with TestClient(create_app(config), base_url="http://127.0.0.1") as no_chrome:
        no_chrome.post("/api/youtube/signin", headers=HEADERS)
        session = wait_for_session(no_chrome)
        assert session["status"] == "failed"
        assert "Chrome" in session["detail"]


# --- the removed browser picker (#25 replaces it) ----------------------------


def test_the_browser_picker_endpoint_is_gone(client):
    response = client.post("/api/settings/youtube-cookies",
                           json={"enabled": True, "browser": "chrome"}, headers=HEADERS)
    assert response.status_code == 404
