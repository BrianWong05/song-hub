from dataclasses import replace

from songhub.source import SearchResult, VideoNotFound

PUBLIC = SearchResult(
    video_id="dQw4w9WgXcQ",
    title="謝安琪《喜帖街》Official MV【HD】",
    channel="謝安琪 - Topic",
    duration_seconds=233,
    thumbnail_url="https://example.invalid/thumb.jpg",
)


def make_result(**overrides) -> SearchResult:
    return replace(PUBLIC, **overrides)


class FakeSourceProvider:
    def __init__(self, videos=None):
        if videos is None:
            videos = [PUBLIC]
        self.videos = {video.video_id: video for video in videos}

    def search(self, query: str) -> list[SearchResult]:
        return list(self.videos.values())

    def video_info(self, video_id: str) -> SearchResult:
        try:
            return self.videos[video_id]
        except KeyError:
            raise VideoNotFound(video_id)
