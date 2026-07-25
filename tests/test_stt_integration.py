import sys
import time
from pathlib import Path

from songhub import db
from tests.conftest import confirm, start_worker_client, wait_for_job
from tests.test_lyrics_resolution import CAPTIONS_VTT

FAKE = str(Path(__file__).parent / "fake_stt.py")


def stt_client(config, mode):
    """Client whose app booted with the scripted STT worker enabled."""
    config.stt_enabled = True
    config.stt_worker_cmd = [sys.executable, FAKE, mode]
    return start_worker_client(config)


def test_status_reports_stt_off_when_disabled(client):
    status = client.get("/api/status").json()
    assert status["stt"]["status"] == "off"


def test_pipeline_gathers_and_caches_evidence(config, source):
    source.captions = (CAPTIONS_VTT, "yue")
    with stt_client(config, "ok") as client:
        job_id = confirm(client).json()["job"]["id"]
        assert wait_for_job(client, job_id)["status"] == "done"

        with db.connect(config.db_path) as connection:
            row = connection.execute("SELECT * FROM stt_evidence WHERE source_ref = 'youtube:dQw4w9WgXcQ'").fetchone()
        assert row is not None
        assert "城市燈光在窗邊慢慢退後" in row["observations"]

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            stt = client.get("/api/status").json()["stt"]
            if stt["status"] == "ready":
                break
            time.sleep(0.05)
        assert stt["status"] == "ready"
        assert stt["model"] == "fake-stt"


def test_no_evidence_gathered_without_synchronized_candidates(config, source):
    # no captions, offline catalog finds nothing -> resolution missing
    with stt_client(config, "ok") as client:
        job_id = confirm(client).json()["job"]["id"]
        assert wait_for_job(client, job_id)["status"] == "done"
    with db.connect(config.db_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM stt_evidence").fetchone()[0]
    assert count == 0


def test_dead_stt_worker_degrades_and_affects_nothing_else(config, source):
    source.captions = (CAPTIONS_VTT, "yue")
    with stt_client(config, "dead") as client:
        job_id = confirm(client).json()["job"]["id"]
        job = wait_for_job(client, job_id)
        assert job["status"] == "done"
        track = client.get("/api/tracks").json()["tracks"][0]
    assert track["lyrics_status"] == "needs_review"  # candidates intact, no evidence
    with db.connect(config.db_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM stt_evidence").fetchone()[0]
    assert count == 0
