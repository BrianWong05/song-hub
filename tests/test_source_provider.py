"""Direct assertions against the real provider — no network, no fake."""

import pytest

from songhub.source import VideoNotFound, YtDlpProvider


@pytest.mark.parametrize("source_ref", ["bilibili:BV1xW411N7f5", "dQw4w9WgXcQ", "youtube:"])
def test_only_youtube_source_refs_become_watch_urls(source_ref):
    """Another Audio Source's identifier must be refused, not silently pasted
    into a YouTube watch URL and reported back as a missing video."""
    with pytest.raises(VideoNotFound):
        YtDlpProvider()._watch_url(source_ref)


def test_a_youtube_source_ref_becomes_its_canonical_watch_url():
    assert (
        YtDlpProvider()._watch_url("youtube:dQw4w9WgXcQ")
        == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
