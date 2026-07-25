import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

LONG_VIDEO_SECONDS = 20 * 60

# A Library Track is identified by an Audio Source namespace and that source's
# own identifier (#28). The namespace is yt-dlp's extractor key, lowercased.
SOURCE_REF_RE = re.compile(r"^[a-z0-9]+:[A-Za-z0-9_.-]+$")


class VideoNotFound(Exception):
    pass


class SourceRefused(Exception):
    """The Audio Source will not serve this recording, and no retry changes that.

    Every subclass is one of #6's out-of-scope reasons: the retry policy is
    shared, only the sentence the user reads differs.
    """

    detail = "這個來源無法下載，重試也不會成功。"


class UnsupportedSource(SourceRefused):
    """No Audio Source Song Hub can use serves this link (ADR 0002)."""

    detail = "這個網站不支援，無法從它下載音樂。"


class NotARecording(UnsupportedSource):
    """A served Audio Source, but the link points at a collection, not one recording."""

    detail = "這個連結是播放清單或頻道，請貼上單一首歌的連結。"


class GeoRestricted(SourceRefused):
    """The recording exists, but not from here."""

    detail = "這個錄音在你的地區無法下載，換個網路才有機會，重試不會。"


class LoginRequired(SourceRefused):
    """The Audio Source wants an account Song Hub does not have."""

    detail = "這個來源需要登入該網站的帳號才能下載，重試不會成功。"


class SourceThrottled(Exception):
    """The Audio Source temporarily refuses requests (bot check / rate limit / network)."""


class ToolingOutdated(Exception):
    """yt-dlp failed in a way that suggests the site changed and an update is needed."""


GONE_MARKERS = ("video unavailable", "private video", "has been removed", "not available")
OUTDATED_MARKERS = ("unable to extract", "no video formats")
# yt-dlp's own wording when no extractor claims a link. The pre-check in
# YtDlpProvider catches the pasted link itself, but an extractor can hand off
# to a nested url_result that nothing serves, and that arrives only as text.
UNSUPPORTED_MARKERS = ("unsupported url", "no suitable extractor")
# YouTube's own wording when it wants a signed-in session, as opposed to a rate
# limit or a network fault — which SourceThrottled also covers, and which no
# amount of signing in would fix
BOT_CHECK_MARKERS = ("not a bot", "sign in to confirm")
# yt-dlp has no exception type for a login wall — raise_login_required is a
# plain ExtractorError — so the marker is the flag hint yt-dlp itself appends,
# which no site writes and every login hint contains one of
LOGIN_MARKERS = ("--cookies", "--netrc", "--username")


def looks_like_bot_check(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in BOT_CHECK_MARKERS)


def classify_download_error(message: str) -> str:
    """String fallback, for the failures yt-dlp gives us no type for."""
    lowered = message.lower()
    # Order is the whole design here, because yt-dlp appends its login hint to
    # anything a signed-in session *might* have helped with — including the bot
    # check and a private video. Both are settled before the login markers, or
    # a throttle would read as permanent and a deleted video as a login wall.
    if looks_like_bot_check(message):
        return "throttled"
    if any(marker in lowered for marker in GONE_MARKERS):
        return "gone"
    if any(marker in lowered for marker in UNSUPPORTED_MARKERS):
        return "unsupported"
    if any(marker in lowered for marker in OUTDATED_MARKERS):
        return "outdated"
    if any(marker in lowered for marker in LOGIN_MARKERS):
        return "login"
    return "throttled"


def raise_for_download_error(error: Exception, context: str) -> None:
    """Types first, yt-dlp's English second.

    yt-dlp wraps whatever an extractor raised in a DownloadError and keeps the
    original on `exc_info`, so a geo block can be recognised by type across
    every Audio Source. The rest have no type, and the markers were written
    against the one extractor whose wording we had seen — hence the ordering.
    """
    from yt_dlp.utils import ExtractorError, GeoRestrictedError

    exc_info = getattr(error, "exc_info", None)
    inner = exc_info[1] if exc_info and exc_info[1] is not None else error
    message = str(error)
    if isinstance(inner, GeoRestrictedError):
        raise GeoRestricted(message) from error
    kind = classify_download_error(message)
    if kind == "gone":
        raise VideoNotFound(context) from error
    if kind == "unsupported":
        raise UnsupportedSource(message) from error
    if kind == "outdated":
        raise ToolingOutdated(message) from error
    if kind == "login":
        raise LoginRequired(message) from error
    if isinstance(inner, ExtractorError) and not inner.expected:
        # yt-dlp flags the failures it anticipates; one it did not means the
        # site moved under it, which no amount of retrying repairs
        raise ToolingOutdated(message) from error
    raise SourceThrottled(message) from error


ProgressCallback = Callable[[float | None, float | None], None]


JS_RUNTIMES = ("deno", "node", "bun", "quickjs")


@dataclass(frozen=True)
class SearchResult:
    source_ref: str
    # identity and locator are different things: pasting bilibili's av- and BV-
    # forms of one recording yields one source_ref but two urls, and no Audio
    # Source but YouTube can have its url rebuilt from an identifier
    url: str
    title: str
    channel: str
    duration_seconds: int | None
    thumbnail_url: str | None
    live_status: str = "not_live"
    age_restricted: bool = False
    availability: str = "public"


