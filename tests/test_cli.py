import socket

import pytest

from songhub.cli import main, port_in_use


def test_launch_on_busy_port_reports_already_running(capsys, tmp_path):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        with pytest.raises(SystemExit) as excinfo:
            main(["--port", str(port), "--no-browser", "--data-dir", str(tmp_path)])
        assert excinfo.value.code == 1
        output = capsys.readouterr().out
        assert "已在執行中" in output
        assert f"http://127.0.0.1:{port}" in output


def test_local_ip_is_ip_shaped_or_none():
    from songhub.cli import local_ip

    address = local_ip()
    assert address is None or address.count(".") == 3


def test_free_port_is_not_reported_in_use():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    assert port_in_use(free_port) is False
