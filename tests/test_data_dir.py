import sqlite3

from songhub.db import SCHEMA_VERSION


def test_first_run_creates_library_and_database(client, config):
    assert config.library_dir.is_dir()
    assert config.db_path.is_file()
    with sqlite3.connect(config.db_path) as connection:
        version = connection.execute("SELECT version FROM schema_version").fetchone()[0]
    assert version == SCHEMA_VERSION


def test_second_run_preserves_existing_database(config, tmp_path):
    from fastapi.testclient import TestClient

    from songhub.app import create_app

    with TestClient(create_app(config), base_url="http://127.0.0.1"):
        pass
    marker = config.library_dir / "keep.txt"
    marker.write_text("keep")
    with TestClient(create_app(config), base_url="http://127.0.0.1"):
        pass
    assert marker.read_text() == "keep"
