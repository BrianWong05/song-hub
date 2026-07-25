"""#29 — a link from any Audio Source yt-dlp supports becomes a Library Track."""

import json
import subprocess

import pytest
from mutagen.id3 import ID3

from songhub import db
from tests.conftest import confirm, start_worker_client, wait_for_job
from tests.fake_source import BILIBILI, QQ_MUSIC, make_result


def collect(client, result):
    """Paste a link the way the browser does: search it, then confirm what came back."""
    found = client.get("/api/search", params={"q": result.url}).json()["results"][0]
    response = confirm(
        client,
        source_ref=found["source_ref"],
        url=found["url"],
        title=result.title,
        artist=result.channel,
    )
    assert response.status_code == 201, response.json()
    return wait_for_job(client, response.json()["job"]["id"])


@pytest.mark.parametrize("source", [[BILIBILI]], indirect=True)
def test_a_pasted_bilibili_link_becomes_a_library_track(config, source):
    with start_worker_client(config) as client:
        assert collect(client, BILIBILI)["status"] == "done"

    with db.connect(config.db_path) as connection:
        track = db.find_track(connection, "bilibili:BV1Ba411z7YR")
    assert track is not None
    assert (config.data_dir / track["path"]).is_file()


@pytest.mark.parametrize("source", [[QQ_MUSIC]], indirect=True)
def test_a_pasted_qq_music_link_becomes_a_tagged_car_ready_library_track(config, source):
    with start_worker_client(config) as client:
        assert collect(client, QQ_MUSIC)["status"] == "done"

    with db.connect(config.db_path) as connection:
        track = db.find_track(connection, "qqmusic:004MsGEo3DdNxV")
    assert track is not None
    mp3 = config.data_dir / track["path"]

    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(mp3)],
        capture_output=True, text=True, check=True,
    ).stdout)
    audio = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
    assert audio["codec_name"] == "mp3"
    assert audio["sample_rate"] == "44100"
    assert audio["channels"] == 2

    tags = ID3(mp3)
    assert tags["TIT2"].text == ["喜帖街"]
    assert tags["TPE1"].text == ["謝安琪"]
    assert tags.getall("APIC"), "cover art must be embedded whatever the Audio Source"


@pytest.mark.parametrize("source", [[QQ_MUSIC]], indirect=True)
def test_the_eligibility_gate_stays_quiet_when_a_source_omits_its_fields(client):
    """availability and live status are YouTube's vocabulary; most Audio Sources
    report neither, and absent must not read as ineligible."""
    result = client.get("/api/search", params={"q": QQ_MUSIC.url}).json()["results"][0]
    assert result["eligible"] is True
    assert result["ineligible_reason"] is None


LONG_CONCERT = make_result(
    source_ref="bilibili:BV1concert",
    url="https://www.bilibili.com/video/BV1concert",
    duration_seconds=45 * 60,
)


@pytest.mark.parametrize("source", [[LONG_CONCERT]], indirect=True)
def test_the_long_recording_warning_still_fires_on_another_audio_source(client):
    result = client.get("/api/search", params={"q": LONG_CONCERT.url}).json()["results"][0]
    assert result["long_video_warning"] is True
    assert result["eligible"] is True


@pytest.mark.parametrize("source", [[BILIBILI]], indirect=True)
def test_a_recording_already_collected_from_another_source_is_not_collected_twice(config, source):
    with start_worker_client(config) as client:
        assert collect(client, BILIBILI)["status"] == "done"
        found = client.get("/api/search", params={"q": BILIBILI.url}).json()["results"][0]
        assert found["in_library_track_id"] is not None
        assert confirm(
            client, source_ref=found["source_ref"], url=found["url"],
            title=BILIBILI.title, artist=BILIBILI.channel,
        ).status_code == 409


@pytest.mark.parametrize("source", [[BILIBILI]], indirect=True)
def test_the_resolved_identity_wins_over_whatever_the_client_claimed(config, source):
    """A client could pair any source_ref with any link; the Library keys on
    identity, so it has to come from the Audio Source that resolved it."""
    with start_worker_client(config) as client:
        response = confirm(
            client,
            source_ref="youtube:dQw4w9WgXcQ",  # a lie
            url=BILIBILI.url,
            title=BILIBILI.title,
            artist=BILIBILI.channel,
        )
        assert response.status_code == 201
        assert wait_for_job(client, response.json()["job"]["id"])["status"] == "done"

    with db.connect(config.db_path) as connection:
        assert db.find_track(connection, "youtube:dQw4w9WgXcQ") is None
        assert db.find_track(connection, BILIBILI.source_ref) is not None


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/playlist?list=PLxyz123",
    "https://www.youtube.com/@somechannel",
])
def test_a_collection_link_says_so_rather_than_blaming_the_site(client, url):
    """The site is supported; the link shape is not. Saying 'unsupported site'
    about YouTube would send the user looking for the wrong problem."""
    response = client.get("/api/search", params={"q": url})
    assert response.status_code == 400
    assert "播放清單" in response.json()["detail"]
