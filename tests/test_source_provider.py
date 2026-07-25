"""Direct assertions against the real provider — no network, no fake.

Extractor matching is pure local computation, so these run offline.
"""

import pytest

from songhub.source import UnsupportedSource, YtDlpProvider


def matched_extractor(url):
    """Which extractor the provider's own options would hand this URL to."""
    import yt_dlp

    with yt_dlp.YoutubeDL(YtDlpProvider()._options()) as ydl:
        for key, extractor in ydl._ies.items():
            if extractor.suitable(url):
                return key
    return None


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "https://example.com/whatever.mp4",
        "http://192.168.1.1/watch?v=dQw4w9WgXcQ",
        # the case LAN exposure actually depends on the extractor gate for:
        # a well-formed https link to a machine on the home network
        "https://192.168.1.1/watch?v=dQw4w9WgXcQ",
    ],
)
def test_unsupported_urls_match_no_extractor(url):
    """ADR 0002: excluding the Generic extractor is the trust boundary. Without
    it yt-dlp hands every one of these to Generic, which will happily fetch."""
    assert matched_extractor(url) is None


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://192.168.1.1/song.mp3"])
def test_the_provider_itself_refuses_them_before_any_request(url):
    """Matching is the mechanism; this is the behaviour the app depends on.
    Refusal happens before extraction, so this still touches no network."""
    with pytest.raises(UnsupportedSource):
        YtDlpProvider().resolve_url(url)


@pytest.mark.parametrize(
    ("url", "extractor"),
    [
        ("https://y.qq.com/n/ryqq/songDetail/004MsGEo3DdNxV", "QQMusic"),
        ("https://www.bilibili.com/video/BV1xW411N7f5", "BiliBili"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Youtube"),
    ],
)
def test_supported_audio_sources_still_match_their_own_extractor(url, extractor):
    assert matched_extractor(url) == extractor


def test_generic_stays_excluded_and_playlists_stay_collapsed():
    """The option shape alone is not the contract — the tests above are — but a
    reader tidying this dict needs to see that both entries are load-bearing."""
    options = YtDlpProvider()._options()
    assert "-generic" in options["allowed_extractors"]
    assert options["noplaylist"] is True
