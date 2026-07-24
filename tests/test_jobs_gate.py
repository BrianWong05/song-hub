from tests.test_status import fake_tool

HEADERS = {"X-SongHub": "1"}


def test_job_start_refuses_politely_without_ffmpeg(client, monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    response = client.post("/api/jobs", headers=HEADERS)
    assert response.status_code == 503
    assert "brew install ffmpeg" in response.json()["detail"]


def test_job_start_passes_gate_with_ffmpeg(client, monkeypatch, tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "ffmpeg", "ffmpeg version 7.1-test")
    fake_tool(bindir, "ffprobe", "ffprobe version 7.1-test")
    monkeypatch.setenv("PATH", str(bindir))

    response = client.post("/api/jobs", headers=HEADERS)
    assert response.status_code == 501
