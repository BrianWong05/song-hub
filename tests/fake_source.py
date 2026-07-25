import shutil
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from songhub.source import NotARecording, SearchResult, UnsupportedSource, VideoNotFound

PUBLIC = SearchResult(
    source_ref="youtube:dQw4w9WgXcQ",
    url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    title="謝安琪《喜帖街》Official MV【HD】",
    channel="謝安琪 - Topic",
    duration_seconds=233,
    thumbnail_url="https://example.invalid/thumb.jpg",
)

BILIBILI = SearchResult(
    source_ref="bilibili:BV1Ba411z7YR",
    url="https://www.bilibili.com/video/BV1Ba411z7YR",
    title="囍帖街 謝安琪",
    channel="看哦愛隨風原創鼓譜",
    duration_seconds=212,
    thumbnail_url="https://example.invalid/bili.jpg",
)

# an Audio Source that reports none of YouTube's eligibility fields
QQ_MUSIC = SearchResult(
    source_ref="qqmusic:004MsGEo3DdNxV",
    url="https://y.qq.com/n/ryqq/songDetail/004MsGEo3DdNxV",
    title="喜帖街",
    channel="謝安琪",
    duration_seconds=233,
    thumbnail_url="https://example.invalid/qq.jpg",
    live_status="",
    availability="",
)


# what yt-dlp's extractors match on, reduced to the Audio Sources these tests
# use: one namespace answers for several hosts, so a link cannot be resolved by
# comparing it against a fixture's own url
SERVED_HOSTS = {
    "youtube": {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"},
    "bilibili": {"bilibili.com", "www.bilibili.com"},
    "qqmusic": {"y.qq.com"},
}


def make_result(**overrides) -> SearchResult:
    result = replace(PUBLIC, **overrides)
    if "url" not in overrides:
        # keep the locator agreeing with the identity, the way a real Audio
        # Source does, so a test can paste a link for any fixture it builds
        _, _, source_id = result.source_ref.partition(":")
        result = replace(result, url=f"https://www.youtube.com/watch?v={source_id}")
    return result


class FakeSourceProvider:
    def __init__(self, videos=None, audio_file=None, thumb_bytes=None):
        if videos is None:
            videos = [PUBLIC]
        self.videos = {video.source_ref: video for video in videos}
        self.audio_file = audio_file
        self.thumb_bytes = thumb_bytes
        self.fetch_error: Exception | None = None
        self.captions: tuple[str, str] | None = None

    def search(self, query: str) -> list[SearchResult]:
        return list(self.videos.values())

    def resolve_url(self, url: str) -> SearchResult:
        """Stands in for yt-dlp's extractor table: a host no Audio Source serves
        is unsupported, and a served host with an unknown recording is gone."""
        host = urlsplit(url).hostname
        namespace = next((name for name, hosts in SERVED_HOSTS.items() if host in hosts), None)
        if namespace is None:
            raise UnsupportedSource(url)
        if "/playlist" in url or "/@" in url:
            # a served Audio Source, but a collection rather than one recording
            raise NotARecording(url)
        for video in self.videos.values():
            source_namespace, _, source_id = video.source_ref.partition(":")
            if source_namespace == namespace and source_id in url:
                return video
        raise VideoNotFound(url)

    fetch_calls = 0

    def fetch_audio(self, url: str, dest_dir: Path, on_progress) -> Path:
        self.fetch_calls += 1
        if self.fetch_error is not None:
            raise self.fetch_error
        on_progress(0.0, None)
        on_progress(55.0, 1_200_000.0)
        dest = Path(dest_dir) / "source.m4a"
        shutil.copy(self.audio_file, dest)
        on_progress(100.0, 2_000_000.0)
        return dest

    def fetch_thumbnail(self, url: str) -> bytes | None:
        return self.thumb_bytes

    def fetch_captions(self, url: str) -> tuple[str, str] | None:
        return self.captions
