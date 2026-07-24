import shutil
import subprocess
import sys
from dataclasses import dataclass

INSTALL_HINTS = {
    "darwin": "brew install ffmpeg",
    "win32": "winget install ffmpeg",
}


@dataclass
class FfmpegStatus:
    present: bool
    version: str | None
    install_hint: str | None


def check_ffmpeg() -> FfmpegStatus:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return FfmpegStatus(present=False, version=None, install_hint=INSTALL_HINTS.get(sys.platform, "https://ffmpeg.org/download.html"))
    result = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True)
    version = result.stdout.splitlines()[0].strip() if result.stdout else "unknown"
    return FfmpegStatus(present=True, version=version, install_hint=None)
