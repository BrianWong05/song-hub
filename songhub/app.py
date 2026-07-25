import asyncio
import contextlib
import json
import secrets
import shutil
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from songhub import db
from songhub.db import init_db
from songhub.events import Broadcaster
from songhub.export_api import create_export_router
from songhub.filenames import safe_component, stem, unique_path
from songhub.lyrics import format_lrc
from songhub.metadata import prefill, titles_look_similar
from songhub.pipeline import read_embedded_art, tag_mp3
from songhub.preflight import check_ffmpeg, check_js_runtime
from songhub.resolver import LyricsCatalog, candidate_display_lines, manual_candidate
from songhub.security import add_security_middleware
from songhub.session import (
    PROFILE_DIRNAME,
    CdpSessionCapturer,
    SessionCapturer,
    YoutubeSession,
)
from songhub.speech import ANALYSIS_TIMEOUT_SECONDS, SpeechAligner, file_sha256, gather_evidence
from songhub.source import (
    SOURCE_REF_RE,
    NotARecording,
    SearchResult,
    SourceProvider,
    SourceThrottled,
    UnsupportedSource,
    VideoNotFound,
    YtDlpProvider,
    ineligible_reason,
    is_long_video,
    looks_like_bot_check,
)
from songhub.urls import UnsupportedUrl, as_url
from songhub.volumes import RealVolumeGateway, VolumeGateway
from songhub.worker import Worker, verify_and_store

VIDEO_GONE_DETAIL = "找不到這個錄音，可能已被移除或設為私人。"
UNSUPPORTED_SOURCE_DETAIL = "這個網站不支援，無法從它下載音樂。"
NOT_A_RECORDING_DETAIL = "這個連結是播放清單或頻道，請貼上單一首歌的連結。"
SOURCE_THROTTLED_DETAIL = "YouTube 暫時限制了這部電腦的查詢，請稍後再試。"

STATIC_DIR = Path(__file__).parent / "static"
DEFAULT_PORT = 8356


class MetadataFields(BaseModel):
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


class JobRequest(MetadataFields):
    source_ref: str = Field(pattern=SOURCE_REF_RE.pattern)
    url: str


class ConfirmRequest(BaseModel):
    candidate_id: int
    offset: float = 0.0


class LoginRequest(BaseModel):
    password: str


