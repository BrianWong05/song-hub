import json
import threading
import time
import urllib.request

import pytest
import uvicorn

from songhub.app import create_app


@pytest.fixture
def live_server(config):
    config.start_worker = True
    server = uvicorn.Server(uvicorn.Config(create_app(config), host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_job_progress_streams_over_sse(live_server):
    stream = urllib.request.urlopen(f"{live_server}/api/events", timeout=20)

    body = json.dumps({"video_id": "dQw4w9WgXcQ", "title": "喜帖街", "artist": "謝安琪", "album": ""}).encode()
    request = urllib.request.Request(
        f"{live_server}/api/jobs", data=body, method="POST",
        headers={"X-SongHub": "1", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        assert response.status == 201

    event = None
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        line = stream.readline().decode()
        if line.startswith("data: "):
            event = json.loads(line[len("data: "):])
            break
    stream.close()

    assert event is not None, "no SSE event arrived"
    assert event["type"] == "job"
    assert event["status"] in ("running", "done", "failed")
    assert event["stage"] in ("checking", "fetching", "converting", "tagging", "finishing", "retry_wait", None)
