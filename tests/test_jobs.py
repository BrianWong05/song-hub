from tests.conftest import confirm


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
    assert listed[0]["source_ref"] == "youtube:dQw4w9WgXcQ"


def test_confirm_requires_valid_source_ref_shape(client, ffmpeg_present):
    assert confirm(client, source_ref="not-a-real-id!").status_code == 422
    # a bare YouTube id is no longer an identity: an unnamespaced ref would never
    # match a migrated Library Track, and would silently re-collect it (#28)
    assert confirm(client, source_ref="dQw4w9WgXcQ").status_code == 422


def test_confirm_requires_title_and_artist(client, ffmpeg_present):
    assert confirm(client, title="  ").status_code == 422
    assert confirm(client, artist="").status_code == 422
