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


def test_closing_the_broadcaster_ends_an_open_subscription():
    import asyncio

    from songhub.events import Broadcaster

    async def scenario():
        broadcaster = Broadcaster()
        stream = broadcaster.subscribe()
        pending = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0.05)  # let the generator register its queue
        broadcaster.publish({"type": "job", "id": 1})
        first = await pending

        broadcaster.close()
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        return first

    assert asyncio.run(scenario())["id"] == 1


def test_shutdown_completes_while_a_stream_is_open(config):
    """One open SSE response must not keep the process alive after Ctrl+C (#25).

    uvicorn closes the listening socket and then waits for in-flight responses,
    and an SSE response never finishes on its own.
    """
    config.start_worker = False
    app = create_app(config)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]

    stream = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/events", timeout=20)
    try:
        # exactly what the CLI's signal handler does, in order
        app.state.broadcaster.close()
        server.should_exit = True
        thread.join(timeout=15)
        assert not thread.is_alive(), "uvicorn did not exit with an SSE stream open"
    finally:
        stream.close()
        server.should_exit = True
        thread.join(timeout=10)


def test_job_progress_streams_over_sse(live_server):
    stream = urllib.request.urlopen(f"{live_server}/api/events", timeout=20)

    body = json.dumps({"source_ref": "youtube:dQw4w9WgXcQ", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
         "title": "喜帖街", "artist": "謝安琪", "album": ""}).encode()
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
