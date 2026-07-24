import argparse
import socket
import threading
import webbrowser
from pathlib import Path

import uvicorn

from songhub.app import DEFAULT_PORT, Config, create_app
from songhub.preflight import check_ffmpeg


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((host, port)) == 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="songhub", description="Song Hub — 廣東歌收藏工具")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=Path.home() / "SongHub")
    args = parser.parse_args(argv)

    url = f"http://127.0.0.1:{args.port}"
    if port_in_use(args.port):
        print(f"Song Hub 似乎已在執行中：{url}")
        raise SystemExit(1)

    config = Config(data_dir=args.data_dir, port=args.port, open_browser=not args.no_browser)
    app = create_app(config)

    print(f"Song Hub：{url}")
    ffmpeg = check_ffmpeg()
    if ffmpeg.present:
        print(f"ffmpeg 已就緒：{ffmpeg.version}")
    else:
        print(f"找不到 ffmpeg，下載功能暫停。請先執行：{ffmpeg.install_hint}")

    if config.open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
