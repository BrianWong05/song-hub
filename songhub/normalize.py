"""Lyrics Normalizer — comparison-only representation per the alignment design doc.

The comparison form is for matching; it never replaces display text, and
conversion is never a timing or confidence signal.
"""

import re
import unicodedata
from functools import lru_cache

from opencc import OpenCC

# 「」/『』 quote real lyric content and are kept; the rest are annotation brackets
BRACKETED = re.compile(r"【[^】]*】|〔[^〕]*〕|\([^)]*\)|\[[^\]]*\]|（[^）]*）|［[^］]*］")
CUE_KEYWORDS = re.compile(
    r"applause|music|instrumental|掌聲|拍手|音樂|音效|前奏|間奏|尾奏|純音樂|對白|旁白",
    re.IGNORECASE,
)
DIALOGUE_LABEL = re.compile(r"^[^：:]{1,6}[：:]")
MUSIC_NOTES = re.compile(r"^[♪♫♬～\s]*$")


@lru_cache(maxsize=1)
def _s2t() -> OpenCC:
    return OpenCC("s2t")


def to_traditional(text: str) -> str:
    """Deterministic Simplified→Traditional conversion for display/export."""
    return str(_s2t().convert(text))


def comparison_form(text: str) -> str:
    cleaned = BRACKETED.sub("", text)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = "".join(
        ch for ch in cleaned
        if not unicodedata.category(ch).startswith(("P", "S", "Z", "C"))
    )
    return to_traditional(cleaned).casefold()


def is_non_lyric_cue(text: str) -> bool:
    stripped = text.strip()
    if not stripped or MUSIC_NOTES.match(stripped):
        return True
    without_brackets = BRACKETED.sub("", stripped).strip()
    if not without_brackets and CUE_KEYWORDS.search(stripped):
        return True
    if not without_brackets:
        return True  # fully bracketed line is annotation, not lyric
    if DIALOGUE_LABEL.match(stripped) and CUE_KEYWORDS.search(stripped):
        return True
    return False
