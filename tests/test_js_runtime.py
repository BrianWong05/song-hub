from songhub import preflight
from songhub.source import JS_RUNTIMES, YtDlpProvider


def test_provider_names_every_accepted_js_runtime():
    runtimes = YtDlpProvider()._options()["js_runtimes"]
    assert set(runtimes) == set(JS_RUNTIMES)
    assert all(value == {} for value in runtimes.values())


def test_js_runtime_detected_when_present(monkeypatch):
    monkeypatch.setattr(preflight.shutil, "which", lambda name: "/usr/bin/node" if name == "node" else None)
    assert preflight.check_js_runtime() == "node"


def test_js_runtime_absent_reports_none(monkeypatch):
    monkeypatch.setattr(preflight.shutil, "which", lambda name: None)
    assert preflight.check_js_runtime() is None


def test_status_reports_the_js_runtime(client, monkeypatch):
    monkeypatch.setattr(preflight.shutil, "which", lambda name: "/opt/deno" if name == "deno" else None)
    assert client.get("/api/status").json()["js_runtime"] == "deno"
