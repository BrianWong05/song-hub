from songhub import db
from tests.conftest import seed_track  # noqa: F401 — re-exported for fixtures below
from tests.test_library import seed_track_with_file

HEADERS = {"X-SongHub": "1"}

LRC_ORIGINAL = "\n".join(
    f"[00:{10 + 7 * index:05.2f}]{text}" for index, text in enumerate([
        "城市燈光在窗邊慢慢退後", "熟悉旋律陪我走過夜色", "每個路口都有新的選擇",
        "回頭一看仍然記得最初", "明天的路正在遠方等候", "我把這首歌帶上旅程",
        "讓沿途風景替心情伴奏", "下一段故事慢慢開始",
    ])
)


def seed_needs_review(config, **candidate_overrides):
    track = seed_track_with_file(config)
    with db.connect(config.db_path) as connection:
        db.update_track(connection, track["id"], lyrics_status="needs_review")
        ids = db.replace_lyrics_candidates(connection, track["id"], [{
            "source_type": "lrclib_get", "source_id": "lrclib:1",
            "synchronized": True, "original_text": LRC_ORIGINAL,
            "display_text": LRC_ORIGINAL, "converted": False,
        } | candidate_overrides])
        db.update_lyrics_candidate(connection, ids[0], verdict="needs_review",
                                   reason="部分證據吻合", applied_offset=0.5)
    return track, ids[0]


def test_lyrics_payload_includes_timed_display_lines(client, config):
    track, _ = seed_needs_review(config)
    candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][0]
    lines = candidate["lines"]
    assert lines[0] == {"time": 10.0, "text": "城市燈光在窗邊慢慢退後"}
    assert len(lines) == 8


def test_track_audio_is_served_for_the_listening_check(client, config):
    track, _ = seed_needs_review(config)
    response = client.get(f"/api/tracks/{track['id']}/audio")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == b"fake-mp3-bytes"


def test_confirming_writes_verified_lyrics_with_the_applied_offset(client, config):
    track, candidate_id = seed_needs_review(config)
    response = client.post(
        f"/api/tracks/{track['id']}/lyrics/confirm",
        json={"candidate_id": candidate_id, "offset": 2.5}, headers=HEADERS,
    )
    assert response.status_code == 200

    refreshed = client.get("/api/tracks").json()["tracks"][0]
    assert refreshed["lyrics_status"] == "verified"
    lrc = (config.data_dir / track["path"]).with_suffix(".lrc")
    content = lrc.read_text(encoding="utf-8")
    assert "[00:12.50]城市燈光在窗邊慢慢退後" in content

    candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][0]
    assert candidate["verdict"] == "verified"
    assert candidate["applied_offset"] == 2.5


def test_keep_without_lyrics_records_the_choice_and_spares_the_mp3(client, config):
    track, _ = seed_needs_review(config)
    mp3 = config.data_dir / track["path"]
    lrc = mp3.with_suffix(".lrc")
    lrc.write_text("[00:01.00]stale", encoding="utf-8")
    before = mp3.read_bytes()

    response = client.post(f"/api/tracks/{track['id']}/lyrics/keep-without", headers=HEADERS)
    assert response.status_code == 200
    refreshed = client.get("/api/tracks").json()["tracks"][0]
    assert refreshed["lyrics_status"] == "missing"
    assert refreshed["lyrics_declined"] == 1
    assert not lrc.exists()
    assert mp3.read_bytes() == before


def test_mark_missing_is_distinct_from_declining(client, config):
    track, _ = seed_needs_review(config)
    response = client.post(f"/api/tracks/{track['id']}/lyrics/mark-missing", headers=HEADERS)
    assert response.status_code == 200
    refreshed = client.get("/api/tracks").json()["tracks"][0]
    assert refreshed["lyrics_status"] == "missing"
    assert refreshed["lyrics_declined"] == 0


def seed_missing_track(config):
    track = seed_track_with_file(config)
    return track


def seed_matching_evidence(config, track, offset=2.5):
    from songhub.speech import file_sha256

    mp3 = config.data_dir / track["path"]
    observations = [
        {"start": 10 + 7 * index + offset, "end": 14 + 7 * index + offset, "text": text}
        for index, text in enumerate([
            "城市燈光在窗邊慢慢退後", "熟悉旋律陪我走過夜色", "每個路口都有新的選擇",
            "回頭一看仍然記得最初", "明天的路正在遠方等候", "我把這首歌帶上旅程",
            "讓沿途風景替心情伴奏", "下一段故事慢慢開始",
        ])
    ]
    with db.connect(config.db_path) as connection:
        db.put_stt_evidence(connection, track["video_id"], file_sha256(mp3), "fake-stt", observations)


def paste(client, track_id, text):
    return client.post(f"/api/tracks/{track_id}/lyrics/manual", json={"text": text}, headers=HEADERS)


def test_pasted_lrc_with_cached_evidence_takes_the_full_verification_path(client, config):
    track = seed_missing_track(config)
    seed_matching_evidence(config, track)
    response = paste(client, track["id"], LRC_ORIGINAL)
    assert response.status_code == 200

    refreshed = client.get("/api/tracks").json()["tracks"][0]
    assert refreshed["lyrics_status"] == "verified"  # no manual exemption — verified by evidence
    lrc = (config.data_dir / track["path"]).with_suffix(".lrc")
    assert "[00:12.50]城市燈光在窗邊慢慢退後" in lrc.read_text(encoding="utf-8")
    candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][-1]
    assert candidate["source_type"] == "manual"
    assert candidate["verdict"] == "verified"


def test_pasted_lrc_without_evidence_lands_needs_review(client, config):
    track = seed_missing_track(config)
    response = paste(client, track["id"], LRC_ORIGINAL)
    assert response.status_code == 200
    refreshed = client.get("/api/tracks").json()["tracks"][0]
    assert refreshed["lyrics_status"] == "needs_review"
    assert not (config.data_dir / track["path"]).with_suffix(".lrc").exists()


def test_pasted_plain_text_is_stored_untimed_and_stays_missing(client, config):
    track = seed_missing_track(config)
    response = paste(client, track["id"], "城市燈光在窗邊慢慢退後\n熟悉旋律陪我走過夜色")
    assert response.status_code == 200
    refreshed = client.get("/api/tracks").json()["tracks"][0]
    assert refreshed["lyrics_status"] == "missing"
    candidate = client.get(f"/api/tracks/{track['id']}/lyrics").json()["candidates"][-1]
    assert candidate["source_type"] == "manual"
    assert candidate["synchronized"] is False


def test_pasted_empty_text_is_rejected(client, config):
    track = seed_missing_track(config)
    assert paste(client, track["id"], "   ").status_code == 422


def test_confirming_an_unknown_candidate_is_rejected(client, config):
    track, _ = seed_needs_review(config)
    response = client.post(
        f"/api/tracks/{track['id']}/lyrics/confirm",
        json={"candidate_id": 9999, "offset": 0}, headers=HEADERS,
    )
    assert response.status_code == 404
