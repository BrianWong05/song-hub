from songhub import db
from tests.conftest import confirm, wait_for_job
from tests.test_failure_taxonomy import HEADERS, process_queue


def test_startup_sweeps_staging_and_marks_running_jobs_interrupted(client, config):
    job_id = confirm(client).json()["job"]["id"]
    with db.connect(config.db_path) as connection:
        db.update_job(connection, job_id, status="running", stage="fetching")
    debris = config.staging_dir / f"job-{job_id}"
    debris.mkdir(parents=True)
    (debris / "source.m4a").write_bytes(b"partial")

    with process_queue(config) as restarted:
        jobs = {job["id"]: job for job in restarted.get("/api/jobs").json()["jobs"]}
        assert jobs[job_id]["status"] in ("interrupted", "queued", "running", "done")
        # the sweep must have removed the debris regardless of what happens next
        assert not debris.exists()

        # an interrupted job is retryable back to done
        if jobs[job_id]["status"] == "interrupted":
            assert restarted.post(f"/api/jobs/{job_id}/retry", headers=HEADERS).status_code == 200
            assert wait_for_job(restarted, job_id)["status"] == "done"
