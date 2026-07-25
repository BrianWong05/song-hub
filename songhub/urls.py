import re
from urllib.parse import parse_qs, urlsplit

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
URL_SHAPE_RE = re.compile(r"^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", re.IGNORECASE)


class UnsupportedUrl(Exception):
    pass


def parse_pasted_url(text: str) -> str | None:
    """Return the video id for a recognized public YouTube URL.

    Returns None when the text is not URL-shaped (treat as a search query).
    Raises UnsupportedUrl for URL-shaped input that is not a public YouTube
    video link — the raw string must never travel further than this function.
    """
    candidate = text.strip()
    if "://" not in candidate:
        if not URL_SHAPE_RE.match(candidate):
            return None
        candidate = "https://" + candidate
    parts = urlsplit(candidate)
    host = (parts.hostname or "").lower()
    if host == "youtu.be":
        video_id = parts.path.strip("/").split("/")[0]
    elif host in YOUTUBE_HOSTS:
        if parts.path == "/watch":
            video_id = parse_qs(parts.query).get("v", [""])[0]
        elif parts.path.startswith("/shorts/"):
            video_id = parts.path.removeprefix("/shorts/").split("/")[0]
        else:
            raise UnsupportedUrl(text)
    else:
        raise UnsupportedUrl(text)
    if not VIDEO_ID_RE.match(video_id):
        raise UnsupportedUrl(text)
    return video_id
