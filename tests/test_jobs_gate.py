HEADERS = {"X-SongHub": "1"}


def test_job_start_refuses_politely_without_ffmpeg(client, ffmpeg_missing):
    response = client.post("/api/jobs", headers=HEADERS)
    assert response.status_code == 503
    assert "brew install ffmpeg" in response.json()["detail"]


def test_job_start_passes_gate_with_ffmpeg(client, ffmpeg_present):
    response = client.post("/api/jobs", headers=HEADERS)
    assert response.status_code == 501