class ManualLyricsRequest(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("請先貼上歌詞內容")
        return value


@dataclass
class Config:
    data_dir: Path
    allowed_hosts: frozenset[str] = field(default_factory=lambda: frozenset({"localhost", "127.0.0.1"}))
    source_provider: SourceProvider | None = None
    retry_backoff_seconds: tuple[float, ...] = (10.0, 60.0)
    start_worker: bool = True
    lyrics_catalog: "LyricsCatalog | None" = None
    stt_enabled: bool = True
    stt_worker_cmd: list[str] | None = None
    stt_timeout: float = ANALYSIS_TIMEOUT_SECONDS
    stt_restart_backoffs: tuple[float, ...] = (1.0, 5.0, 30.0)
    volume_gateway: VolumeGateway | None = None
    session_capturer: SessionCapturer | None = None
    lan_enabled: bool = False
    lan_password: str | None = None  # per-launch only, never persisted (#9)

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

    session = YoutubeSession(
        config.data_dir,
        config.session_capturer or CdpSessionCapturer(config.data_dir / PROFILE_DIRNAME),
    )
    source = config.source_provider or YtDlpProvider(cookiefile=lambda: session.cookiefile)
    broadcaster = Broadcaster()
    aligner = SpeechAligner(worker_cmd=config.stt_worker_cmd,
                            restart_backoffs=config.stt_restart_backoffs)
    worker = Worker(config, source, broadcaster, aligner, session)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # crash/shutdown recovery: staging debris and running jobs
        shutil.rmtree(config.staging_dir, ignore_errors=True)
        with db.connect(config.db_path) as connection:
            db.mark_running_jobs_interrupted(connection)
        if config.stt_enabled:
            aligner.start()  # eager warm-up at boot
        task = asyncio.create_task(worker.run()) if config.start_worker else None
        yield
        session.close()  # a sign-in window outlives its daemon thread otherwise
        aligner.shutdown()
        if task is not None:
            worker.cancel.set()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        with db.connect(config.db_path) as connection:
            db.mark_running_jobs_interrupted(connection)

    app = FastAPI(title="Song Hub", lifespan=lifespan)
    # the CLI ends the streams from its signal handler; uvicorn will not exit
    # while an SSE response is still open
    app.state.broadcaster = broadcaster
    # per-launch session token: process exit invalidates every session (#9)
    session_token = secrets.token_urlsafe(32)
    auth_required = config.lan_enabled and config.lan_password is not None

    def timing_safe_equals(a: str, b: str) -> bool:
        # compare_digest raises TypeError on non-ASCII str — encode first
        return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))

    @app.middleware("http")
    async def require_login(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not auth_required or request.url.path in ("/login", "/api/login"):
            return await call_next(request)
        cookie = request.cookies.get("songhub_session", "")
        if cookie and timing_safe_equals(cookie, session_token):
            return await call_next(request)
        if request.url.path.startswith("/api/"):
            return JSONResponse(status_code=401, content={"detail": "請先登入。"})
        return RedirectResponse("/login")

    # added after the auth middleware so the Host/Origin checks run outermost
    add_security_middleware(app, config.allowed_hosts)
    app.include_router(create_export_router(
        config, config.volume_gateway or RealVolumeGateway(), broadcaster,
    ))

    @app.get("/login")
    def login_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "login.html")

    @app.post("/api/login")
    def login(request: LoginRequest) -> Response:
        if not auth_required or config.lan_password is None:
            raise HTTPException(status_code=400, detail="目前不需要登入。")
        if not timing_safe_equals(request.password, config.lan_password):
            raise HTTPException(status_code=401, detail="密碼不正確。")  # no lockout by design (#9)
        response = JSONResponse({"ok": True})
        response.set_cookie("songhub_session", session_token, httponly=True, samesite="lax")
        return response

    def result_payload(result: SearchResult) -> dict[str, object]:
        reason = ineligible_reason(result)
        suggested = prefill(result)
        with db.connect(config.db_path) as connection:
            existing = db.find_track(connection, result.source_ref)
            similar = [
                {"id": track["id"], "title": track["title"], "artist": track["artist"]}
                for track in db.list_tracks(connection)
                if track["source_ref"] != result.source_ref and titles_look_similar(suggested["title"], track["title"])
            ]
        return {
            "in_library_track_id": existing["id"] if existing else None,
            "similar_in_library": similar,
            "source_ref": result.source_ref,
            "url": result.url,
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
        youtube = session.state()  # one read: two calls could disagree mid-flip
        return {
            "app": "songhub",
            "ffmpeg": asdict(check_ffmpeg()),
            "js_runtime": check_js_runtime(),
            "stt": {
                "status": aligner.status if config.stt_enabled else "off",
                "model": aligner.model,
                "detail": aligner.last_error,
            },
            "lan": {
                "enabled": config.lan_enabled,
                "password_protected": auth_required,
            },
            # cheap: reads cookie names from one small file, never launches Chrome
            "youtube": {"signed_in": youtube["signed_in"], "status": youtube["status"]},
        }

    @app.get("/api/youtube/session")
    def youtube_session() -> dict[str, object]:
        return session.state()

    @app.post("/api/youtube/signin", status_code=202)
    def youtube_signin() -> dict[str, object]:
        if not session.start_signin():
            raise HTTPException(status_code=409, detail="登入視窗已經開啟，請先完成或關閉它。")
        return session.state()

    @app.delete("/api/youtube/session")
    def youtube_signout() -> dict[str, object]:
        # the app holds a live Google credential in plaintext; revoking it is
        # not optional, even though #25 only names one button
        if not session.forget():
            raise HTTPException(status_code=409, detail="正在處理登入狀態，請稍後再試。")
        return session.state()

    @app.get("/api/search")
    def search(q: str) -> dict[str, object]:
        try:
            url = as_url(q)
        except UnsupportedUrl:
            raise HTTPException(status_code=400, detail="無法辨識的連結。請貼上音樂或影片網址，或輸入歌名、歌手搜尋。")
        try:
            results = [source.resolve_url(url)] if url is not None else source.search(q)
        except NotARecording:
            raise HTTPException(status_code=400, detail=NOT_A_RECORDING_DETAIL)
        except UnsupportedSource:
            raise HTTPException(status_code=400, detail=UNSUPPORTED_SOURCE_DETAIL)
        except VideoNotFound:
            raise HTTPException(status_code=404, detail=VIDEO_GONE_DETAIL)
        except SourceThrottled as throttled:
            if looks_like_bot_check(str(throttled)):
                # refresh in the background so the next search can succeed, without
                # making this one wait on a browser launch. A rate limit or network
                # fault reaches here too, and no session would fix either.
                session.renew_in_background()
            raise HTTPException(status_code=503, detail=SOURCE_THROTTLED_DETAIL)
        return {"results": [result_payload(result) for result in results]}

    @app.post("/api/jobs", status_code=201)
    def create_job(request: JobRequest) -> dict[str, object]:
        ffmpeg = check_ffmpeg()
        if not ffmpeg.present:
            raise HTTPException(status_code=503, detail=f"找不到 ffmpeg，無法開始下載。請先執行：{ffmpeg.install_hint}")
        try:
            info = source.resolve_url(request.url)
        except NotARecording:
            raise HTTPException(status_code=400, detail=NOT_A_RECORDING_DETAIL)
        except UnsupportedSource:
            raise HTTPException(status_code=400, detail=UNSUPPORTED_SOURCE_DETAIL)
        except VideoNotFound:
            raise HTTPException(status_code=404, detail=VIDEO_GONE_DETAIL)
        except SourceThrottled:
            # ponytail: throttled metadata fetch queues anyway — the job-run
            # re-check (#17) is the enforcing eligibility gate.
            info = None
        # the resolved identity wins: a client could pair any source_ref with
        # any link, and identity is what dedupe and the Library key on
        source_ref = request.source_ref if info is None else info.source_ref
        if info is not None:
            reason = ineligible_reason(info)
            if reason is not None:
                raise HTTPException(status_code=422, detail=reason)
        with db.connect(config.db_path) as connection:
            if db.find_track(connection, source_ref):
                raise HTTPException(status_code=409, detail="這個錄音已在曲庫，無需重新下載。")
            if db.find_active_job(connection, source_ref):
                raise HTTPException(status_code=409, detail="這個錄音已在佇列中。")
            job = db.insert_job(connection, source_ref, request.url,
                                request.title, request.artist, request.album)
        worker.nudge.set()
        return {"job": job}

    @app.get("/api/jobs")
    def jobs() -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            return {"jobs": db.list_jobs(connection)}

    @app.get("/api/tracks")
    def tracks() -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            return {"tracks": db.list_tracks(connection)}

    @app.get("/api/tracks/{track_id}/lyrics")
    def track_lyrics(track_id: int) -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            track = _track_or_404(connection, track_id)
            candidates = db.list_lyrics_candidates(connection, track_id)
        for candidate in candidates:
            candidate["lines"] = [
                {"time": line.time_seconds, "text": line.text}
                for line in candidate_display_lines(candidate["source_type"], candidate["original_text"])
            ]
        return {"lyrics_status": track["lyrics_status"], "candidates": candidates}

    def _track_or_404(connection: sqlite3.Connection, track_id: int) -> dict[str, Any]:
        track = db.get_track(connection, track_id)
        if track is None:
            raise HTTPException(status_code=404, detail="找不到這個曲目。")
        return track

    @app.post("/api/tracks/{track_id}/lyrics/confirm")
    def confirm_lyrics(track_id: int, request: ConfirmRequest) -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            track = _track_or_404(connection, track_id)
            candidate = next(
                (c for c in db.list_lyrics_candidates(connection, track_id)
                 if c["id"] == request.candidate_id and c["synchronized"]),
                None,
            )
            if candidate is None:
                raise HTTPException(status_code=404, detail="找不到這份歌詞候選。")
            lines = candidate_display_lines(candidate["source_type"], candidate["original_text"])
            db.update_lyrics_candidate(connection, candidate["id"],
                                       verdict="verified", applied_offset=request.offset)
            db.update_track(connection, track_id, lyrics_status="verified", lyrics_declined=0)
            track = _track_or_404(connection, track_id)
        # file write after the transaction commits: a failed commit must not
        # leave a Lyrics File for a track never marked verified
        lrc = format_lrc(lines, request.offset, track["title"], track["artist"])
        (config.data_dir / track["path"]).with_suffix(".lrc").write_text(lrc, encoding="utf-8")
        return {"track": track}

    def _clear_lyrics(track_id: int, declined: int) -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            track = _track_or_404(connection, track_id)
            db.update_track(connection, track_id, lyrics_status="missing", lyrics_declined=declined)
            track = _track_or_404(connection, track_id)
        # delete after commit so a failed commit can't leave a verified track
        # without its Lyrics File
        lrc = (config.data_dir / track["path"]).with_suffix(".lrc")
        if lrc.exists():
            lrc.unlink()
        return {"track": track}

    @app.post("/api/tracks/{track_id}/lyrics/manual")
    def manual_lyrics(track_id: int, request: ManualLyricsRequest) -> dict[str, object]:
        candidate = manual_candidate(request.text)
        with db.connect(config.db_path) as connection:
            track = _track_or_404(connection, track_id)
            candidate_id = db.add_lyrics_candidate(connection, track_id, candidate)
        mp3 = config.data_dir / track["path"]
        if candidate["synchronized"]:
            resolution = "needs_review"
            observations = None
            if mp3.is_file():
                if config.stt_enabled:
                    # no manual exemption: cache-first evidence, running the
                    # resident aligner when needed — the same path as the pipeline
                    observations = gather_evidence(config.db_path, track["source_ref"], mp3,
                                                   aligner, timeout=config.stt_timeout)
                else:
                    with db.connect(config.db_path) as connection:
                        observations = db.get_stt_evidence(
                            connection, track["source_ref"], file_sha256(mp3))
            if observations:
                confidence = verify_and_store(
                    config, track["title"], track["artist"], mp3, candidate, candidate_id, observations,
                )
                if confidence == "high":
                    resolution = "verified"
            with db.connect(config.db_path) as connection:
                db.update_track(connection, track_id, lyrics_status=resolution, lyrics_declined=0)
                track = _track_or_404(connection, track_id)
            if resolution != "verified":
                # a superseded verified Lyrics File must not linger on disk
                stale = mp3.with_suffix(".lrc")
                if stale.exists():
                    stale.unlink()
        return {"track": track, "candidate_id": candidate_id}

    @app.post("/api/tracks/{track_id}/lyrics/keep-without")
    def keep_without_lyrics(track_id: int) -> dict[str, object]:
        return _clear_lyrics(track_id, declined=1)

    @app.post("/api/tracks/{track_id}/lyrics/mark-missing")
    def mark_lyrics_missing(track_id: int) -> dict[str, object]:
        return _clear_lyrics(track_id, declined=0)

    @app.get("/api/tracks/{track_id}/audio")
    def track_audio(track_id: int) -> FileResponse:
        with db.connect(config.db_path) as connection:
            track = _track_or_404(connection, track_id)
        if not (config.data_dir / track["path"]).is_file():
            raise HTTPException(status_code=404, detail="找不到音訊檔案。")
        return FileResponse(config.data_dir / track["path"], media_type="audio/mpeg")

    @app.get("/api/tracks/{track_id}/art")
    def track_art(track_id: int) -> Response:
        with db.connect(config.db_path) as connection:
            track = db.get_track(connection, track_id)
        if track is not None:
            art = read_embedded_art(config.data_dir / track["path"])
            if art is not None:
                data, mime = art
                return Response(content=data, media_type=mime)
        raise HTTPException(status_code=404, detail="沒有封面圖。")

    @app.patch("/api/tracks/{track_id}")
    def edit_track(track_id: int, request: MetadataFields) -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            track = db.get_track(connection, track_id)
            if track is None:
                raise HTTPException(status_code=404, detail="找不到這個曲目。")
            old_mp3 = config.data_dir / track["path"]
            if not old_mp3.is_file():
                raise HTTPException(status_code=409, detail="找不到音訊檔案，請先重新掃描曲庫。")
            new_artist_dir = config.library_dir / safe_component(request.artist)
            new_stem = stem(request.artist, request.title)
            new_mp3 = old_mp3
            if old_mp3.parent != new_artist_dir or old_mp3.stem != new_stem:
                new_artist_dir.mkdir(parents=True, exist_ok=True)
                new_mp3 = unique_path(new_artist_dir, new_stem, ".mp3")
                old_mp3.rename(new_mp3)
                old_lrc = old_mp3.with_suffix(".lrc")
                if old_lrc.is_file():
                    old_lrc.rename(new_mp3.with_suffix(".lrc"))
                with contextlib.suppress(OSError):
                    old_mp3.parent.rmdir()
            # user-initiated edit: embedded tags follow the canonical fields,
            # keeping whatever art is already in the file (best effort)
            with contextlib.suppress(Exception):
                existing_art = read_embedded_art(new_mp3)
                tag_mp3(new_mp3, request.title, request.artist, request.album,
                        existing_art[0] if existing_art else None)
            db.update_track(
                connection, track_id,
                title=request.title, artist=request.artist, album=request.album,
                path=new_mp3.relative_to(config.data_dir).as_posix(),
            )
            track = db.get_track(connection, track_id)
        return {"track": track}

    @app.post("/api/library/rescan")
    def rescan() -> dict[str, object]:
        removed = []
        with db.connect(config.db_path) as connection:
            known_paths = set()
            for track in db.list_tracks(connection):
                if (config.data_dir / track["path"]).is_file():
                    known_paths.add(track["path"])
                    # the same-stem Lyrics File travels with its track
                    known_paths.add(str(Path(track["path"]).with_suffix(".lrc").as_posix()))
                else:
                    db.delete_track(connection, track["id"])
                    removed.append({"id": track["id"], "title": track["title"], "artist": track["artist"]})
        unknown = sorted(
            relative
            for pattern in ("*.mp3", "*.lrc")
            for path in config.library_dir.rglob(pattern)
            if (relative := path.relative_to(config.data_dir).as_posix()) not in known_paths
        )
        return {"removed": removed, "unknown_files": unknown}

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
