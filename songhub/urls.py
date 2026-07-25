import re
from urllib.parse import urlsplit

# a bare host with a path — "bilibili.com/video/BV…" pasted without its scheme
BARE_URL_RE = re.compile(r"^[\w-]+(\.[\w-]+)+/", re.IGNORECASE)


class UnsupportedUrl(Exception):
    pass


def as_url(text: str) -> str | None:
    """The https link this pasted text denotes, or None when it is a search query.

    Which Audio Sources exist is yt-dlp's business, not this module's (ADR
    0002), so nothing here knows one host from another. All this decides is
    link-or-query, and that a link is one we are willing to fetch at all.
    """
    candidate = text.strip()
    if "://" not in candidate:
        if not BARE_URL_RE.match(candidate):
            return None
        candidate = "https://" + candidate
    parts = urlsplit(candidate)
    if parts.scheme != "https" or not parts.hostname:
        raise UnsupportedUrl(text)
    return candidate
