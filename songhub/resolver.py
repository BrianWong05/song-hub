"""Lyrics Candidate acquisition — the pre-verification half of the Lyrics Resolver.

Source priority per #10: creator captions from the selected video, then LRCLIB
exact lookup, then LRCLIB search as candidates only. Every failure falls through;
the caller decides what a resolution without a verifier means.
"""

from typing import Any, Protocol

from songhub.lrclib import LrclibRecord, LrclibUnavailable
from songhub.lyrics import LyricsLine, parse_lrc, parse_vtt
from songhub.normalize import is_non_lyric_cue, to_traditional
from songhub.source import SourceProvider

SEARCH_CANDIDATE_LIMIT = 3


def candidate_display_lines(source_type: str, original_text: str) -> list[LyricsLine]:
    """Timed, cue-filtered, Traditional-Chinese lines for preview and LRC output."""
    parser = parse_vtt if source_type == "captions" else parse_lrc
    return [
        LyricsLine(line.time_seconds, to_traditional(line.text))
        for line in parser(original_text)
        if line.time_seconds is not None and not is_non_lyric_cue(line.text)
    ]


class LyricsCatalog(Protocol):
    def get_exact(self, artist: str, title: str, album: str, duration: int) -> LrclibRecord | None: ...

    def search(self, artist: str, title: str) -> list[LrclibRecord]: ...


def _candidate(source_type: str, source_id: str, original_text: str,
               lines: list[LyricsLine], synchronized: bool) -> dict[str, Any]:
    lyric_lines = [line for line in lines if not is_non_lyric_cue(line.text)]
    joined = "\n".join(line.text for line in lyric_lines)
    display = to_traditional(joined)
    return {
        "source_type": source_type,
        "source_id": source_id,
        "synchronized": synchronized,
        "original_text": original_text,
        "display_text": display,
        "converted": display != joined,
    }


def _from_record(record: LrclibRecord, source_type: str) -> dict[str, Any] | None:
    if record.synced_lyrics:
        lines = parse_lrc(record.synced_lyrics)
        if lines:
            return _candidate(source_type, f"lrclib:{record.id}", record.synced_lyrics, lines, True)
    if record.plain_lyrics:
        lines = [LyricsLine(None, text) for text in record.plain_lyrics.splitlines() if text.strip()]
        return _candidate(source_type, f"lrclib:{record.id}", record.plain_lyrics, lines, False)
    return None


def manual_candidate(text: str) -> dict[str, Any]:
    """Pasted lyrics as a manual-provenance Lyrics Candidate — no verification
    exemption; plain text stays an untimed incomplete candidate (#10)."""
    lines = parse_lrc(text)
    synchronized = bool(lines)
    if not synchronized:
        lines = [LyricsLine(None, part.strip()) for part in text.splitlines() if part.strip()]
    return _candidate("manual", "manual", text, lines, synchronized)


def resolve_candidates(source_ref: str, artist: str, title: str, album: str,
                       duration: int | None, source: SourceProvider,
                       catalog: LyricsCatalog) -> tuple[str, list[dict[str, Any]]]:
    """Returns (resolution, candidates). Without a verifier (#21), the best a
    synchronized candidate can reach is needs_review — never verified."""
    candidates: list[dict[str, Any]] = []

    try:
        captions = source.fetch_captions(source_ref)
    except Exception:
        captions = None
    if captions is not None:
        raw, language = captions
        lines = [line for line in parse_vtt(raw) if line.time_seconds is not None]
        candidate = _candidate("captions", f"captions:{language}", raw, lines, True)
        if candidate["display_text"]:
            candidates.append(candidate)

    # LRCLIB exact is queried even when captions succeeded — the review page
    # (#22) offers choose-another-candidate, so alternatives are worth one call
    if duration is not None:
        try:
            record = catalog.get_exact(artist, title, album, duration)
        except LrclibUnavailable:
            record = None
        if record is not None:
            exact = _from_record(record, "lrclib_get")
            if exact is not None:
                candidates.append(exact)

    has_synchronized = any(c["synchronized"] for c in candidates)
    if not has_synchronized:
        try:
            records = catalog.search(artist, title)
        except LrclibUnavailable:
            records = []
        for record in records[:SEARCH_CANDIDATE_LIMIT]:
            found = _from_record(record, "lrclib_search")
            if found is not None and found["synchronized"]:
                candidates.append(found)
        has_synchronized = any(c["synchronized"] for c in candidates)

    return ("needs_review" if has_synchronized else "missing"), candidates
