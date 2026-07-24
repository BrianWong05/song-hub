from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

CANONICAL_WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
LONG_VIDEO_SECONDS = 20 * 60


class VideoNotFound(Exception):
    pass


class SourceThrottled(Exception):
    """YouTube temporarily refuses requests (bot check / rate limit / network)."""


class ToolingOutdated(Exception):
    """yt-dlp failed in a way that suggests YouTube changed and an update is needed."""


GONE_MARKERS = ("video unavailable", "private video", "has been removed", "not available")
OUTDATED_MARKERS = ("unable to extract", "unsupported url", "no video formats")


def classify_download_error(message: str) -> str:
    lowered = message.lower()
    if any(marker in lowered for marker in GONE_MARKERS):
        return "gone"
    if any(marker in lowered for marker in OUTDATED_MARKERS):
        return "outdated"
    return "throttled"


def raise_for_download_error(error: Exception, context: str) -> None:
    kind = classify_download_error(str(error))
    if kind == "gone":
        raise VideoNotFound(context) from error
    if kind == "outdated":
        raise ToolingOutdated(str(error)) from error
    raise SourceThrottled(str(error)) from error


ProgressCallback = Callable[[float | None, float | None], None]


JS_RUNTIMES = ("deno", "node", "bun", "quickjs")

SUPPORTED_COOKIE_BROWSERS = ("chrome", "safari", "firefox", "edge", "brave")
DEFAULT_COOKIE_BROWSER = "chrome"
# names only — a signed-in YouTube session sets at least one of these
YOUTUBE_AUTH_COOKIES = frozenset({"SID", "SAPISID", "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO"})


def _extract_browser_cookies(browser: str) -> Any:
    from yt_dlp.cookies import extract_cookies_from_browser

    return extract_cookies_from_browser(browser)


def browser_youtube_session(browser: str = DEFAULT_COOKIE_BROWSER) -> dict[str, Any]:
    """Whether `browser` holds a signed-in YouTube session.

    Presence-only: cookie *names* decide the answer. Values are never read,
    returned, logged, or stored anywhere by Song Hub.
    """
    try:
        jar = _extract_browser_cookies(browser)
        names = {cookie.name for cookie in jar if "youtube.com" in (cookie.domain or "")}
    except Exception as error:
        return {"browser": browser, "available": False, "signed_in": False,
                "detail": str(error)[:200]}
    return {"browser": browser, "available": True,
            "signed_in": bool(YOUTUBE_AUTH_COOKIES & names), "detail": None}


@dataclass(frozen=True)
class SearchResult:
    video_id: str
    title: str
    channel: str
    duration_seconds: int | None
    thumbnail_url: str | None
    live_status: str = "not_live"
    age_restricted: bool = False
    availability: str = "public"


class SourceProvider(Protocol):
    def search(self, query: str) -> list[SearchResult]: ...

    def video_info(self, video_id: str) -> SearchResult: ...

    def fetch_audio(self, video_id: str, dest_dir: Path, on_progress: ProgressCallback) -> Path: ...

    def fetch_thumbnail(self, video_id: str) -> bytes | None: ...

    def fetch_captions(self, video_id: str) -> tuple[str, str] | None: ...


INELIGIBLE_REASONS = {
    "private": "私人影片，不在支援範圍",
    "needs_auth": "需要登入的影片，不在支援範圍",
    "subscriber_only": "會員限定影片，不在支援範圍",
    "premium_only": "付費影片，不在支援範圍",
}


def ineligible_reason(result: SearchResult) -> str | None:
    if result.availability in INELIGIBLE_REASONS:
        return INELIGIBLE_REASONS[result.availability]
    if result.age_restricted:
        return "年齡限制影片，不在支援範圍"
    if result.live_status in {"is_live", "is_upcoming"}:
        return "直播或首播不是可收藏的錄音"
    return None


def is_long_video(result: SearchResult) -> bool:
    return result.duration_seconds is not None and result.duration_seconds > LONG_VIDEO_SECONDS


