from dataclasses import dataclass
from typing import Any, Protocol

CANONICAL_WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
LONG_VIDEO_SECONDS = 20 * 60


class VideoNotFound(Exception):
    pass


class SourceThrottled(Exception):
    """YouTube temporarily refuses metadata requests (bot check / rate limit)."""


GONE_MARKERS = ("video unavailable", "private video", "has been removed", "not available")


def classify_download_error(message: str) -> str:
    # ponytail: binary gone/throttled; #17's taxonomy adds the
    # tooling-outdated category ("unable to extract" → update path).
    lowered = message.lower()
    if any(marker in lowered for marker in GONE_MARKERS):
        return "gone"
    return "throttled"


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
    def _options(self) -> dict[str, Any]:
        return {"quiet": True, "no_warnings": True}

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
                if classify_download_error(str(error)) == "gone":
                    raise VideoNotFound(video_id) from error
                raise SourceThrottled(video_id) from error
        if info is None:
            raise VideoNotFound(video_id)
        return self._entry(info)
