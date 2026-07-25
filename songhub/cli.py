import argparse
import getpass
import socket
import threading
import webbrowser
from pathlib import Path
from types import FrameType

import uvicorn
from fastapi import FastAPI

from songhub.app import DEFAULT_PORT, Config, create_app
from songhub.events import Broadcaster
from songhub.preflight import check_ffmpeg


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((host, port)) == 0


def local_ip() -> str | None:
    # ponytail: default-route trick — on VPN/multi-homed machines this can
    # pick the wrong interface; enumerate interfaces if that ever bites
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))  # UDP connect sends no packets
            address: str = probe.getsockname()[0]
            return address
    except OSError:
        return None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="songhub", description="Song Hub — 廣東歌收藏工具")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--lan", action="store_true",
                        help="這次啟動開放給家中 Wi-Fi（可選密碼，不會儲存）")
    parser.add_argument("--data-dir", type=Path, default=Path.home() / "SongHub")
    args = parser.parse_args(argv)

    url = f"http://127.0.0.1:{args.port}"
    if port_in_use(args.port):
        print(f"Song Hub 似乎已在執行中：{url}")
        raise SystemExit(1)

    config = Config(data_dir=args.data_dir)
    bind_host = "127.0.0.1"
    if args.lan:
        try:
            password = getpass.getpass("為 LAN 存取設定密碼（直接按 Enter 略過）：")
        except EOFError:
            print("無法讀取密碼輸入 — --lan 需要互動式終端機。", flush=True)
            raise SystemExit(1)
        address = local_ip()
        config = Config(
            data_dir=args.data_dir,
            lan_enabled=True,
            lan_password=password or None,
            allowed_hosts=config.allowed_hosts | frozenset({address} if address else set()),
        )
        bind_host = "0.0.0.0"
        if address:
            print(f"LAN 網址（在手機輸入）：http://{address}:{args.port}", flush=True)
        if password:
            print("已設定密碼；其他裝置開啟時需要登入。關閉程式後所有登入即失效。", flush=True)
        else:
            print("⚠️  未設定密碼：同一 Wi-Fi 上的任何人都能控制 Song Hub。", flush=True)
    app = create_app(config)

    print(f"Song Hub：{url}", flush=True)
    ffmpeg = check_ffmpeg()
    if ffmpeg.present:
        print(f"ffmpeg 已就緒：{ffmpeg.version}", flush=True)
    else:
        print(f"找不到 ffmpeg，下載功能暫停。請先執行：{ffmpeg.install_hint}", flush=True)

    if not args.no_browser:
        timer = threading.Timer(0.8, webbrowser.open, [url])
        timer.daemon = True
        timer.start()
    serve(app, host=bind_host, port=args.port)


def serve(app: FastAPI, *, host: str, port: int) -> None:
    """Run uvicorn, releasing the SSE streams when a signal arrives.

    Without this, Ctrl+C closes the listening socket and then waits forever for
    the open `/api/events` responses, which never finish on their own.
    """
    broadcaster: Broadcaster = app.state.broadcaster

    class Server(uvicorn.Server):
        def handle_exit(self, sig: int, frame: FrameType | None) -> None:
            broadcaster.close()
            super().handle_exit(sig, frame)

    Server(uvicorn.Config(app, host=host, port=port, log_level="warning")).run()
