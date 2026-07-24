import stat

import pytest
from fastapi.testclient import TestClient

from songhub.app import Config, create_app
from tests.fake_source import FakeSourceProvider


@pytest.fixture
def source(request):
    return FakeSourceProvider(getattr(request, "param", None))


@pytest.fixture
def config(tmp_path, source):
    return Config(data_dir=tmp_path / "home", source_provider=source)


@pytest.fixture
def client(config):
    with TestClient(create_app(config), base_url="http://127.0.0.1") as client:
        yield client


def install_fake_tool(directory, name, version_line):
    path = directory / name
    path.write_text(f'#!/bin/sh\necho "{version_line}"\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def ffmpeg_present(tmp_path, monkeypatch):
    bindir = tmp_path / "fake-bin"
    bindir.mkdir()
    install_fake_tool(bindir, "ffmpeg", "ffmpeg version 7.1-test")
    install_fake_tool(bindir, "ffprobe", "ffprobe version 7.1-test")
    monkeypatch.setenv("PATH", str(bindir))
    return bindir


@pytest.fixture
def ffmpeg_missing(tmp_path, monkeypatch):
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
