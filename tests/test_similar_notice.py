import pytest

from tests.conftest import confirm, seed_track
from tests.fake_source import make_result

OTHER_RECORDING = make_result(source_ref="youtube:live4w9WgXc", title="謝安琪《喜帖街》Live【拉闊音樂會】")


@pytest.mark.parametrize("source", [[OTHER_RECORDING]], indirect=True)
def test_similar_song_in_library_produces_soft_notice(client, config):
    track = seed_track(config, source_ref="youtube:dQw4w9WgXcQ")
    result = client.get("/api/search", params={"q": "喜帖街"}).json()["results"][0]
    assert result["in_library_track_id"] is None
    similar = result["similar_in_library"]
    assert [entry["id"] for entry in similar] == [track["id"]]
    assert similar[0]["title"] == "喜帖街"


@pytest.mark.parametrize("source", [[OTHER_RECORDING]], indirect=True)
def test_similar_notice_never_blocks_confirmation(client, config, ffmpeg_present):
    seed_track(config, source_ref="youtube:dQw4w9WgXcQ")
    response = confirm(client, source_ref="youtube:live4w9WgXc", title="喜帖街 (Live)")
    assert response.status_code == 201


def test_unrelated_titles_produce_no_notice(client, config):
    seed_track(config, source_ref="youtube:othr4w9WgXc", title="富士山下", artist="陳奕迅")
    result = client.get("/api/search", params={"q": "喜帖街"}).json()["results"][0]
    assert result["similar_in_library"] == []
