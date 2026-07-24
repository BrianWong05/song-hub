from fastapi.testclient import TestClient

from songhub import db
from songhub.app import create_app
from tests.conftest import confirm, start_worker_client, wait_for_job
from tests.test_failure_taxonomy import HEADERS


def test_startup_sweeps_staging_and_marks_running_jobs_interrupted(client, config):
    job_id = confirm(client).json()["job"]["id"]
    with db.connect(config.db_path) as connection:
        db.update_job(connection, job_id, status="running", stage="fetching")
    debris = config.staging_dir / f"job-{job_id}"
    debris.mkdir(parents=True)
    (debris / "source.m4a").write_bytes(b"partial")

    # restart with the worker OFF: recovery must not resume the job mid-flight
    with TestClient(create_app(config), base_url="http://127.0.0.1") as restarted:
        job = {j["id"]: j for j in restarted.get("/api/jobs").json()["jobs"]}[job_id]
        assert job["status"] == "interrupted"
        assert not debris.exists()

    # an interrupted job is retryable back to done once the worker runs
    with start_worker_client(config) as worker_client:
        assert worker_client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS).status_code == 200
        assert wait_for_job(worker_client, job_id)["status"] == "done"
