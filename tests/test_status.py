import os
import stat


def fake_tool(directory, name, version_line):
    path = directory / name
    path.write_text(f'#!/bin/sh\necho "{version_line}"\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_status_reports_ffmpeg_version_when_present(client, tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "ffmpeg", "ffmpeg version 7.1-test")
    fake_tool(bindir, "ffprobe", "ffprobe version 7.1-test")
    monkeypatch.setenv("PATH", str(bindir))

    status = client.get("/api/status").json()
    assert status["ffmpeg"]["present"] is True
    assert "7.1-test" in status["ffmpeg"]["version"]
    assert status["ffmpeg"]["install_hint"] is None


def test_status_reports_missing_ffmpeg_with_install_hint(client, monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    status = client.get("/api/status").json()
    assert status["ffmpeg"]["present"] is False
    assert status["ffmpeg"]["version"] is None
    assert status["ffmpeg"]["install_hint"] == "brew install ffmpeg"


def test_ffprobe_alone_is_not_enough(client, tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "ffmpeg", "ffmpeg version 7.1-test")
    monkeypatch.setenv("PATH", str(bindir))

    status = client.get("/api/status").json()
    assert status["ffmpeg"]["present"] is False