class YtDlpProvider:
    def __init__(self, cookies_browser: Callable[[], str | None] | None = None) -> None:
        # read per call, so the toggle takes effect without a restart
        self._cookies_browser = cookies_browser or (lambda: None)

    def _options(self) -> dict[str, Any]:
        options: dict[str, Any] = {
            "quiet": True, "no_warnings": True, "socket_timeout": 15,
            # YouTube hides media URLs behind a JS challenge; yt-dlp needs the
            # EJS solver scripts plus a runtime. yt-dlp only enables deno by
            # default, so name every runtime we can accept and let it choose.
            "js_runtimes": dict.fromkeys(JS_RUNTIMES, {}),
        }
        browser = self._cookies_browser()
        if browser:
            # yt-dlp reads the browser's jar at request time; Song Hub never
            # copies, persists, or logs the cookies themselves
            options["cookiesfrombrowser"] = (browser, None, None, None)
        return options

    def _entry(self, info: dict[str, Any]) -> SearchResult:
        thumbnails = info.get("thumbnails") or []
        return SearchResult(
            video_id=info["id"],
            title=info.get("title") or "",
            channel=info.get("channel") or info.get("uploader") or "",
            duration_seconds=int(info["duration"]) if info.get("duration") else None,
            thumbnail_url=info.get("thumbnail") or (thumbnails[-1]["url"] if thumbnails else None),
            live_status=info.get("live_status") or "not_live",
            age_restricted=(info.get("age_limit") or 0) >= 18,
            availability=info.get("availability") or "public",
        )

    def search(self, query: str) -> list[SearchResult]:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError

        options = self._options() | {"extract_flat": "in_playlist"}
        with YoutubeDL(options) as ydl:
            try:
                info = ydl.extract_info(f"ytsearch10:{query}", download=False)
            except DownloadError as error:
                raise SourceThrottled(query) from error
        return [self._entry(entry) for entry in (info or {}).get("entries", [])]

    def video_info(self, video_id: str) -> SearchResult:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError

        with YoutubeDL(self._options()) as ydl:
            try:
                info = ydl.extract_info(CANONICAL_WATCH_URL.format(video_id=video_id), download=False)
            except DownloadError as error:
                raise_for_download_error(error, video_id)
        if info is None:
            raise VideoNotFound(video_id)
        return self._entry(info)

    def fetch_audio(self, video_id: str, dest_dir: Path, on_progress: ProgressCallback) -> Path:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError

        def hook(status: dict[str, Any]) -> None:
            if status.get("status") != "downloading":
                return
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            downloaded = status.get("downloaded_bytes")
            percent = (downloaded / total * 100) if total and downloaded is not None else None
            on_progress(percent, status.get("speed"))

        options = self._options() | {
            "format": "bestaudio/best",
            "outtmpl": str(Path(dest_dir) / "source.%(ext)s"),
            "progress_hooks": [hook],
        }
        with YoutubeDL(options) as ydl:
            try:
                ydl.extract_info(CANONICAL_WATCH_URL.format(video_id=video_id), download=True)
            except DownloadError as error:
                raise_for_download_error(error, video_id)
        files = [path for path in Path(dest_dir).iterdir() if path.name.startswith("source.")]
        if not files:
            raise SourceThrottled(video_id)
        return files[0]

    def fetch_thumbnail(self, video_id: str) -> bytes | None:
        from urllib.request import urlopen

        try:
            info = self.video_info(video_id)
            if not info.thumbnail_url:
                return None
            with urlopen(info.thumbnail_url, timeout=10) as response:
                return bytes(response.read())
        except Exception:
            return None

    def fetch_captions(self, video_id: str) -> tuple[str, str] | None:
        """Creator-provided captions only (#10) — automatic captions are excluded."""
        from urllib.request import urlopen

        from yt_dlp import YoutubeDL

        try:
            with YoutubeDL(self._options()) as ydl:
                info = ydl.extract_info(CANONICAL_WATCH_URL.format(video_id=video_id), download=False)
            picked = pick_caption_track((info or {}).get("subtitles") or {})
            if picked is None:
                return None
            language, track_format = picked
            with urlopen(track_format["url"], timeout=15) as response:
                return response.read().decode("utf-8"), language
        except Exception:
            return None


CAPTION_LANGS = ("yue", "yue-HK", "zh-Hant", "zh-HK", "zh-TW", "zh")


def pick_caption_track(subtitles: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """Choose the creator caption track: Cantonese/Traditional-first, VTT preferred.

    Takes the yt-dlp `subtitles` mapping only — never `automatic_captions`."""
    for language in CAPTION_LANGS:
        formats = subtitles.get(language)
        if not formats:
            continue
        chosen = next((f for f in formats if f.get("ext") == "vtt"), formats[0])
        return language, chosen
    return None
