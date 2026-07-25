"""YouTube Session capture (#25).

Song Hub launches the installed Chrome against its own profile with a loopback
debug port, then reads the resulting session over DevTools Protocol. Chrome
decrypts its own cookies for its own debugger, so this works identically on
macOS, Windows and Linux — unlike reading the cookie database, which Chrome
127+ App-Bound Encryption makes impossible on Windows.

Rationale and rejected alternatives: docs/adr/0001-youtube-session-capture.md
"""

import base64
import contextlib
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse
from urllib.request import urlopen

YOUTUBE_URL = "https://www.youtube.com"
# a signed-in YouTube session sets at least one of these
AUTH_COOKIE_NAMES = frozenset({"SID", "SAPISID", "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO"})
SIGNIN_TIMEOUT_SECONDS = 300.0
SIGNIN_POLL_SECONDS = 2.0
RENEWAL_TIMEOUT_SECONDS = 60.0
CHROME_MISSING_DETAIL = "找不到 Google Chrome，請先安裝後再登入 YouTube。"
SIGNIN_FAILED_DETAIL = "關閉視窗後沒有偵測到登入狀態，請再試一次，並確認登入完成後才關閉視窗。"
# a bot check with no session to renew: retrying cannot help, only signing in can
SIGNIN_NEEDED_DETAIL = "YouTube 要求驗證。請按「登入 YouTube」建立登入狀態後再重試。"
RENEWAL_FAILED_DETAIL = "登入狀態可能已失效，請重新登入 YouTube。"
COOKIES_FILENAME = "cookies.txt"
PROFILE_DIRNAME = "youtube-profile"


class ChromeNotFound(Exception):
    pass


class SessionCapturer(Protocol):
    def capture(self, cookies_path: Path, *, headless: bool, timeout: float) -> bool: ...

    def close(self) -> None:
        """Stop any browser still running. Called on app shutdown."""


