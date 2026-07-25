import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

CANONICAL_WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
LONG_VIDEO_SECONDS = 20 * 60

# A Library Track is identified by an Audio Source namespace and that source's
# own identifier (#28). The namespace is yt-dlp's extractor key, lowercased.
YOUTUBE_NAMESPACE = "youtube"
SOURCE_REF_RE = re.compile(r"^[a-z0-9]+:[A-Za-z0-9_.-]+$")


def youtube_ref(video_id: str) -> str:
    return f"{YOUTUBE_NAMESPACE}:{video_id}"


class VideoNotFound(Exception):
    pass


class SourceThrottled(Exception):
    """YouTube temporarily refuses requests (bot check / rate limit / network)."""


class ToolingOutdated(Exception):
    """yt-dlp failed in a way that suggests YouTube changed and an update is needed."""


GONE_MARKERS = ("video unavailable", "private video", "has been removed", "not available")
OUTDATED_MARKERS = ("unable to extract", "unsupported url", "no video formats")
# YouTube's own wording when it wants a signed-in session, as opposed to a rate
# limit or a network fault — which SourceThrottled also covers, and which no
# amount of signing in would fix
BOT_CHECK_MARKERS = ("not a bot", "sign in to confirm")


def looks_like_bot_check(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in BOT_CHECK_MARKERS)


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


@dataclass(frozen=True)
class SearchResult:
    source_ref: str
    title: str
    channel: str
    duration_seconds: int | None
    thumbnail_url: str | None
    live_status: str = "not_live"
    age_restricted: bool = False
    availability: str = "public"


class SourceProvider(Protocol):
    def search(self, query: str) -> list[SearchResult]: ...

    def video_info(self, source_ref: str) -> SearchResult: ...

    def fetch_audio(self, source_ref: str, dest_dir: Path, on_progress: ProgressCallback) -> Path: ...

    def fetch_thumbnail(self, source_ref: str) -> bytes | None: ...

    def fetch_captions(self, source_ref: str) -> tuple[str, str] | None: ...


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
    def __init__(self, cookiefile: Callable[[], str | None] | None = None) -> None:
        # read per call, so signing in takes effect without a restart
        self._cookiefile = cookiefile or (lambda: None)

    def _options(self) -> dict[str, Any]:
        options: dict[str, Any] = {
            "quiet": True, "no_warnings": True, "socket_timeout": 15,
            # YouTube hides media URLs behind a JS challenge; yt-dlp needs the
            # EJS solver scripts plus a runtime. yt-dlp only enables deno by
            # default, so name every runtime we can accept and let it choose.
            "js_runtimes": dict.fromkeys(JS_RUNTIMES, {}),
        }
        cookiefile = self._cookiefile()
        if cookiefile:
            # the captured YouTube Session (#25) — a live Google credential this
            # app writes to disk in plaintext; see docs/adr/0001-*.md
            options["cookiefile"] = cookiefile
        return options

    def _watch_url(self, source_ref: str) -> str:
        """This provider serves YouTube only. Another Audio Source's identifier
        would otherwise become a YouTube watch URL for an id that was never
        YouTube's, and come back as 'source gone' instead of being refused."""
        namespace, _, video_id = source_ref.partition(":")
        if namespace != YOUTUBE_NAMESPACE or not video_id:
            raise VideoNotFound(source_ref)
        return CANONICAL_WATCH_URL.format(video_id=video_id)

    def _entry(self, info: dict[str, Any]) -> SearchResult:
        thumbnails = info.get("thumbnails") or []
        return SearchResult(
            source_ref=youtube_ref(info["id"]),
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

    def video_info(self, source_ref: str) -> SearchResult:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError

        with YoutubeDL(self._options()) as ydl:
            try:
                info = ydl.extract_info(self._watch_url(source_ref), download=False)
            except DownloadError as error:
                raise_for_download_error(error, source_ref)
        if info is None:
            raise VideoNotFound(source_ref)
        return self._entry(info)

    def fetch_audio(self, source_ref: str, dest_dir: Path, on_progress: ProgressCallback) -> Path:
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
                ydl.extract_info(self._watch_url(source_ref), download=True)
            except DownloadError as error:
                raise_for_download_error(error, source_ref)
        files = [path for path in Path(dest_dir).iterdir() if path.name.startswith("source.")]
        if not files:
            raise SourceThrottled(source_ref)
        return files[0]

    def fetch_thumbnail(self, source_ref: str) -> bytes | None:
        from urllib.request import urlopen

        try:
            info = self.video_info(source_ref)
            if not info.thumbnail_url:
                return None
            with urlopen(info.thumbnail_url, timeout=10) as response:
                return bytes(response.read())
        except Exception:
            return None

    def fetch_captions(self, source_ref: str) -> tuple[str, str] | None:
        """Creator-provided captions only (#10) — automatic captions are excluded."""
        from urllib.request import urlopen

        from yt_dlp import YoutubeDL

        try:
            with YoutubeDL(self._options()) as ydl:
                info = ydl.extract_info(self._watch_url(source_ref), download=False)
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
