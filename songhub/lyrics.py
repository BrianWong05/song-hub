import re
from dataclasses import dataclass

LRC_TIME = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
VTT_TIME = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s+-->")
VTT_TAG = re.compile(r"</?[^>]+>")


@dataclass(frozen=True)
class LyricsLine:
    time_seconds: float | None
    text: str


def _lrc_seconds(minutes: str, seconds: str, fraction: str | None) -> float:
    total = int(minutes) * 60 + int(seconds)
    if fraction:
        total += int(fraction) / (10 ** len(fraction))
    return total


def parse_lrc(text: str) -> list[LyricsLine]:
    lines: list[LyricsLine] = []
    for raw in text.splitlines():
        stamps = LRC_TIME.findall(raw)
        if not stamps:
            continue
        content = LRC_TIME.sub("", raw).strip()
        if not content:
            continue
        for minutes, seconds, fraction in stamps:
            lines.append(LyricsLine(_lrc_seconds(minutes, seconds, fraction), content))
    lines.sort(key=lambda line: line.time_seconds or 0.0)
    return lines


def format_lrc(lines: list[LyricsLine], offset: float, title: str, artist: str) -> str:
    """Corrected Lyrics File content: standard LRC metadata + shifted times."""
    out = [f"[ti:{title}]", f"[ar:{artist}]"]
    for line in lines:
        if line.time_seconds is None:
            continue
        centiseconds = max(round((line.time_seconds + offset) * 100), 0)
        minutes, remainder = divmod(centiseconds, 6000)
        out.append(f"[{minutes:02d}:{remainder // 100:02d}.{remainder % 100:02d}]{line.text}")
    return "\n".join(out) + "\n"


def parse_vtt(text: str) -> list[LyricsLine]:
    lines: list[LyricsLine] = []
    current_time: float | None = None
    for raw in text.splitlines():
        timing = VTT_TIME.match(raw.strip())
        if timing:
            hours, minutes, seconds, millis = timing.groups()
            current_time = int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000
            continue
        content = VTT_TAG.sub("", raw).strip()
        if current_time is not None and content:
            lines.append(LyricsLine(current_time, content))
            current_time = None
    return lines
