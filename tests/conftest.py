import pytest
from fastapi.testclient import TestClient

from songhub.app import Config, create_app


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path)


@pytest.fixture
def client(config):
    with TestClient(create_app(config), base_url="http://127.0.0.1") as client:
        yield client
