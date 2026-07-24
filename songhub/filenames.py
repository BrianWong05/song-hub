import re
import unicodedata
from pathlib import Path

FULLWIDTH = str.maketrans({
    "\\": "＼", "/": "／", ":": "：", "*": "＊", "?": "？",
    '"': "＂", "<": "＜", ">": "＞", "|": "｜",
})
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$", re.IGNORECASE)
STEM_MAX = 80


def safe_component(text: str) -> str:
    cleaned = unicodedata.normalize("NFC", text).translate(FULLWIDTH)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(". ")
    if RESERVED.match(cleaned):
        cleaned += "_"
    return cleaned


def stem(artist: str, title: str) -> str:
    combined = f"{safe_component(artist)} - {safe_component(title)}"
    return combined[:STEM_MAX].rstrip(". ")


def unique_path(directory: Path, base_stem: str, extension: str) -> Path:
    """First free path for the stem — free meaning neither the file itself nor a
    same-stem .lrc exists, so a Lyrics File can never be overwritten or mispaired."""
    candidate = directory / f"{base_stem}{extension}"
    counter = 2
    while candidate.exists() or candidate.with_suffix(".lrc").exists():
        candidate = directory / f"{base_stem} ({counter}){extension}"
        counter += 1
    return candidate
