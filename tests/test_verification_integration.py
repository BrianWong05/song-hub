import json

from songhub import db
from tests.conftest import confirm, wait_for_job
from tests.fake_stt import TRUE_OFFSET, captions_vtt
from tests.test_lrclib import GET_RESPONSE, Transport
from tests.test_stt_integration import stt_client


def finished_track(client):
    job_id = confirm(client).json()["job"]["id"]
    assert wait_for_job(client, job_id)["status"] == "done"
    return client.get("/api/tracks").json()["tracks"][0]


def test_high_confidence_candidate_verifies_and_writes_corrected_lrc(config, source):
    source.captions = (captions_vtt(), "yue")
    with stt_client(config, "ok") as client:
        track = finished_track(client)
        assert track["lyrics_status"] == "verified"

        lrc = (config.data_dir / track["path"]).with_suffix(".lrc")
        assert lrc.is_file()
        content = lrc.read_text(encoding="utf-8")
        assert content.startswith("[ti:喜帖街]\n[ar:謝安琪]")
        assert f"[00:{10.0 + TRUE_OFFSET:05.2f}]城市燈光在窗邊慢慢退後" in content

        candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][0]
        assert candidate["verdict"] == "verified"
        assert abs(candidate["fitted_offset"] - TRUE_OFFSET) < 0.2
        assert len(candidate["preview_anchors"]) == 3


def test_captions_priority_wins_over_lrclib(config, source):
    source.captions = (captions_vtt(), "yue")
    lrclib_synced = GET_RESPONSE | {"syncedLyrics": "\n".join(
        f"[00:{10 + 7 * index:05.2f}]{text}" for index, text in enumerate([
            "城市燈光在窗邊慢慢退後", "熟悉旋律陪我走過夜色", "每個路口都有新的選擇",
            "回頭一看仍然記得最初", "明天的路正在遠方等候", "我把這首歌帶上旅程",
            "讓沿途風景替心情伴奏", "下一段故事慢慢開始",
        ])
    )}
    config.lyrics_catalog = None  # replaced below after client boot ordering
    from songhub.lrclib import LrclibClient
    config.lyrics_catalog = LrclibClient(http_get=Transport([(200, {}, json.dumps(lrclib_synced))]))

    with stt_client(config, "ok") as client:
        track = finished_track(client)
        assert track["lyrics_status"] == "verified"
        candidates = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"]
        assert candidates[0]["source_type"] == "captions"
        assert candidates[0]["verdict"] == "verified"
        assert candidates[1]["source_type"] == "lrclib_get"
        assert candidates[1]["verdict"] is None  # never reached: priority respected


def test_sparse_evidence_lands_needs_review_with_suggested_offset(config, source):
    source.captions = (captions_vtt(), "yue")
    with stt_client(config, "sparse") as client:
        track = finished_track(client)
        assert track["lyrics_status"] == "needs_review"
        candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][0]
        assert candidate["verdict"] == "needs_review"
        assert abs(candidate["fitted_offset"] - TRUE_OFFSET) < 0.3
        assert not (config.data_dir / track["path"]).with_suffix(".lrc").exists()


def test_unrelated_transcript_rejects_all_candidates_to_missing(config, source):
    source.captions = (captions_vtt(), "yue")
    with stt_client(config, "unrelated") as client:
        track = finished_track(client)
        assert track["lyrics_status"] == "missing"
        candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][0]
        assert candidate["verdict"] == "rejected"
        assert not (config.data_dir / track["path"]).with_suffix(".lrc").exists()
