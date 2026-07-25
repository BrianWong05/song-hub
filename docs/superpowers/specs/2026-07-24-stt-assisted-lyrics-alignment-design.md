# STT-Assisted Lyrics Alignment Design

Status: approved

## Context

Song Hub turns a selected YouTube recording into a car-ready MP3 with a paired synchronized `.lrc` Lyrics File. A title-and-Artist match is insufficient because studio, music-video, live, remastered, karaoke, cover, and shortened recordings can use different timelines.

The design uses downloaded lyrics as the authoritative text and lightweight local speech-to-text evidence to verify timing. STT never silently replaces the lyrics.

## Goals

- Prefer timing supplied for the exact selected YouTube video.
- Match external synchronized lyrics to the exact Library Track, not merely the Song.
- Correct a single consistent timing offset automatically.
- Detect timing drift and reject Lyrics Candidates from different recordings.
- Keep MP3 downloads usable when lyrics retrieval or analysis fails.
- Complete automatic analysis within 60 seconds on a CPU-only reference host with at least four cores and 8 GB RAM, on either macOS or Windows.
- Preserve enough provenance to explain, retry, or reverse every correction.

## Non-goals

- Generating authoritative lyrics from STT output.
- Automatically accepting low-confidence or progressively drifting timestamps.
- Full forced alignment from plain lyrics in the MVP.
- Word- or syllable-level karaoke highlighting.
- Supporting login-required YouTube videos.

## Decision

Use a provider-first pipeline with local STT verification:

1. Retrieve one or more Lyrics Candidates.
2. Preserve the original source text and produce Traditional Chinese display text.
3. Create a normalized comparison form.
4. Run local Cantonese STT against the downloaded audio.
5. Align STT observations with the known lyric lines.
6. Estimate a constant offset and detect timing drift.
7. Produce a verified, review-needed, or missing Lyrics Resolution.

SenseVoice Small is the first Speech Aligner implementation because it supports Cantonese and timestamp alignment. It runs locally and is capped at 60 seconds per Library Track. If it is unavailable or exceeds the cap, resolution degrades to review-needed rather than failing the Download Job.

## Candidate priority

Lyrics Candidates are evaluated in this order:

1. Creator-provided YouTube captions from the selected video.
2. LRCLIB synchronized lyrics matched by Song, Artist, album, and duration.
3. YouTube automatic captions from the selected video.
4. Plain lyrics for manual timing work.

Creator-provided captions inherit the exact video timeline when Song Hub preserves the complete audio timeline. They still undergo text cleanup and a short review because captions may include dialogue or sound descriptions.

LRCLIB exact lookup includes duration and accepts only the service's approximately ±2-second duration match. Search results are treated as candidates and never accepted solely because the title matches.

Automatic captions require STT/text review because their wording may be inaccurate even though their timestamps belong to the selected video. When an independent plain-lyrics source is available, its text replaces the automatic transcript while retaining the caption timing. Without an independent text source, automatic captions cannot become Verified Lyrics without human review.

Plain lyrics do not receive generated timestamps in the MVP. They enter the editor as an incomplete Lyrics Candidate.

## Timeline preservation

Song Hub extracts the complete selected video's audio without trimming silence, introductions, dialogue, or outros. Audio transcoding may change encoding but not the logical start time. Any future trimming feature must explicitly shift caption and Lyrics File timestamps by the same amount.

## Normalization

The Lyrics Normalizer produces a comparison-only representation while retaining the original source text. It:

- normalizes Traditional and Simplified Chinese variants for matching;
- removes punctuation, whitespace, bracketed annotations, and formatting noise;
- normalizes full-width and half-width characters;
- removes common video-title decorations and featuring syntax from metadata;
- retains repeated choruses as separate ordered occurrences;
- identifies non-lyric caption cues such as applause, dialogue labels, and sound descriptions.

For display and export, Simplified Chinese source text is converted deterministically to Traditional Chinese and remains reviewable beside the original. Normalization never treats conversion as a timing or confidence signal, and it never discards the original source text.

## STT verification

The Speech Aligner converts the MP3 to temporary mono 16 kHz audio and runs SenseVoice Small locally. It returns timestamped recognition observations and confidence evidence. The raw transcript is temporary and is not stored as authoritative lyrics.

The Alignment Verifier uses ordered fuzzy sequence matching suitable for Chinese characters. It aligns STT observations to lyric lines without requiring exact character equality. Matching considers the full track when analysis completes within the 60-second cap.

Matched anchors are fitted to:

```text
audio_time = scale × candidate_time + offset
```

- A scale close to `1` with low residual error indicates one constant offset.
- A scale that meaningfully departs from `1`, or residual error that grows through the Song, indicates timing drift and therefore a different recording or bad Lyrics Candidate.
- Sparse or contradictory anchors produce review-needed rather than an automatic correction.

Initial conservative acceptance rules:

- high confidence requires at least six ordered anchors spanning at least 60% of the candidate timeline;
- normalized text similarity must be at least 0.80;
- fitted scale must remain within 0.25% of `1`;
- 90% of anchor residuals must be within 1.5 seconds;
- automatic correction applies only a constant offset, never time stretching.

A candidate is medium confidence when it does not meet every high-confidence rule, has similarity of at least 0.65, spans at least 30% of the timeline, and shows no material drift. Medium confidence produces review-needed. Any candidate below either minimum or showing material drift is rejected.

These thresholds are internal constants. Changes require corresponding fixture evidence and must not make silent acceptance less conservative.

## Resolution outcomes

`LyricsResolver.resolve(LibraryTrack)` returns one Lyrics Resolution:

- `verified`: corrected LRC, source, applied offset, confidence, and provenance.
- `needs_review`: suggested LRC, uncertainty reason, and representative preview anchors.
- `missing`: no credible synchronized Lyrics Candidate.

The download queue depends only on this interface and does not know about providers, subtitle formats, STT models, or matching thresholds.

## Modules and seams

### Lyrics Resolver module

The external deep module. It orchestrates candidate retrieval, normalization, alignment, correction, persistence, and outcome selection behind one interface.

### Lyrics-source seam

Adapters provide a common Lyrics Candidate representation:

- YouTube manual captions;
- LRCLIB;
- YouTube automatic captions;
- plain lyrics.

This is a real seam because provider behavior and failure modes vary independently.

### Lyrics Normalizer module

Owns comparison normalization and protects the original display text.

### Speech Aligner module

Owns SenseVoice model loading, temporary audio conversion, inference, timeout enforcement, and timestamped evidence.

### Alignment Verifier module

A deterministic module that consumes a Lyrics Candidate and speech evidence, then returns confidence, offset, drift, and preview anchors.

### Lyrics Repository module

Stores candidates, the verified Lyrics File, provenance, status, and retry metadata without exposing persistence details.

### Review module

Shows only uncertain lines and representative points from the beginning, middle, and end. It supports preview, accepting a proposed offset, applying global `−1s`, `−0.5s`, `+0.5s`, and `+1s` corrections, selecting another candidate, or marking lyrics missing.

## Failure and recovery

- Each provider has an independent timeout and failure falls through to the next source.
- LRCLIB `429` responses honor `Retry-After`.
- STT stops after 60 seconds and returns review-needed.
- Missing models, unsupported hardware, or STT crashes affect lyrics only.
- Cancelling lyrics processing preserves the MP3 and marks lyrics incomplete.
- Low-confidence matches never become Verified Lyrics.
- Temporary captions, converted audio, and inference artifacts are removed after processing.
- Original Lyrics Candidates remain recoverable after correction.
- Completed analysis is cached by audio fingerprint to avoid repeated STT work.
- Failed lyrics work can be retried from the Library.

## Persistence and provenance

For every Lyrics Resolution, store:

- Library Track identity and audio fingerprint;
- source type and source identifier;
- original candidate text and timestamps;
- normalized comparison metadata;
- STT model/version;
- confidence evidence and matched anchors;
- fitted scale and offset;
- correction history;
- verification status and user decision.

The exported `.lrc` contains only corrected Traditional Chinese lyrics and standard LRC metadata. Internal evidence remains in the local Library.

## Verification strategy

Tests exercise module interfaces:

- normalization fixtures cover Traditional/Simplified variants, punctuation, featuring Artists, repeated choruses, and alternate titles;
- fixed-offset fixtures must recover the offset within tolerance;
- live, karaoke, shortened, and time-stretched fixtures must show drift and be rejected;
- correct text with weak evidence becomes review-needed;
- unrelated text becomes missing;
- source priority selects manual captions before LRCLIB and LRCLIB before automatic captions;
- timeouts, rate limiting, missing models, cancellation, and corrupt captions preserve the MP3;
- provider adapters use recorded contract fixtures rather than live Internet services;
- an end-to-end legally reusable Cantonese sample produces a paired MP3/LRC export;
- a user-owned local acceptance set checks real-world behavior on macOS and Windows without committing copyrighted audio.

## Acceptance criteria

- A candidate that differs only by a constant timeline offset is corrected without modifying lyric text.
- A candidate with material timing drift is not silently accepted.
- Medium-confidence evidence always reaches the review flow.
- Lyrics failure never turns a completed audio download into a failed Download Job.
- Original Lyrics Candidates and correction provenance remain inspectable.
- Automatic analysis terminates within 60 seconds on the defined CPU-only reference host.
- Exported Verified Lyrics use the same base filename as the MP3.

## References

- [LRCLIB API documentation](https://www.lrclib.net/docs)
- [SenseVoice](https://github.com/FunAudioLLM/SenseVoice)
- [Stable-ts](https://github.com/jianfch/stable-ts)
- [YouTube automatic captions](https://support.google.com/youtube/answer/6373554)
- [yt-dlp subtitle options](https://github.com/yt-dlp/yt-dlp)
- [MusicBrainz AcoustID guide](https://musicbrainz.org/doc/Guides/AcoustID)
