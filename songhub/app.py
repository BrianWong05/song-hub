import asyncio
import contextlib
import json
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from songhub import db
from songhub.db import init_db
from songhub.events import Broadcaster
from songhub.metadata import prefill, titles_look_similar
from songhub.preflight import check_ffmpeg
from songhub.security import add_security_middleware
from songhub.worker import Worker
from songhub.source import (
    SearchResult,
    SourceProvider,
    SourceThrottled,
    VideoNotFound,
    YtDlpProvider,
    ineligible_reason,
    is_long_video,
)
from songhub.urls import VIDEO_ID_RE, UnsupportedUrl, parse_pasted_url

VIDEO_GONE_DETAIL = "找不到這部影片，可能已被移除或設為私人。"
SOURCE_THROTTLED_DETAIL = "YouTube 暫時限制了這部電腦的查詢，請稍後再試。"

STATIC_DIR = Path(__file__).parent / "static"
DEFAULT_PORT = 8356


class JobRequest(BaseModel):
    video_id: str = Field(pattern=VIDEO_ID_RE.pattern)
    title: str
    artist: str
    album: str = ""

    @field_validator("title", "artist")
    @classmethod
    def require_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必填欄位不可空白")
        return value

    @field_validator("album")
    @classmethod
    def strip_album(cls, value: str) -> str:
        return value.strip()


@dataclass
class Config:
    data_dir: Path
    allowed_hosts: frozenset[str] = field(default_factory=lambda: frozenset({"localhost", "127.0.0.1"}))
    source_provider: SourceProvider | None = None
    retry_backoff_seconds: tuple[float, ...] = (10.0, 60.0)
    start_worker: bool = True

    @property
    def library_dir(self) -> Path:
        return self.data_dir / "library"

    @property
    def staging_dir(self) -> Path:
        return self.data_dir / "staging"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "songhub.db"


def create_app(config: Config) -> FastAPI:
    config.library_dir.mkdir(parents=True, exist_ok=True)
    init_db(config.db_path)

    source = config.source_provider or YtDlpProvider()
    broadcaster = Broadcaster()
    worker = Worker(config, source, broadcaster)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # crash/shutdown recovery: staging debris and running jobs
        shutil.rmtree(config.staging_dir, ignore_errors=True)
        with db.connect(config.db_path) as connection:
            db.mark_running_jobs_interrupted(connection)
        task = asyncio.create_task(worker.run()) if config.start_worker else None
        yield
        if task is not None:
            worker.cancel.set()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        with db.connect(config.db_path) as connection:
            db.mark_running_jobs_interrupted(connection)

    app = FastAPI(title="Song Hub", lifespan=lifespan)
    add_security_middleware(app, config.allowed_hosts)

    def result_payload(result: SearchResult) -> dict[str, object]:
        reason = ineligible_reason(result)
        suggested = prefill(result)
        with db.connect(config.db_path) as connection:
            existing = db.find_track(connection, result.video_id)
            similar = [
                {"id": track["id"], "title": track["title"], "artist": track["artist"]}
                for track in db.list_tracks(connection)
                if track["video_id"] != result.video_id and titles_look_similar(suggested["title"], track["title"])
            ]
        return {
            "in_library_track_id": existing["id"] if existing else None,
            "similar_in_library": similar,
            "video_id": result.video_id,
            "title": result.title,
            "channel": result.channel,
            "duration_seconds": result.duration_seconds,
            "thumbnail_url": result.thumbnail_url,
            "eligible": reason is None,
            "ineligible_reason": reason,
            "long_video_warning": is_long_video(result),
            "prefill": suggested,
        }

    @app.get("/")
    def shell() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/status")
    def status() -> dict[str, object]:
        return {"app": "songhub", "ffmpeg": asdict(check_ffmpeg())}

    @app.get("/api/search")
    def search(q: str) -> dict[str, object]:
        try:
            video_id = parse_pasted_url(q)
        except UnsupportedUrl:
            raise HTTPException(status_code=400, detail="無法辨識的連結。請貼上公開 YouTube 影片連結，或輸入歌名、歌手搜尋。")
        try:
            if video_id is not None:
                results = [source.video_info(video_id)]
            else:
                results = source.search(q)
        except VideoNotFound:
            raise HTTPException(status_code=404, detail=VIDEO_GONE_DETAIL)
        except SourceThrottled:
            raise HTTPException(status_code=503, detail=SOURCE_THROTTLED_DETAIL)
        return {"results": [result_payload(result) for result in results]}

    @app.post("/api/jobs", status_code=201)
    def create_job(request: JobRequest) -> dict[str, object]:
        ffmpeg = check_ffmpeg()
        if not ffmpeg.present:
            raise HTTPException(status_code=503, detail=f"找不到 ffmpeg，無法開始下載。請先執行：{ffmpeg.install_hint}")
        try:
            info = source.video_info(request.video_id)
        except VideoNotFound:
            raise HTTPException(status_code=404, detail=VIDEO_GONE_DETAIL)
        except SourceThrottled:
            # ponytail: throttled metadata fetch queues anyway — the job-run
            # re-check (#17) is the enforcing eligibility gate.
            info = None
        if info is not None:
            reason = ineligible_reason(info)
            if reason is not None:
                raise HTTPException(status_code=422, detail=reason)
        with db.connect(config.db_path) as connection:
            if db.find_track(connection, request.video_id):
                raise HTTPException(status_code=409, detail="這個影片已在曲庫，無需重新下載。")
            if db.find_active_job(connection, request.video_id):
                raise HTTPException(status_code=409, detail="這個影片已在佇列中。")
            job = db.insert_job(connection, request.video_id, request.title, request.artist, request.album)
        worker.nudge.set()
        return {"job": job}

    @app.get("/api/jobs")
    def jobs() -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            return {"jobs": db.list_jobs(connection)}

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: int) -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            job = db.get_job(connection, job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="找不到這項下載工作。")
            retryable = job["status"] == "interrupted" or (
                job["status"] == "failed" and job["category"] == "transient"
            )
            if not retryable:
                raise HTTPException(status_code=409, detail="這項工作目前無法重試。")
            db.update_job(
                connection, job_id, status="queued", stage=None,
                category=None, detail=None, error_output=None, attempts=0,
            )
            job = db.get_job(connection, job_id)
        worker.nudge.set()
        return {"job": job}

    @app.get("/api/events")
    async def events() -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            async for event in broadcaster.subscribe():
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    return app
