import re

from songhub.source import SearchResult

JUNK_KEYWORDS = re.compile(
    r"official|mv|m/v|audio|video|lyric|lyrics|hd|4k|官方|高清|歌詞|動態|完整版|純音樂|伴奏",
    re.IGNORECASE,
)
BRACKET_SEGMENT = re.compile(r"【[^】]*】|『[^』]*』|\(([^)]*)\)|\[([^\]]*)\]")
CJK_TITLE = re.compile(r"《([^》]+)》")
TOPIC_SUFFIX = re.compile(r"\s*-\s*Topic\s*$", re.IGNORECASE)


def _strip_junk(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        inner = match.group(1) or match.group(2)
        if inner is None or JUNK_KEYWORDS.search(inner):
            return " "
        return match.group(0)

    return re.sub(r"\s+", " ", BRACKET_SEGMENT.sub(replace, text)).strip(" -–—")


NON_CONTENT = re.compile(r"[\s\W_]+", re.UNICODE)


def titles_look_similar(a: str, b: str) -> bool:
    na = NON_CONTENT.sub("", a).casefold()
    nb = NON_CONTENT.sub("", b).casefold()
    return bool(na) and bool(nb) and (na in nb or nb in na)


def prefill(result: SearchResult) -> dict[str, str]:
    """Mechanically cleaned Title/Artist suggestions; the user confirms once."""
    cleaned = _strip_junk(result.title)
    channel_artist = TOPIC_SUFFIX.sub("", result.channel).strip()

    quoted = CJK_TITLE.search(cleaned)
    if quoted:
        before = cleaned[: quoted.start()].strip(" -–—")
        return {"title": quoted.group(1).strip(), "artist": before or channel_artist}

    parts = [part.strip() for part in cleaned.split(" - ")]
    if len(parts) == 2 and all(parts):
        return {"title": parts[1], "artist": parts[0]}

    return {"title": cleaned or result.title, "artist": channel_artist}
