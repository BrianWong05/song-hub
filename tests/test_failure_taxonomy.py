import pytest

from songhub.source import SourceThrottled, ToolingOutdated, UnsupportedSource, VideoNotFound
from tests.conftest import confirm, start_worker_client, wait_for_job
from tests.fake_source import make_result

HEADERS = {"X-SongHub": "1"}



def queue_job(client):
    return confirm(client).json()["job"]["id"]


def test_transient_failure_retries_then_parks_retryable(client, config, source):
    job_id = queue_job(client)
    source.fetch_error = SourceThrottled("bot check")
    with start_worker_client(config) as worker_client:
        job = wait_for_job(worker_client, job_id)
    assert job["status"] == "failed"
    assert job["category"] == "transient"
    assert job["attempts"] == 3  # first try + two auto-retries
    assert "稍後可重試" in job["detail"]
    assert "bot check" in job["error_output"]


def test_transient_failure_can_be_retried_manually_to_success(client, config, source):
    job_id = queue_job(client)
    source.fetch_error = SourceThrottled("bot check")
    with start_worker_client(config) as worker_client:
        assert wait_for_job(worker_client, job_id)["status"] == "failed"
        source.fetch_error = None
        response = worker_client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS)
        assert response.status_code == 200
        job = wait_for_job(worker_client, job_id)
    assert job["status"] == "done"
    assert job["error_output"] is None  # no stale failure disclosure after success


def test_source_gone_fails_permanently(client, config, source):
    job_id = queue_job(client)
    source.fetch_error = VideoNotFound("youtube:dQw4w9WgXcQ")
    with start_worker_client(config) as worker_client:
        job = wait_for_job(worker_client, job_id)
        assert job["status"] == "failed"
        assert job["category"] == "source_gone"
        assert job["attempts"] == 1
        assert worker_client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS).status_code == 409


def test_an_unusable_audio_source_is_out_of_scope_and_never_retried(client, config, source):
    """ADR 0002 — retrying a source yt-dlp cannot serve never succeeds."""
    job_id = queue_job(client)
    source.fetch_error = UnsupportedSource("https://example.com/whatever.mp4")
    with start_worker_client(config) as worker_client:
        job = wait_for_job(worker_client, job_id)
        assert job["status"] == "failed"
        assert job["category"] == "out_of_scope"
        assert job["attempts"] == 1
        assert worker_client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS).status_code == 409


def test_tooling_outdated_prescribes_the_update_path(client, config, source):
    job_id = queue_job(client)
    source.fetch_error = ToolingOutdated("Unable to extract player response")
    with start_worker_client(config) as worker_client:
        job = wait_for_job(worker_client, job_id)
    assert job["category"] == "outdated"
    assert "git pull" in job["detail"]
    assert "Unable to extract" in job["error_output"]


def test_video_turned_ineligible_fails_out_of_scope(client, config, source):
    job_id = queue_job(client)
    source.videos["youtube:dQw4w9WgXcQ"] = make_result(age_restricted=True)
    with start_worker_client(config) as worker_client:
        job = wait_for_job(worker_client, job_id)
    assert job["status"] == "failed"
    assert job["category"] == "out_of_scope"
    assert "年齡限制" in job["detail"]


@pytest.mark.parametrize("source", [[make_result(duration_seconds=None)]], indirect=True)
def test_failure_never_leaves_partial_files(client, config, source):
    job_id = queue_job(client)
    source.fetch_error = ToolingOutdated("boom")
    with start_worker_client(config) as worker_client:
        wait_for_job(worker_client, job_id)
    staging = config.data_dir / "staging"
    assert not staging.exists() or not any(staging.iterdir())
    assert not any(config.library_dir.rglob("*.mp3"))
