HEADERS = {"X-SongHub": "1"}


def confirm(client, **overrides):
    body = {
        "video_id": "dQw4w9WgXcQ",
        "title": "喜帖街",
        "artist": "謝安琪",
        "album": "",
    } | overrides
    return client.post("/api/jobs", json=body, headers=HEADERS)


def test_confirming_creates_a_queued_download_job(client, ffmpeg_present):
    response = confirm(client, title="喜帖街 (Live)", album="Yelling")
    assert response.status_code == 201
    job = response.json()["job"]
    assert job["status"] == "queued"
    assert job["title"] == "喜帖街 (Live)"
    assert job["artist"] == "謝安琪"
    assert job["album"] == "Yelling"

    listed = client.get("/api/jobs").json()["jobs"]
    assert [j["id"] for j in listed] == [job["id"]]
    assert listed[0]["video_id"] == "dQw4w9WgXcQ"


def test_confirm_requires_valid_video_id_shape(client, ffmpeg_present):
    assert confirm(client, video_id="not-a-real-id!").status_code == 422


def test_confirm_requires_title_and_artist(client, ffmpeg_present):
    assert confirm(client, title="  ").status_code == 422
    assert confirm(client, artist="").status_code == 422
