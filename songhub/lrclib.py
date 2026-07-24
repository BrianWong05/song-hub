import json
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

BASE_URL = "https://lrclib.net"
RETRY_AFTER_CAP = 30.0

HttpGet = Callable[[str, dict[str, str], float], tuple[int, dict[str, str], str]]


class LrclibUnavailable(Exception):
    pass


@dataclass(frozen=True)
class LrclibRecord:
    id: int
    track_name: str
    artist_name: str
    album_name: str
    duration: int | None
    plain_lyrics: str
    synced_lyrics: str


def _record(payload: dict[str, Any]) -> LrclibRecord:
    return LrclibRecord(
        id=payload["id"],
        track_name=payload.get("trackName") or "",
        artist_name=payload.get("artistName") or "",
        album_name=payload.get("albumName") or "",
        duration=payload.get("duration"),
        plain_lyrics=payload.get("plainLyrics") or "",
        synced_lyrics=payload.get("syncedLyrics") or "",
    )


def _urllib_get(url: str, params: dict[str, str], timeout: float) -> tuple[int, dict[str, str], str]:
    full = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(full, headers={"User-Agent": "SongHub/0.1 (private local app)"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), ""


class LrclibClient:
    def __init__(self, http_get: HttpGet | None = None, timeout: float = 10.0,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.http_get = http_get or _urllib_get
        self.timeout = timeout
        self.sleep = sleep

    def _request(self, path: str, params: dict[str, str]) -> tuple[int, str]:
        retried = False
        while True:
            try:
                status, headers, body = self.http_get(f"{BASE_URL}{path}", params, self.timeout)
            except Exception as error:
                raise LrclibUnavailable(repr(error)) from error
            if status == 429 and not retried:
                try:
                    retry_after = min(float(headers.get("Retry-After", 5) or 5), RETRY_AFTER_CAP)
                except ValueError:  # HTTP-date form of Retry-After
                    retry_after = 5.0
                self.sleep(retry_after)
                retried = True
                continue
            if status >= 500 or status == 429:
                raise LrclibUnavailable(f"HTTP {status}")
            return status, body

    def get_exact(self, artist: str, title: str, album: str, duration: int) -> LrclibRecord | None:
        status, body = self._request("/api/get", {
            "artist_name": artist, "track_name": title,
            "album_name": album, "duration": str(duration),
        })
        if status != 200:
            return None
        return _record(json.loads(body))

    def search(self, artist: str, title: str) -> list[LrclibRecord]:
        status, body = self._request("/api/search", {"artist_name": artist, "track_name": title})
        if status != 200:
            return []
        return [_record(entry) for entry in json.loads(body)]