def find_chrome() -> Path:
    """The installed Chrome binary, or raise ChromeNotFound."""
    if sys.platform == "darwin":
        candidates = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    elif sys.platform == "win32":
        candidates = [
            Path(root) / R"Google\Chrome\Application\chrome.exe"
            for root in filter(None, (os.environ.get(name) for name in
                                      ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")))
        ]
    else:
        candidates = []
    for path in candidates:
        if path.is_file():
            return path
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise ChromeNotFound(CHROME_MISSING_DETAIL)


def write_netscape(path: Path, cookies: Sequence[dict[str, Any]]) -> None:
    """Write CDP cookies as a Netscape cookie file for yt-dlp's `cookiefile`."""
    lines = ["# Netscape HTTP Cookie File", "# Written by Song Hub — do not edit"]
    for cookie in cookies:
        domain = str(cookie.get("domain", ""))
        expires = cookie.get("expires")
        # CDP reports session cookies as -1; Netscape spells that 0
        expiry = 0 if not expires or float(expires) < 0 else int(float(expires))
        lines.append("\t".join([
            domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            str(cookie.get("path") or "/"),
            "TRUE" if cookie.get("secure") else "FALSE",
            str(expiry),
            str(cookie.get("name", "")),
            str(cookie.get("value", "")),
        ]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # a live Google credential: keep it off other local accounts
    with contextlib.suppress(OSError):
        path.chmod(0o600)


def cookie_names(path: Path) -> set[str]:
    """Cookie *names* in a Netscape file. Values are never returned."""
    if not path.is_file():
        return set()
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) >= 7:
            names.add(fields[5])
    return names


def is_signed_in(names: Iterable[str]) -> bool:
    """Whether these cookie names amount to a signed-in YouTube Session."""
    return bool(AUTH_COOKIE_NAMES & set(names))


def has_youtube_session(path: Path) -> bool:
    return is_signed_in(cookie_names(path))


class _WebSocket:
    """Minimal client for localhost CDP: connect, one call, close.

    Short-lived by design — a connection this brief never sees the ping frames
    or fragmentation a client this small would mishandle (#25).
    """

    def __init__(self, url: str, timeout: float = 15.0) -> None:
        parts = urlparse(url)
        self._socket = socket.create_connection((parts.hostname, parts.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self._socket.sendall(
            f"GET {parts.path} HTTP/1.1\r\nHost: {parts.hostname}:{parts.port}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        buffer = b""
        while b"\r\n\r\n" not in buffer:
            chunk = self._socket.recv(4096)
            if not chunk:
                raise ConnectionError("Chrome closed the DevTools connection during handshake")
            buffer += chunk
        if b" 101 " not in buffer.split(b"\r\n")[0]:
            raise ConnectionError("Chrome refused the DevTools websocket upgrade")
        self._buffer = buffer.split(b"\r\n\r\n", 1)[1]

    def _read(self, count: int) -> bytes:
        while len(self._buffer) < count:
            chunk = self._socket.recv(65536)
            if not chunk:
                raise ConnectionError("Chrome closed the DevTools connection")
            self._buffer += chunk
        head, self._buffer = self._buffer[:count], self._buffer[count:]
        return head

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = json.dumps({"id": 1, "method": method, "params": params or {}}).encode()
        header = struct.pack("!B", 0x81)
        size = len(payload)
        if size < 126:
            header += struct.pack("!B", 0x80 | size)
        elif size < 1 << 16:
            header += struct.pack("!BH", 0x80 | 126, size)
        else:
            header += struct.pack("!BQ", 0x80 | 127, size)
        mask = os.urandom(4)
        self._socket.sendall(
            header + mask + bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
        )
        while True:
            _, second = self._read(2)
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self._read(8))[0]
            message: dict[str, Any] = json.loads(self._read(size))
            if message.get("id") == 1:
                return message

    def close(self) -> None:
        try:
            self._socket.close()
        except OSError:
            pass


def read_cookies(port: int) -> list[dict[str, Any]]:
    """Every cookie Chrome holds, decrypted by Chrome itself."""
    with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10) as response:
        endpoint = json.load(response)["webSocketDebuggerUrl"]
    websocket = _WebSocket(endpoint)
    try:
        result = websocket.call("Storage.getCookies").get("result") or {}
        return list(result.get("cookies") or [])
    finally:
        websocket.close()


class CdpSessionCapturer:
    """Captures the YouTube Session from a Song-Hub-owned Chrome profile."""

    def __init__(self, profile_dir: Path) -> None:
        self.profile_dir = profile_dir
        # the running browser, so shutdown can kill a sign-in window whose
        # daemon thread will never reach its own `finally`
        self._process: subprocess.Popen[bytes] | None = None

    def _port(self, deadline: float) -> int:
        """Chrome writes its chosen port here — no port-guessing race."""
        marker = self.profile_dir / "DevToolsActivePort"
        while time.monotonic() < deadline:
            if marker.is_file():
                first = marker.read_text(encoding="utf-8").splitlines()
                if first and first[0].strip().isdigit():
                    return int(first[0].strip())
            time.sleep(0.2)
        raise TimeoutError("Chrome did not open its DevTools port")

    def _launch(self, *, debug_port: bool, headless: bool) -> subprocess.Popen[bytes]:
        chrome = find_chrome()
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        arguments = [
            str(chrome),
            f"--user-data-dir={self.profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if debug_port:
            (self.profile_dir / "DevToolsActivePort").unlink(missing_ok=True)
            # port 0 → Chrome picks a free one and writes it to DevToolsActivePort;
            # it binds loopback only, and the process dies as soon as we capture
            arguments.append("--remote-debugging-port=0")
        if headless:
            arguments.append("--headless=new")
        arguments.append(YOUTUBE_URL)
        return subprocess.Popen(arguments, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def capture(self, cookies_path: Path, *, headless: bool, timeout: float) -> bool:
        """Capture the YouTube Session, signing in first when not renewing.

        Sign-in and reading are two separate launches on purpose. Google refuses
        to sign anyone in to a Chrome that exposes a debug port — "This browser or
        app may not be secure" — so phase one is a plain browser with no port, and
        only phase two enables CDP. Chrome also allows one process per profile
        directory, so phase two cannot start until the operator closes phase one.
        """
        deadline = time.monotonic() + timeout
        if not headless:
            if not self._await_sign_in(deadline):
                return False
            # signing in may have consumed the whole budget; the read needs its own
            deadline = max(deadline, time.monotonic() + RENEWAL_TIMEOUT_SECONDS)
        return self._read_session(cookies_path, deadline)

    def _profile_cookie_names(self) -> set[str]:
        """YouTube cookie names in the profile's own database, while Chrome runs.

        Names only — `encrypted_value` is never read, which is also why this works
        on Windows, where App-Bound Encryption blocks reading cookie *values* but
        not the names beside them.
        """
        databases = sorted(self.profile_dir.rglob("Cookies"),
                           key=lambda path: path.stat().st_mtime, reverse=True)
        if not databases:
            return set()
        source = databases[0]
        try:
            with tempfile.TemporaryDirectory() as directory:
                copy = Path(directory) / "Cookies"
                shutil.copy(source, copy)  # Chrome holds a lock on the original
                for suffix in ("-wal", "-shm"):  # unflushed writes live here
                    beside = source.with_name(source.name + suffix)
                    if beside.exists():
                        shutil.copy(beside, copy.with_name(copy.name + suffix))
                connection = sqlite3.connect(copy)
                try:
                    rows = connection.execute(
                        "SELECT name FROM cookies WHERE host_key LIKE '%youtube.com'"
                    ).fetchall()
                finally:
                    connection.close()
            return {str(row[0]) for row in rows}
        except (OSError, sqlite3.Error):
            return set()

    def _await_sign_in(self, deadline: float) -> bool:
        """Open a plain Chrome and wait until it holds a signed-in session.

        Watching the profile database rather than the process is deliberate: on
        macOS, closing the last Chrome window does not quit Chrome, so waiting for
        the process to exit would hang until the timeout no matter what the
        operator did.
        """
        process = self._process = self._launch(debug_port=False, headless=False)
        try:
            while time.monotonic() < deadline:
                if is_signed_in(self._profile_cookie_names()):
                    return True  # detected live; no need to ask them to quit Chrome
                if process.poll() is not None:
                    return True  # they quit anyway — let the read phase judge
                time.sleep(SIGNIN_POLL_SECONDS)
            return False
        finally:
            # Chrome must release the profile before the read phase can claim it
            self._shut_down(process)
            self._process = None

    def _read_session(self, cookies_path: Path, deadline: float) -> bool:
        """Reattach the profile with CDP and write whatever session it holds."""
        process = self._process = self._launch(debug_port=True, headless=True)
        try:
            try:
                port = self._port(deadline)
            except TimeoutError:
                return False  # an expected outcome, not an error for the caller
            while time.monotonic() < deadline:
                try:
                    cookies = read_cookies(port)
                except (OSError, ValueError, KeyError):
                    cookies = []
                if is_signed_in(str(cookie.get("name")) for cookie in cookies):
                    write_netscape(cookies_path, cookies)
                    return True
                if process.poll() is not None:
                    return False
                time.sleep(1.5)
            return False
        finally:
            self._shut_down(process)
            self._process = None

    def close(self) -> None:
        """Kill a browser left running — an open debug port serves the credential."""
        process = self._process
        if process is not None:
            self._shut_down(process)

    @staticmethod
    def _shut_down(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


class YoutubeSession:
    """The YouTube Session Song Hub holds, and how it is established or renewed.

    The credential lives in one file; the Chrome profile beside it is retained
    purely as a renewal key, so an invalidated session can be refreshed without
    the operator signing in again (#25).
    """

    def __init__(self, data_dir: Path, capturer: SessionCapturer) -> None:
        self.path = data_dir / COOKIES_FILENAME
        self.profile_dir = data_dir / PROFILE_DIRNAME
        self._capturer = capturer
        self._lock = threading.Lock()
        # None, "signin" (a window is open) or "renewal" (silent) — also the
        # mutex that keeps two captures from writing the same file
        self._activity: str | None = None
        self._failed = False
        self._detail: str | None = None

    @property
    def cookiefile(self) -> str | None:
        """The path yt-dlp should read, or None when there is no session.

        A failed renewal does not withdraw the credential: the failure may have
        been Chrome, not YouTube, and a stale-looking session often still works.
        The operator is told it needs attention; requests keep using it.
        """
        return str(self.path) if has_youtube_session(self.path) else None

    def close(self) -> None:
        self._capturer.close()

    def state(self) -> dict[str, Any]:
        with self._lock:
            activity, failed, detail = self._activity, self._failed, self._detail
        if activity == "signin":
            status = "waiting"  # only a visible window makes the operator wait
        elif failed:
            # a stale credential may still be on disk; the operator must act
            status = "failed"
        elif has_youtube_session(self.path):
            status = "signed_in"  # a silent renewal leaves this steady
        else:
            status = "signed_out"
        return {"status": status, "signed_in": status == "signed_in", "detail": detail}

    def start_signin(self) -> bool:
        """Open a visible sign-in window. False if Chrome is already busy."""
        with self._lock:
            if self._activity is not None:
                return False
            self._activity, self._failed, self._detail = "signin", False, None
        threading.Thread(
            target=self._capture,
            kwargs={"headless": False, "timeout": SIGNIN_TIMEOUT_SECONDS,
                    "failure_detail": SIGNIN_FAILED_DETAIL},
            daemon=True,
        ).start()
        return True

    def renew_in_background(self) -> None:
        """Kick off a renewal without making the caller wait for Chrome.

        For the interactive paths: a bot check during search should refresh the
        session, but blocking a search request on a browser launch would be a
        worse answer than the error the operator already gets.
        """
        threading.Thread(target=self.renew, daemon=True).start()

    def renew(self) -> bool:
        """Refresh silently from the retained profile — no window, no typing."""
        with self._lock:
            # checked under the lock: a concurrent sign-out must not be undone
            # by a renewal that already passed this gate
            if self._activity is not None or not has_youtube_session(self.path):
                return False
            self._activity = "renewal"
        return self._capture(headless=True, timeout=RENEWAL_TIMEOUT_SECONDS,
                             failure_detail=RENEWAL_FAILED_DETAIL)

    def forget(self) -> bool:
        """Forget the session — credential *and* the profile that could renew it.

        Deleting only the cookie file would leave the same live Google session
        sitting in the profile, so 「清除登入」 would not be true.
        """
        with self._lock:
            if self._activity is not None:
                return False
            self.path.unlink(missing_ok=True)
            shutil.rmtree(self.profile_dir, ignore_errors=True)
            self._failed, self._detail = False, None
        return True

    def _capture(self, *, headless: bool, timeout: float, failure_detail: str) -> bool:
        try:
            captured = self._capturer.capture(self.path, headless=headless, timeout=timeout)
            detail = None if captured else failure_detail
        except Exception as error:  # a missing Chrome must surface, not crash a thread
            captured, detail = False, str(error)[:200]
        with self._lock:
            self._activity = None
            self._failed = not captured
            self._detail = detail
        return captured
