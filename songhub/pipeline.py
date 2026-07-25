import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, Encoding

from songhub.filenames import safe_component, stem, unique_path
from songhub.source import (
    SourceProvider,
    SourceThrottled,
    ToolingOutdated,
    UnsupportedSource,
    VideoNotFound,
    ineligible_reason,
    looks_like_bot_check,
)

if TYPE_CHECKING:
    from songhub.app import Config

GONE_DETAIL = "這個錄音已無法取得，可能已被移除或設為私人。"
UNSUPPORTED_DETAIL = "這個來源無法下載，重試也不會成功。"
TRANSIENT_DETAIL = "連線或來源暫時出錯，稍後可重試。"
OUTDATED_DETAIL = "下載元件可能需要更新：請在專案目錄執行 git pull 後重新啟動。"
CONVERT_FAILED_DETAIL = "音訊轉檔失敗，可重試；持續失敗時請查看詳細資料。"
UNEXPECTED_DETAIL = "處理時發生未預期的錯誤，可重試；詳見詳細資料。"

Reporter = Callable[..., None]


class WorkerCancelled(Exception):
    """The app is shutting down; abandon the job without recording an outcome."""


class JobFailure(Exception):
    def __init__(self, category: str, detail: str, output: str | None = None,
                 bot_check: bool = False) -> None:
        super().__init__(detail)
        self.category = category
        self.detail = detail
        self.output = output
        # YouTube demanded a signed-in session rather than the network failing —
        # the one failure a fresh YouTube Session can fix (#25)
        self.bot_check = bot_check

    @property
    def retryable(self) -> bool:
        return self.category == "transient"


def _map_source_error(error: Exception) -> JobFailure:
    if isinstance(error, UnsupportedSource):
        # ADR 0002 — retrying a source yt-dlp cannot serve never succeeds
        return JobFailure("out_of_scope", UNSUPPORTED_DETAIL, str(error))
    if isinstance(error, VideoNotFound):
        return JobFailure("source_gone", GONE_DETAIL, str(error))
    if isinstance(error, ToolingOutdated):
        return JobFailure("outdated", OUTDATED_DETAIL, str(error))
    if isinstance(error, SourceThrottled):
        return JobFailure("transient", TRANSIENT_DETAIL, str(error),
                          bot_check=looks_like_bot_check(str(error)))
    return JobFailure("transient", UNEXPECTED_DETAIL, repr(error))


def square_thumbnail(raw: bytes, staging: Path) -> bytes | None:
    src = staging / "thumb_src"
    src.write_bytes(raw)
    out = staging / "thumb.jpg"
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src), "-frames:v", "1",
            "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale='min(600,iw)':-1",
            "-q:v", "4", str(out),
        ],
        capture_output=True,
    )
    if result.returncode != 0 or not out.exists():
        return None
    return out.read_bytes()


def tag_mp3(mp3: Path, title: str, artist: str, album: str, art: bytes | None) -> None:
    tags = ID3()
    tags.add(TIT2(encoding=Encoding.UTF16, text=[title]))
    tags.add(TPE1(encoding=Encoding.UTF16, text=[artist]))
    if album:
        tags.add(TALB(encoding=Encoding.UTF16, text=[album]))
    if art:
        tags.add(APIC(encoding=Encoding.UTF16, mime="image/jpeg", type=3, desc="cover", data=art))
    tags.save(mp3, v2_version=3, v1=0)


def probe_duration(mp3: Path) -> int | None:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(mp3)],
        capture_output=True, text=True,
    )
    try:
        return round(float(result.stdout.strip()))
    except ValueError:
        return None


def read_embedded_art(mp3: Path) -> tuple[bytes, str] | None:
    try:
        tags = ID3(mp3)
    except Exception:
        return None
    apics = tags.getall("APIC")
    if not apics:
        return None
    return apics[0].data, apics[0].mime or "image/jpeg"


def run_job(config: "Config", source: SourceProvider, job: dict[str, Any], report: Reporter) -> Path:
    """Run one Download Job to completion; returns the final MP3 path.

    Raises JobFailure with a category on any failure. Never leaves files
    outside the job's staging directory, which is always removed.
    """
    staging = config.staging_dir / f"job-{job['id']}"
    staging.mkdir(parents=True, exist_ok=True)
    try:
        report(stage="checking")
        try:
            info = source.resolve_url(job["url"])
        except Exception as error:
            raise _map_source_error(error) from error
        reason = ineligible_reason(info)
        if reason is not None:
            raise JobFailure("out_of_scope", reason)

        report(stage="fetching", progress=0.0)
        try:
            audio = source.fetch_audio(
                job["url"], staging,
                lambda percent, speed: report(stage="fetching", progress=percent, speed=speed),
            )
        except Exception as error:
            raise _map_source_error(error) from error

        report(stage="converting")
        mp3 = staging / "converted.mp3"
        result = subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio), "-vn",
                "-ar", "44100", "-ac", "2", "-b:a", "320k",
                str(mp3),
            ],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise JobFailure("transient", CONVERT_FAILED_DETAIL, result.stderr[-4000:])

        report(stage="tagging")
        raw_thumb = source.fetch_thumbnail(job["url"])
        art = square_thumbnail(raw_thumb, staging) if raw_thumb else None
        tag_mp3(mp3, job["title"], job["artist"], job["album"], art)

        report(stage="finishing")
        artist_dir = config.library_dir / safe_component(job["artist"])
        artist_dir.mkdir(parents=True, exist_ok=True)
        final = unique_path(artist_dir, stem(job["artist"], job["title"]), ".mp3")
        mp3.replace(final)
        return final
    except (JobFailure, WorkerCancelled):
        raise
    except Exception as error:
        raise JobFailure("transient", UNEXPECTED_DETAIL, repr(error)) from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)
