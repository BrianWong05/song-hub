import json

from songhub.lrclib import LrclibClient
from tests.conftest import confirm, wait_for_job
from tests.test_lrclib import GET_RESPONSE, Transport

CAPTIONS_VTT = """WEBVTT
Language: yue

00:00:52.100 --> 00:00:58.900
城市燈光在窗邊慢慢退後

00:01:07.000 --> 00:01:09.000
[掌聲]

00:01:10.000 --> 00:01:12.000
熟悉旋律陪我走過夜色
"""


def lyrics_of(client, track_id):
    return client.get(f"/api/tracks/{track_id}/lyrics").json()


def finished_track(client):
    job_id = confirm(client).json()["job"]["id"]
    assert wait_for_job(client, job_id)["status"] == "done"
    return client.get("/api/tracks").json()["tracks"][0]


def test_creator_captions_win_and_cues_are_filtered(config, source, worker_client):
    source.captions = (CAPTIONS_VTT, "yue")
    config.lyrics_client = LrclibClient(http_get=Transport([]))  # must never be called

    track = finished_track(worker_client)
    assert track["lyrics_status"] == "needs_review"
    payload = lyrics_of(worker_client, track["id"])
    candidate = payload["candidates"][0]
    assert candidate["source_type"] == "captions"
    assert candidate["source_id"] == "captions:yue"
    assert candidate["synchronized"] is True
    assert "城市燈光在窗邊慢慢退後" in candidate["display_text"]
    assert "掌聲" not in candidate["display_text"]
    assert "掌聲" in candidate["original_text"]  # provenance keeps the raw fetch


def test_lrclib_exact_is_queried_with_probed_duration(config, source, worker_client):
    transport = Transport([(200, {}, json.dumps(GET_RESPONSE))])
    config.lyrics_client = LrclibClient(http_get=transport)

    track = finished_track(worker_client)
    assert track["lyrics_status"] == "needs_review"
    url, params = transport.requests[0]
    assert url.endswith("/api/get")
    assert params["artist_name"] == "謝安琪"
    assert params["duration"] == "2"  # the landed clip is 2 seconds long
    candidate = lyrics_of(worker_client, track["id"])["candidates"][0]
    assert candidate["source_type"] == "lrclib_get"
    assert candidate["synchronized"] is True


def test_simplified_source_converts_for_display_and_keeps_original(config, source, worker_client):
    simplified = GET_RESPONSE | {"syncedLyrics": "[00:10.00]城市灯光在窗边慢慢退后"}
    config.lyrics_client = LrclibClient(http_get=Transport([(200, {}, json.dumps(simplified))]))

    track = finished_track(worker_client)
    candidate = lyrics_of(worker_client, track["id"])["candidates"][0]
    assert candidate["converted"] is True
    assert "城市燈光在窗邊慢慢退後" in candidate["display_text"]
    assert "城市灯光在窗边慢慢退后" in candidate["original_text"]


def test_search_results_enter_as_candidates_never_verified(config, source, worker_client):
    responses = [
        (404, {}, ""),  # exact miss
        (200, {}, json.dumps([GET_RESPONSE | {"id": 7}])),
    ]
    config.lyrics_client = LrclibClient(http_get=Transport(responses))

    track = finished_track(worker_client)
    assert track["lyrics_status"] == "needs_review"  # candidates only — never auto-verified
    candidate = lyrics_of(worker_client, track["id"])["candidates"][0]
    assert candidate["source_type"] == "lrclib_search"
    assert candidate["source_id"] == "lrclib:7"


def test_total_lyrics_failure_resolves_missing_and_job_still_done(config, source, worker_client):
    config.lyrics_client = LrclibClient(http_get=Transport([TimeoutError(), TimeoutError()]))

    track = finished_track(worker_client)
    assert track["lyrics_status"] == "missing"
    assert lyrics_of(worker_client, track["id"])["candidates"] == []


def test_resolver_crash_never_fails_the_download_job(config, source, worker_client):
    class Broken:
        def get_exact(self, *args):
            raise RuntimeError("boom")

        def search(self, *args):
            raise RuntimeError("boom")

    config.lyrics_client = Broken()
    track = finished_track(worker_client)
    assert track["lyrics_status"] == "missing"
