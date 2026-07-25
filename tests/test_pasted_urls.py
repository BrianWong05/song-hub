import pytest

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
def test_pasted_watch_urls_resolve_to_the_single_video(client, url):
    response = client.get("/api/search", params={"q": url})
    assert response.status_code == 200
    results = response.json()["results"]
    assert [r["source_ref"] for r in results] == ["youtube:dQw4w9WgXcQ"]


def test_playlist_parameter_is_stripped_to_the_single_video(client):
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLxyz123&index=4"
    response = client.get("/api/search", params={"q": url})
    assert [r["source_ref"] for r in response.json()["results"]] == ["youtube:dQw4w9WgXcQ"]


REJECTED_FORMS = [
    "https://example.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/playlist?list=PLxyz123",
    "https://www.youtube.com/@somechannel",
    "https://youtu.be/short",
    "http://192.168.1.1/watch?v=dQw4w9WgXcQ",
]


@pytest.mark.parametrize("url", REJECTED_FORMS)
def test_unsupported_urls_are_rejected_plainly(client, url):
    response = client.get("/api/search", params={"q": url})
    assert response.status_code == 400
    assert "無法辨識" in response.json()["detail"]


def test_unknown_source_ref_reports_source_gone(client):
    response = client.get("/api/search", params={"q": "https://youtu.be/AAAAAAAAAAA"})
    assert response.status_code == 404
