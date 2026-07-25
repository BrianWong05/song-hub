import json
import subprocess

import pytest

from tests.conftest import confirm, wait_for_job
from tests.fake_source import make_result


def test_confirmed_job_becomes_a_tagged_library_track(worker_client, config):
    client = worker_client
    job_id = confirm(client).json()["job"]["id"]
    job = wait_for_job(client, job_id)

    assert job["status"] == "done"
    final = config.library_dir / "謝安琪" / "謝安琪 - 喜帖街.mp3"
    assert final.is_file()
    assert final.stat().st_size > 10_000

    # Library Track row exists and records the file path
    from songhub import db

    with db.connect(config.db_path) as connection:
        track = db.find_track(connection, "youtube:dQw4w9WgXcQ")
    assert track is not None
    assert track["title"] == "喜帖街"
    assert (config.data_dir / track["path"]) == final

    # staging left clean; no partial files anywhere in the library tree
    staging = config.data_dir / "staging"
    assert not staging.exists() or not any(staging.iterdir())
    assert [p.name for p in (config.library_dir / "謝安琪").iterdir()] == ["謝安琪 - 喜帖街.mp3"]


def test_produced_mp3_meets_the_car_preset_and_tag_contract(worker_client, config, tmp_path):
    client = worker_client
    job_id = confirm(client, album="Yelling").json()["job"]["id"]
    assert wait_for_job(client, job_id)["status"] == "done"
    mp3 = config.library_dir / "謝安琪" / "謝安琪 - 喜帖街.mp3"

    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", str(mp3)],
        capture_output=True, text=True, check=True,
    ).stdout)
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert audio["codec_name"] == "mp3"
    assert audio["sample_rate"] == "44100"
    assert audio["channels"] == 2
    assert abs(int(audio["bit_rate"]) - 320_000) < 20_000

    from mutagen.id3 import ID3

    tags = ID3(mp3)
    assert tags.version[:2] == (2, 3)
    assert str(tags["TIT2"]) == "喜帖街"
    assert str(tags["TPE1"]) == "謝安琪"
    assert str(tags["TALB"]) == "Yelling"
    apics = tags.getall("APIC")
    assert len(apics) == 1
    art = tmp_path / "art.jpg"
    art.write_bytes(apics[0].data)
    art_probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(art)],
        capture_output=True, text=True, check=True,
    ).stdout)
    width, height = art_probe["streams"][0]["width"], art_probe["streams"][0]["height"]
    assert width == height
    assert width <= 600

    # no ID3v1 block at the tail
    with mp3.open("rb") as handle:
        handle.seek(-128, 2)
        assert handle.read(3) != b"TAG"


def test_illegal_characters_land_as_fullwidth_filenames(worker_client, config):
    client = worker_client
    job_id = confirm(client, artist="AC/DC", title="What? A: Song").json()["job"]["id"]
    assert wait_for_job(client, job_id)["status"] == "done"
    assert (config.library_dir / "AC／DC" / "AC／DC - What？ A： Song.mp3").is_file()


TWO_RECORDINGS = [
    make_result(source_ref="youtube:dQw4w9WgXcQ"),
    make_result(source_ref="youtube:live4w9WgXc"),
]


@pytest.mark.parametrize("source", [TWO_RECORDINGS], indirect=True)
def test_same_stem_from_second_recording_gets_a_counter(worker_client, config):
    client = worker_client
    first = confirm(client, source_ref="youtube:dQw4w9WgXcQ").json()["job"]["id"]
    assert wait_for_job(client, first)["status"] == "done"
    second = confirm(client, source_ref="youtube:live4w9WgXc").json()["job"]["id"]
    assert wait_for_job(client, second)["status"] == "done"
    names = sorted(p.name for p in (config.library_dir / "謝安琪").iterdir())
    assert names == ["謝安琪 - 喜帖街 (2).mp3", "謝安琪 - 喜帖街.mp3"]
