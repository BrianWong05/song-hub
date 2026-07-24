from tests.test_jobs import confirm


def test_job_start_refuses_politely_without_ffmpeg(client, ffmpeg_missing):
    response = confirm(client)
    assert response.status_code == 503
    assert "brew install ffmpeg" in response.json()["detail"]
