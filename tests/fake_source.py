import shutil
from dataclasses import replace
from pathlib import Path

from songhub.source import SearchResult, VideoNotFound

PUBLIC = SearchResult(
    source_ref="youtube:dQw4w9WgXcQ",
    title="謝安琪《喜帖街》Official MV【HD】",
    channel="謝安琪 - Topic",
    duration_seconds=233,
    thumbnail_url="https://example.invalid/thumb.jpg",
)


def make_result(**overrides) -> SearchResult:
    return replace(PUBLIC, **overrides)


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

    def video_info(self, source_ref: str) -> SearchResult:
        try:
            return self.videos[source_ref]
        except KeyError:
            raise VideoNotFound(source_ref)

    fetch_calls = 0

    def fetch_audio(self, source_ref: str, dest_dir: Path, on_progress) -> Path:
        self.fetch_calls += 1
        if self.fetch_error is not None:
            raise self.fetch_error
        on_progress(0.0, None)
        on_progress(55.0, 1_200_000.0)
        dest = Path(dest_dir) / "source.m4a"
        shutil.copy(self.audio_file, dest)
        on_progress(100.0, 2_000_000.0)
        return dest

    def fetch_thumbnail(self, source_ref: str) -> bytes | None:
        return self.thumb_bytes

    def fetch_captions(self, source_ref: str) -> tuple[str, str] | None:
        return self.captions
