from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from songhub.db import init_db
from songhub.preflight import check_ffmpeg
from songhub.security import add_security_middleware

STATIC_DIR = Path(__file__).parent / "static"
DEFAULT_PORT = 8356


@dataclass
class Config:
    data_dir: Path
    port: int = DEFAULT_PORT
    open_browser: bool = True
    allowed_hosts: frozenset[str] = field(default_factory=lambda: frozenset({"localhost", "127.0.0.1"}))

    @property
    def library_dir(self) -> Path:
        return self.data_dir / "library"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "songhub.db"


def create_app(config: Config) -> FastAPI:
    config.library_dir.mkdir(parents=True, exist_ok=True)
    init_db(config.db_path)

    app = FastAPI(title="Song Hub")
    add_security_middleware(app, config.allowed_hosts)

    @app.get("/")
    def shell() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/status")
    def status() -> dict[str, object]:
        ffmpeg = check_ffmpeg()
        return {
            "app": "songhub",
            "ffmpeg": {
                "present": ffmpeg.present,
                "version": ffmpeg.version,
                "install_hint": ffmpeg.install_hint,
            },
        }

    @app.post("/api/jobs", status_code=501)
    def create_job() -> dict[str, str]:
        ffmpeg = check_ffmpeg()
        if not ffmpeg.present:
            raise HTTPException(status_code=503, detail=f"找不到 ffmpeg，無法開始下載。請先執行：{ffmpeg.install_hint}")
        # ponytail: placeholder until ticket #16 implements Download Jobs
        return {"detail": "尚未實作"}

    return app
