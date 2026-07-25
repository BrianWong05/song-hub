import pytest

from songhub.source import UnsupportedSource, YtDlpProvider

ACCEPTED_FORMS = [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com/watch?v=dQw4w9WgXcQ&t=42",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "youtube.com/watch?v=dQw4w9WgXcQ",
]


@pytest.mark.parametrize("url", ACCEPTED_FORMS)
def test_pasted_watch_urls_resolve_to_the_single_recording(client, url):
    response = client.get("/api/search", params={"q": url})
    assert response.status_code == 200
    results = response.json()["results"]
    assert [r["source_ref"] for r in results] == ["youtube:dQw4w9WgXcQ"]


def test_playlist_parameter_is_stripped_to_the_single_recording(client):
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLxyz123&index=4"
    response = client.get("/api/search", params={"q": url})
    assert [r["source_ref"] for r in response.json()["results"]] == ["youtube:dQw4w9WgXcQ"]


def test_a_bare_playlist_or_channel_is_not_a_recording():
    """noplaylist collapses a video-plus-playlist link, but a link to a bare
    collection still extracts as one — and a collection is not a recording."""
    with pytest.raises(UnsupportedSource):
        YtDlpProvider()._entry(
            {"_type": "playlist", "id": "PLxyz123", "webpage_url": "https://www.youtube.com/playlist?list=PLxyz123"}
        )


# not a link Song Hub is willing to fetch at all — refused before it reaches
# any Audio Source, so no request leaves the machine (ADR 0002)
UNFETCHABLE = [
    "file:///etc/passwd",
    "http://192.168.1.1/watch?v=dQw4w9WgXcQ",
    "ftp://example.com/song.mp3",
]


@pytest.mark.parametrize("url", UNFETCHABLE)
def test_links_we_will_not_fetch_are_refused_plainly(client, url):
    response = client.get("/api/search", params={"q": url})
    assert response.status_code == 400
    assert "無法辨識" in response.json()["detail"]


def test_a_site_no_audio_source_serves_is_refused_plainly(client):
    response = client.get("/api/search", params={"q": "https://example.com/whatever.mp4"})
    assert response.status_code == 400
    assert "不支援" in response.json()["detail"]


def test_an_unknown_recording_on_a_served_site_reports_source_gone(client):
    response = client.get("/api/search", params={"q": "https://youtu.be/AAAAAAAAAAA"})
    assert response.status_code == 404


def test_plain_text_is_still_treated_as_a_search_query(client):
    response = client.get("/api/search", params={"q": "謝安琪 喜帖街"})
    assert response.status_code == 200
    assert response.json()["results"]
