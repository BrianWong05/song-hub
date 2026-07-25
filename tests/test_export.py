import time

from songhub import db, export
from songhub.export import copy_pair_verified, plan_export, run_export
from tests.test_library import seed_track_with_file

HEADERS = {"X-SongHub": "1"}


def seed_two_tracks(config):
    verified = seed_track_with_file(config, source_ref="youtube:dQw4w9WgXcQ", title="喜帖街", lrc=True)
    plain = seed_track_with_file(config, source_ref="youtube:live4w9WgXc", title="年度之歌")
    with db.connect(config.db_path) as connection:
        db.update_track(connection, verified["id"], lyrics_status="verified")
    return verified, plain


def wait_export(client, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = client.get("/api/export/status").json()
        if not snapshot["running"]:
            return snapshot
        time.sleep(0.05)
    raise AssertionError("export still running")


def start_run(client, volume, track_ids, decisions=None):
    response = client.post("/api/export/run", json={
        "volume_id": volume.id, "track_ids": track_ids, "decisions": decisions or {},
    }, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response


def test_export_lands_pairs_and_notes_lyricless(client, config, volumes, tmp_path):
    verified, plain = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    start_run(client, volume, [verified["id"], plain["id"]])
    snapshot = wait_export(client)

    statuses = {item["track_id"]: item["status"] for item in snapshot["items"]}
    assert statuses == {verified["id"]: "exported", plain["id"]: "exported"}
    lyricless = {item["track_id"]: item["lyricless"] for item in snapshot["items"]}
    assert lyricless == {verified["id"]: False, plain["id"]: True}

    base = volume.mount_path / "SongHub" / "謝安琪"
    assert (base / "謝安琪 - 喜帖街.mp3").read_bytes() == b"fake-mp3-bytes"
    assert (base / "謝安琪 - 喜帖街.lrc").is_file()
    assert (base / "謝安琪 - 年度之歌.mp3").is_file()
    assert not (base / "謝安琪 - 年度之歌.lrc").exists()
    assert not list(volume.mount_path.rglob(".songhub-tmp-*"))


def test_second_export_skips_identical_pairs(client, config, volumes, tmp_path):
    verified, plain = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    start_run(client, volume, [verified["id"], plain["id"]])
    wait_export(client)
    start_run(client, volume, [verified["id"], plain["id"]])
    snapshot = wait_export(client)
    assert {item["status"] for item in snapshot["items"]} == {"already"}


def test_conflicts_are_reported_then_skipped_or_replaced(client, config, volumes, tmp_path):
    verified, _ = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    foreign = volume.mount_path / "SongHub" / "謝安琪" / "謝安琪 - 喜帖街.mp3"
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(b"someone-elses-bytes")

    plan = client.post("/api/export/plan", json={
        "volume_id": volume.id, "track_ids": [verified["id"]],
    }, headers=HEADERS).json()
    assert plan["items"][0]["action"] == "conflict"

    start_run(client, volume, [verified["id"]])  # no decision -> skip
    snapshot = wait_export(client)
    assert snapshot["items"][0]["status"] == "skipped"
    assert foreign.read_bytes() == b"someone-elses-bytes"  # never deleted or touched

    start_run(client, volume, [verified["id"]], decisions={str(verified["id"]): "replace"})
    snapshot = wait_export(client)
    assert snapshot["items"][0]["status"] == "replaced"
    assert foreign.read_bytes() == b"fake-mp3-bytes"


def test_stale_stems_are_flagged_never_touched(client, config, volumes, tmp_path):
    verified, _ = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    stale = volume.mount_path / "SongHub" / "謝安琪" / "謝安琪 - 舊名字.mp3"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")

    plan = client.post("/api/export/plan", json={
        "volume_id": volume.id, "track_ids": [verified["id"]],
    }, headers=HEADERS).json()
    assert plan["possibly_stale"] == ["SongHub/謝安琪/謝安琪 - 舊名字.mp3"]
    start_run(client, volume, [verified["id"]])
    wait_export(client)
    assert stale.read_bytes() == b"old"


def test_preflight_refuses_with_shortfall(client, config, volumes, tmp_path):
    verified, _ = seed_two_tracks(config)
    volume = volumes.add(tmp_path, free=3)
    response = client.post("/api/export/run", json={
        "volume_id": volume.id, "track_ids": [verified["id"]], "decisions": {},
    }, headers=HEADERS)
    assert response.status_code == 422
    assert "不足" in response.json()["detail"]


def test_unsupported_filesystem_is_refused(client, config, volumes, tmp_path):
    verified, _ = seed_two_tracks(config)
    volume = volumes.add(tmp_path, filesystem="APFS")
    response = client.post("/api/export/plan", json={
        "volume_id": volume.id, "track_ids": [verified["id"]],
    }, headers=HEADERS)
    assert response.status_code == 422
    assert "格式化" in response.json()["detail"]


def test_device_loss_aborts_and_leaves_rest_not_attempted(client, config, volumes, tmp_path, monkeypatch):
    verified, plain = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    real_pair = copy_pair_verified
    calls = {"n": 0}

    def flaky_pair(mp3_source, mp3_dest, lrc_source, on_stage):
        calls["n"] += 1
        if calls["n"] > 1:  # first track's pair succeeds, then the stick vanishes
            raise OSError(19, "No such device")
        real_pair(mp3_source, mp3_dest, lrc_source, on_stage)

    monkeypatch.setattr(export, "copy_pair_verified", flaky_pair)
    start_run(client, volume, [verified["id"], plain["id"]])
    snapshot = wait_export(client)
    statuses = {item["track_id"]: item["status"] for item in snapshot["items"]}
    assert statuses[verified["id"]] == "exported"
    assert statuses[plain["id"]] == "failed"
    assert "匯出中斷" in snapshot["error"]


def test_mid_run_disk_full_aborts_with_honest_detail(client, config, volumes, tmp_path, monkeypatch):
    verified, plain = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    real_pair = export.copy_pair_verified
    calls = {"n": 0}

    def full_disk_copy(mp3_source, mp3_dest, lrc_source, on_stage):
        calls["n"] += 1
        if calls["n"] > 1:
            raise OSError(28, "No space left on device")
        real_pair(mp3_source, mp3_dest, lrc_source, on_stage)

    monkeypatch.setattr(export, "copy_pair_verified", full_disk_copy)
    start_run(client, volume, [verified["id"], plain["id"]])
    snapshot = wait_export(client)
    statuses = {item["track_id"]: item["status"] for item in snapshot["items"]}
    assert statuses[plain["id"]] == "failed"
    assert "匯出中斷" in snapshot["error"]
    assert not list(volume.mount_path.rglob(".songhub-tmp-*"))


def test_lrc_verify_failure_leaves_no_final_named_mp3(config, volumes, tmp_path, monkeypatch):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    db.init_db(config.db_path)
    verified, _ = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    real_sha = export.file_sha256

    def lrc_lies(path):
        if path.suffix == ".lrc" and ".songhub-tmp-" in path.name:
            return "bogus"  # every LRC temp verification fails
        return real_sha(path)

    monkeypatch.setattr(export, "file_sha256", lrc_lies)
    state = plan_export(config, volume, [verified["id"]])
    state.running = True
    run_export(config, volume, state, {}, lambda event: None)

    assert state.items[0]["status"] == "failed"
    dest_dir = volume.mount_path / "SongHub" / "謝安琪"
    assert not (dest_dir / "謝安琪 - 喜帖街.mp3").exists()  # pair staged as a unit
    assert not list(volume.mount_path.rglob(".songhub-tmp-*"))


def test_eject_reports_os_confirmation(client, config, volumes, tmp_path):
    volume = volumes.add(tmp_path)
    ok = client.post("/api/export/eject", json={"volume_id": volume.id}, headers=HEADERS)
    assert ok.json() == {"ejected": True}
    assert volumes.ejected == [volume.id]

    volumes.eject_result = False
    refused = client.post("/api/export/eject", json={"volume_id": volume.id}, headers=HEADERS)
    assert refused.json() == {"ejected": False}


def test_verify_mismatch_retries_once_then_succeeds(tmp_path, monkeypatch):
    source = tmp_path / "src.mp3"
    source.write_bytes(b"payload")
    dest = tmp_path / "stick" / "out.mp3"
    real_sha = export.file_sha256
    calls = {"n": 0}

    def flaky_sha(path):
        calls["n"] += 1
        if calls["n"] == 2:  # first temp verification lies
            return "bogus"
        return real_sha(path)

    monkeypatch.setattr(export, "file_sha256", flaky_sha)
    copy_pair_verified(source, dest, None, lambda stage: None)
    assert dest.read_bytes() == b"payload"
    assert calls["n"] >= 3  # source + failed verify + retry verify


def test_cancel_between_files_leaves_no_debris(config, volumes, tmp_path):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    db.init_db(config.db_path)
    verified, plain = seed_two_tracks(config)
    volume = volumes.add(tmp_path)
    state = plan_export(config, volume, [verified["id"], plain["id"]])
    state.running = True

    def publish(event):
        if event.get("stage") == "done":
            state.cancel.set()  # cancel after the first track completes

    run_export(config, volume, state, {}, publish)
    statuses = [item["status"] for item in state.items]
    assert statuses == ["exported", "not_attempted"]
    assert not list(volume.mount_path.rglob(".songhub-tmp-*"))
