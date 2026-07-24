from tests.conftest import install_fake_tool


def test_status_reports_ffmpeg_version_when_present(client, ffmpeg_present):
    status = client.get("/api/status").json()
    assert status["ffmpeg"]["present"] is True
    assert "7.1-test" in status["ffmpeg"]["version"]
    assert status["ffmpeg"]["install_hint"] is None


def test_status_reports_missing_ffmpeg_with_install_hint(client, ffmpeg_missing):
    status = client.get("/api/status").json()
    assert status["ffmpeg"]["present"] is False
    assert status["ffmpeg"]["version"] is None
    assert status["ffmpeg"]["install_hint"] == "brew install ffmpeg"


def test_ffmpeg_alone_without_ffprobe_is_not_enough(client, tmp_path, monkeypatch):
    bindir = tmp_path / "ffmpeg-only-bin"
    bindir.mkdir()
    install_fake_tool(bindir, "ffmpeg", "ffmpeg version 7.1-test")
    monkeypatch.setenv("PATH", str(bindir))

    status = client.get("/api/status").json()
    assert status["ffmpeg"]["present"] is False
