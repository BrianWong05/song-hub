"""Alignment Verifier — deterministic confidence, offset, and drift decisions.

Consumes a synchronized Lyrics Candidate's lines and timestamped speech
observations; fits `audio_time = scale × candidate_time + offset` over ordered
fuzzy anchors and applies the design doc's conservative thresholds. These are
internal constants: changes require fixture evidence and must never make
silent acceptance less conservative.
"""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Literal

from songhub.lyrics import LyricsLine
from songhub.normalize import comparison_form

MIN_ANCHOR_SIMILARITY = 0.5
HIGH_MIN_ANCHORS = 6
HIGH_MIN_SPAN = 0.60
HIGH_MIN_SIMILARITY = 0.80
HIGH_MAX_SCALE_DEVIATION = 0.0025
HIGH_RESIDUAL_SECONDS = 1.5
HIGH_MIN_RESIDUAL_FRACTION = 0.90
MEDIUM_MIN_SIMILARITY = 0.65
MEDIUM_MIN_SPAN = 0.30
MEDIUM_MAX_SCALE_DEVIATION = 0.02
RESIDUAL_GROWTH_SECONDS = 1.0

Confidence = Literal["high", "medium", "rejected"]


@dataclass(frozen=True)
class Verdict:
    confidence: Confidence
    reason: str
    offset: float = 0.0
    scale: float = 1.0
    similarity: float = 0.0
    anchor_count: int = 0
    span: float = 0.0
    residual_fraction: float = 0.0
    preview_anchors: list[dict[str, Any]] = field(default_factory=list)


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _match_anchors(lines: list[LyricsLine], observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ordered greedy matching: each observation anchors to the best remaining
    later line, keeping anchor sequence monotonic in both timelines."""
    anchors = []
    next_line = 0
    for observation in sorted(observations, key=lambda o: o["start"]):
        observed = comparison_form(str(observation.get("text", "")))
        best_index, best_similarity = None, MIN_ANCHOR_SIMILARITY
        for index in range(next_line, len(lines)):
            similarity = _ratio(observed, comparison_form(lines[index].text))
            if similarity > best_similarity:
                best_index, best_similarity = index, similarity
        if best_index is None:
            continue
        line = lines[best_index]
        anchors.append({
            "candidate_time": line.time_seconds,
            "audio_time": float(observation["start"]),
            "text": line.text,
            "similarity": best_similarity,
        })
        next_line = best_index + 1
    return anchors


def _fit(anchors: list[dict[str, Any]]) -> tuple[float, float]:
    xs = [anchor["candidate_time"] for anchor in anchors]
    ys = [anchor["audio_time"] for anchor in anchors]
    n = len(xs)
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    var_x = sum((x - mean_x) ** 2 for x in xs)
    if var_x == 0:
        return 1.0, mean_y - mean_x
    scale = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / var_x
    offset = mean_y - scale * mean_x
    return scale, offset


def _preview(anchors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(anchors) <= 3:
        picks = anchors
    else:
        picks = [anchors[0], anchors[len(anchors) // 2], anchors[-1]]
    return [{k: anchor[k] for k in ("candidate_time", "audio_time", "text")} for anchor in picks]


def verify(lines: list[LyricsLine], observations: list[dict[str, Any]]) -> Verdict:
    timed = [line for line in lines if line.time_seconds is not None]
    if len(timed) < 2 or not observations:
        return Verdict("rejected", "缺少可比對的時間資料")

    anchors = _match_anchors(timed, observations)
    if len(anchors) < 2:
        return Verdict("rejected", "對得上的句子太少", anchor_count=len(anchors))

    # mean anchor similarity, scaled by observation coverage: an observation
    # the lyrics can't account for is counter-evidence, not noise
    mean_anchor_similarity = sum(anchor["similarity"] for anchor in anchors) / len(anchors)
    coverage = min(1.0, len(anchors) / len(observations))
    similarity = mean_anchor_similarity * coverage

    scale, _ = _fit(anchors)
    # applied correction is a pure constant shift — never time stretching
    offset = sum(a["audio_time"] - a["candidate_time"] for a in anchors) / len(anchors)

    times = [line.time_seconds for line in timed if line.time_seconds is not None]
    timeline = times[-1] - times[0]
    span = (
        (anchors[-1]["candidate_time"] - anchors[0]["candidate_time"]) / timeline
        if timeline > 0 else 0.0
    )
    # residuals are judged against the correction we would actually apply
    residuals = [abs(a["audio_time"] - (a["candidate_time"] + offset)) for a in anchors]
    residual_fraction = sum(1 for r in residuals if r <= HIGH_RESIDUAL_SECONDS) / len(residuals)
    half = len(residuals) // 2
    residual_growth = (
        sum(residuals[half:]) / len(residuals[half:]) - sum(residuals[:half]) / len(residuals[:half])
        if half else 0.0
    )
    scale_deviation = abs(scale - 1.0)
    preview = _preview(anchors)

    common = {
        "offset": round(offset, 2), "scale": scale, "similarity": similarity,
        "anchor_count": len(anchors), "span": span,
        "residual_fraction": residual_fraction, "preview_anchors": preview,
    }

    if scale_deviation > MEDIUM_MAX_SCALE_DEVIATION:
        return Verdict("rejected", "時間軸與錄音不一致，應是不同版本", **common)
    if residual_growth > RESIDUAL_GROWTH_SECONDS:
        return Verdict("rejected", "時間差距隨歌曲累積，應是不同版本", **common)
    if similarity < MEDIUM_MIN_SIMILARITY or span < MEDIUM_MIN_SPAN:
        return Verdict("rejected", "證據不足以確認這份歌詞", **common)
    if (
        len(anchors) >= HIGH_MIN_ANCHORS
        and span >= HIGH_MIN_SPAN
        and similarity >= HIGH_MIN_SIMILARITY
        and scale_deviation <= HIGH_MAX_SCALE_DEVIATION
        and residual_fraction >= HIGH_MIN_RESIDUAL_FRACTION
    ):
        return Verdict("high", "時間一致", **common)
    return Verdict("medium", "部分證據吻合，需要人工確認", **common)