class SourceProvider(Protocol):
    def search(self, query: str) -> list[SearchResult]: ...

    def resolve_url(self, url: str) -> SearchResult: ...

    def fetch_audio(self, url: str, dest_dir: Path, on_progress: ProgressCallback) -> Path: ...

    def fetch_thumbnail(self, url: str) -> bytes | None: ...

    def fetch_captions(self, url: str) -> tuple[str, str] | None: ...


# Traditional Chinese first, the site's own name second where it has no
# Chinese one. yt-dlp serves ~1,750 sites and they cannot all be named here,
# so anything absent falls back to its own namespace: untranslated, never blank.
AUDIO_SOURCE_LABELS = {
    "youtube": "YouTube",
    "bilibili": "嗶哩嗶哩 Bilibili",
    "qqmusic": "QQ 音樂",
    "neteasemusic": "網易雲音樂",
    "kuwo": "酷我音樂",
    "youku": "優酷",
    "weibo": "微博",
}


def audio_source_label(source_ref: str) -> str:
    """The Audio Source a Source Reference names, as the user should read it."""
    namespace, _, _ = source_ref.partition(":")
    # one site owns several extractors — bilibili also answers as bilibiliaudio
    # and bilibilibangumi — and two rows from one site must not read as two
    # sites. No key here is a prefix of another, so first match wins safely.
    return next(
        (label for prefix, label in AUDIO_SOURCE_LABELS.items() if namespace.startswith(prefix)),
        namespace,
    )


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
            # ADR 0002 — a security control, not a tuning preference. Without
            # -generic, yt-dlp hands anything it does not recognise, file://
            # included, to the Generic extractor, which will fetch it.
            "allowed_extractors": ["default", "-generic"],
            # takes over what stripping the `list=` parameter used to do (#9)
            "noplaylist": True,
        }
        cookiefile = self._cookiefile()
        if cookiefile:
            # the captured YouTube Session (#25) — a live Google credential this
            # app writes to disk in plaintext; see docs/adr/0001-*.md
            options["cookiefile"] = cookiefile
        return options

    def _extract(self, url: str, options: dict[str, Any], download: bool) -> dict[str, Any]:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError

        with YoutubeDL(options) as ydl:
            # `_ies` is yt-dlp's own allowed-extractor table, built from the
            # allowed_extractors option — the single source of truth for what
            # -generic excludes. Asking it here refuses an unusable link before
            # any request leaves the machine, and cannot drift from the option.
            if not any(extractor.suitable(url) for extractor in ydl._ies.values()):
                raise UnsupportedSource(url)
            try:
                info = ydl.extract_info(url, download=download)
            except DownloadError as error:
                raise_for_download_error(error, url)
        if info is None:
            raise VideoNotFound(url)
        return dict(info)

    def _entry(self, info: dict[str, Any]) -> SearchResult:
        if info.get("_type") == "playlist":
            # noplaylist collapses a video-plus-playlist link, but a link to a
            # bare playlist or channel still extracts as a collection, and a
            # collection is not a recording (playlist import is out of scope)
            raise NotARecording(info.get("webpage_url") or info.get("id") or "")
        thumbnails = info.get("thumbnails") or []
        # flat search entries carry ie_key and url; a full extraction carries
        # extractor_key and webpage_url, and its id is the source's canonical
        # one — which is why identity is taken from here and not from the link
        namespace = (info.get("extractor_key") or info.get("ie_key") or "").lower()
        creators = info.get("creators") or []
        return SearchResult(
            source_ref=f"{namespace}:{info['id']}",
            url=info.get("webpage_url") or info.get("url") or "",
            title=info.get("title") or "",
            channel=info.get("channel") or info.get("uploader") or (creators[0] if creators else ""),
            duration_seconds=int(info["duration"]) if info.get("duration") else None,
            thumbnail_url=info.get("thumbnail") or (thumbnails[-1]["url"] if thumbnails else None),
            live_status=info.get("live_status") or "not_live",
            age_restricted=(info.get("age_limit") or 0) >= 18,
            availability=info.get("availability") or "public",
        )

    def search(self, query: str) -> list[SearchResult]:
        """Typed queries search YouTube; other Audio Sources are reached by link."""
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError

        options = self._options() | {"extract_flat": "in_playlist"}
        with YoutubeDL(options) as ydl:
            try:
                info = ydl.extract_info(f"ytsearch10:{query}", download=False)
            except DownloadError as error:
                raise SourceThrottled(query) from error
        return [self._entry(entry) for entry in (info or {}).get("entries", [])]

    def resolve_url(self, url: str) -> SearchResult:
        return self._entry(self._extract(url, self._options(), download=False))

    def fetch_audio(self, url: str, dest_dir: Path, on_progress: ProgressCallback) -> Path:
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
        self._extract(url, options, download=True)
        files = [path for path in Path(dest_dir).iterdir() if path.name.startswith("source.")]
        if not files:
            raise SourceThrottled(url)
        return files[0]

    def fetch_thumbnail(self, url: str) -> bytes | None:
        from urllib.request import urlopen

        try:
            info = self.resolve_url(url)
            if not info.thumbnail_url:
                return None
            with urlopen(info.thumbnail_url, timeout=10) as response:
                return bytes(response.read())
        except Exception:
            return None

    def fetch_captions(self, url: str) -> tuple[str, str] | None:
        """Creator-provided captions only (#10) — automatic captions are excluded."""
        from urllib.request import urlopen

        try:
            info = self._extract(url, self._options(), download=False)
            picked = pick_caption_track(info.get("subtitles") or {})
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
