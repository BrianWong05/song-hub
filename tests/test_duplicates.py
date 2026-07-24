from songhub import db
from tests.test_jobs import confirm


def seed_track(config, video_id="dQw4w9WgXcQ", title="喜帖街", artist="謝安琪"):
    with db.connect(config.db_path) as connection:
        return db.insert_track(connection, video_id, title, artist, "")


def test_reselecting_a_downloaded_video_points_to_the_existing_track(client, config):
    track = seed_track(config)
    result = client.get("/api/search", params={"q": "喜帖街"}).json()["results"][0]
    assert result["in_library_track_id"] == track["id"]


def test_confirming_a_downloaded_video_is_rejected(client, config, ffmpeg_present):
    seed_track(config)
    response = confirm(client)
    assert response.status_code == 409
    assert "已在曲庫" in response.json()["detail"]


def test_confirming_an_already_queued_video_is_rejected(client, ffmpeg_present):
    assert confirm(client).status_code == 201
    response = confirm(client)
    assert response.status_code == 409
    assert "已在佇列" in response.json()["detail"]


def test_fresh_video_has_no_library_marker(client):
    result = client.get("/api/search", params={"q": "喜帖街"}).json()["results"][0]
    assert result["in_library_track_id"] is None
