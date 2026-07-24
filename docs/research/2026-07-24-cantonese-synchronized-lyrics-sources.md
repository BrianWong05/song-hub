# Cantonese synchronized-lyrics sources: coverage and constraints

Date: 2026-07-24

## Decision

For Song Hub's current private/local MVP:

1. Use LRCLIB as a best-effort **Lyrics Candidate** provider. Search with title and artist variants, deduplicate records, filter candidates by the downloaded recording's duration, and verify timing against the audio before producing **Verified Lyrics**.
2. Treat a YouTube caption track as the best timing evidence only when the user owns the video, can edit it, or has separate authorization to obtain the caption file. The official YouTube API does not provide a compliant way to download arbitrary public-video captions.
3. Do not integrate Musixmatch into the current YouTube-download-plus-STT pipeline without a separate Musixmatch agreement and rights review. Its API terms conflict with that pipeline.
4. Keep local STT-assisted comparison, manual LRC import, and the lyrics editor as required fallbacks. Never fail the MP3 download merely because lyrics are missing or uncertain.

The LRCLIB probe below found at least one exact-title/artist synchronized candidate for 19 of 20 selected Cantonese songs. This is a reproducible convenience sample, not an estimate of overall Cantonese catalog coverage. It also exposed enough metadata, duration, script, and rights uncertainty that LRCLIB cannot be treated as an authoritative answer without verification.

This note analyzes product and service constraints, not legal advice. Private or non-commercial use does not by itself remove the platform and copyright constraints described below.

## Documented facts

### YouTube captions

- A YouTube caption track belongs to exactly one video. Its resource includes a BCP-47 language tag, a track kind (`standard`, `ASR`, or `forced`), processing status, and whether YouTube synchronized the track or used uploaded time codes. This makes an authorized caption track strong evidence for the exact video's timeline. [YouTube caption resource](https://developers.google.com/youtube/v3/docs/captions)
- `captions.list` returns caption-track metadata but not the caption text, costs 50 quota units, and requires OAuth authorization. [YouTube `captions.list`](https://developers.google.com/youtube/v3/docs/captions/list)
- `captions.download` can return SRT, VTT, TTML, SBV, or SCC, costs 200 quota units, and requires the authenticated user to have permission to edit the video. It therefore cannot officially download captions for an arbitrary public music video. [YouTube `captions.download`](https://developers.google.com/youtube/v3/docs/captions/download)
- The general YouTube Terms allow personal, non-commercial viewing/listening but restrict downloading content and automated access unless the service expressly authorizes it or the necessary permission has been obtained. [YouTube Terms of Service](https://www.youtube.com/static?template=terms)
- For API clients, YouTube separately prohibits downloading, caching, storing, or offering offline playback of audiovisual content without prior written approval; separating audio from video; and using undocumented access paths. [YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies)

**Inference for Song Hub:** creator-provided captions are technically ideal because they share the selected video's timeline, but `yt-dlp` extraction of an arbitrary public video's audio or captions is not made compliant merely by keeping the app private or non-commercial. Product copy should not present that path as authorized by YouTube. A rights-safe path would accept a caption/audio file the user is entitled to use, or operate on the user's own/editable video.

### LRCLIB

- LRCLIB describes its API as free, open to all users without an API key, and subject to a non-numeric “generous” rate limit. Clients must identify themselves. The documentation asks clients to serialize requests with a 200–500 ms delay, honor `429` and `Retry-After`, and avoid batch bursts. [LRCLIB API documentation](https://lrclib.net/docs)
- `/api/search` accepts a general query or track name plus optional artist/album fields, returns complete lyric records including `plainLyrics` and `syncedLyrics`, is capped at 20 results, and has no pagination. [LRCLIB search documentation](https://lrclib.net/docs#search-for-lyrics-records)
- `/api/get` requires title, artist, album, and duration. Duration must match the stored record within ±2 seconds. [LRCLIB exact-match documentation](https://lrclib.net/docs#get-lyrics-with-a-tracks-signature)
- Records do not expose a language, locale, script, provenance, submitter, or confidence field. That absence is visible in the documented response schema. [LRCLIB API documentation](https://lrclib.net/docs)
- LRCLIB publishes database dumps; the current dump page does not state a content license. [LRCLIB database dumps](https://lrclib.net/db-dumps)
- The LRCLIB server source is MIT-licensed, but the license text applies to the software. At repository commit `ab7ce79d084d6f3cf8852c1f501b587aba900fff`, the public homepage, API docs, README, and LICENSE did not grant a separate license for the database or underlying lyric texts. [Pinned LRCLIB README](https://github.com/tranxuanthang/lrclib/blob/ab7ce79d084d6f3cf8852c1f501b587aba900fff/README.md) · [Pinned LRCLIB LICENSE](https://github.com/tranxuanthang/lrclib/blob/ab7ce79d084d6f3cf8852c1f501b587aba900fff/LICENSE)

**Inference for Song Hub:** free API access and an MIT server license should not be treated as a copyright license for the lyric content. LRCLIB is technically usable as a local candidate source, but a distribution or public-hosting decision would require a separate rights review.

### Musixmatch

- Musixmatch presents its API as a licensed lyrics/catalog service and requires an API key. [Musixmatch API introduction](https://docs.musixmatch.com/lyrics-api/introduction)
- Its API terms define Musixmatch Data to include lyrics, synchronized lyrics, and metadata. The default grant is non-commercial and can be subject to fees and additional written terms. [Musixmatch API Terms](https://developer.musixmatch.com/terms)
- Those terms require the integrator to obtain necessary third-party permissions; prohibit combining Musixmatch Data with illegal music streaming or downloading; prohibit AI/ML use without prior written approval; require attribution; and require deletion of Musixmatch Data when the agreement ends. [Musixmatch API Terms](https://developer.musixmatch.com/terms)
- The public pages examined do not publish a fixed universal request limit or Cantonese coverage figure; actual access and limits must be confirmed for the issued key or contract.

**Inference for Song Hub:** Musixmatch is a credible licensed provider for a differently structured product, but it is not a drop-in lawful substitute for LRCLIB in this MVP. The current YouTube extraction path and STT-based verification create direct terms conflicts unless Musixmatch approves the use in writing.

## Reproducible LRCLIB Cantonese probe

### Method

- Date: 2026-07-24.
- Sample: 20 researcher-selected, well-known Cantonese song/artist pairs across multiple decades. The list was fixed before querying and is fully shown below. It is not random and is not a chart-derived population sample.
- Request: one sequential `GET https://lrclib.net/api/search?track_name=<title>&artist_name=<artist>` per pair, with header `Lrclib-Client: Song Hub research/0.1 (https://github.com/BrianWong05/song-hub)` and a 350 ms delay.
- Matching: normalize provider and requested strings with Unicode NFKC, lowercase them, and remove punctuation, symbols, and whitespace. Count a record as exact when normalized titles are equal and the normalized provider artist contains the requested artist.
- Synchronized candidate: an exact record whose `syncedLyrics` is non-empty.
- Important limitation: this probe measures discoverability by title/artist, not correctness for a particular recording. It deliberately did not filter by album or duration.

Example request:

```sh
curl -H 'Lrclib-Client: Song Hub research/0.1 (https://github.com/BrianWong05/song-hub)' \
  'https://lrclib.net/api/search?track_name=%E6%B5%B7%E9%97%8A%E5%A4%A9%E7%A9%BA&artist_name=Beyond'
```

### Results

| Song | Artist | Records returned | Exact records | Exact records with synced lyrics |
|---|---|---:|---:|---:|
| 海闊天空 | Beyond | 20 | 20 | 20 |
| 光輝歲月 | Beyond | 20 | 20 | 20 |
| 喜歡你 | Beyond | 20 | 20 | 20 |
| 真的愛你 | Beyond | 20 | 20 | 20 |
| 千千闋歌 | 陳慧嫻 | 20 | 20 | 0 |
| 夕陽之歌 | 梅艷芳 | 20 | 20 | 20 |
| 富士山下 | 陳奕迅 | 20 | 20 | 20 |
| 單車 | 陳奕迅 | 20 | 20 | 20 |
| 約定 | 王菲 | 2 | 2 | 2 |
| 追 | 張國榮 | 20 | 20 | 18 |
| 風繼續吹 | 張國榮 | 20 | 20 | 18 |
| 愛在深秋 | 譚詠麟 | 20 | 20 | 20 |
| 一生何求 | 陳百強 | 20 | 20 | 20 |
| 紅日 | 李克勤 | 16 | 8 | 4 |
| 友情歲月 | 鄭伊健 | 20 | 19 | 19 |
| 終身美麗 | 鄭秀文 | 20 | 20 | 19 |
| 似是故人來 | 梅艷芳 | 20 | 20 | 19 |
| 少女的祈禱 | 楊千嬅 | 16 | 16 | 16 |
| 囍帖街 | 謝安琪 | 20 | 19 | 19 |
| 越難越愛 | 吳若希 | 8 | 2 | 2 |
| **Total** |  | **362** | **346** | **316** |

Nineteen of the 20 queries had at least one synchronized candidate. This should be read as “promising on this convenience sample,” not “95% Cantonese coverage.” The maximum-20 cap also censors the true number of candidates for many rows.

### What the probe revealed

1. **Title and artist are insufficient to select the recording.** Exact-title/artist candidates often had very different durations. For example, synchronized `海闊天空` results ranged from about 239.6 to 491.3 seconds, while `終身美麗` included results from about 202.8 to 633.8 seconds. These may represent edits, live versions, covers, compilations, or bad metadata. Song Hub must compare against the downloaded audio duration and reject large drift.
2. **A popular song may have only plain lyrics.** All 20 exact `千千闋歌` records in this query had `plainLyrics` but no `syncedLyrics`. The MP3 should remain valid, while the Lyrics Resolution becomes `review-needed` or `missing` until alignment/manual editing succeeds.
3. **Chinese title variants are brittle.** On the same date, `千千闋歌` + `陳慧嫻` returned 20 records, but queries using `千千闕歌` or Simplified `千千阙歌` returned zero. One returned plain lyric itself used `千千闕歌`, showing that metadata and lyric-body glyph choices can differ. [Traditional-title query](https://lrclib.net/api/search?track_name=%E5%8D%83%E5%8D%83%E9%97%8B%E6%AD%8C&artist_name=%E9%99%B3%E6%85%A7%E5%AB%BB) · [alternate-Traditional query](https://lrclib.net/api/search?track_name=%E5%8D%83%E5%8D%83%E9%97%95%E6%AD%8C&artist_name=%E9%99%B3%E6%85%A7%E5%AB%BB) · [Simplified query](https://lrclib.net/api/search?track_name=%E5%8D%83%E5%8D%83%E9%98%99%E6%AD%8C&artist_name=%E9%99%B3%E6%85%A7%E5%AB%BB)
4. **The API cannot tell Cantonese from Mandarin or Traditional from Simplified.** Script and language must be inferred from text, metadata, and audio evidence; provider metadata alone cannot decide.

## Traditional/Simplified and matching policy

1. Store the provider's original title, artist, lyric text, record ID, duration, source, retrieval time, and caption language/track kind when available.
2. Search LRCLIB using the original metadata plus bounded variants: Traditional conversion, Simplified conversion, normalized punctuation/spacing, and explicit user-confirmed aliases. Deduplicate by LRCLIB ID.
3. Treat Chinese conversion as search normalization only. Never use conversion as evidence that lyrics match the performance.
4. Prefer Traditional Chinese for Song Hub's display/export, but preserve the original provider text for audit and allow the user to choose it.
5. Score candidates using title, artist, album when known, and especially duration. Use local STT only as comparison/alignment evidence; do not replace lyric wording with STT output.
6. A YouTube BCP-47 language tag and `standard` versus `ASR` track kind are useful hints, not guarantees of Cantonese wording, script, transcription quality, or musical timing.

## Required failure handling

| Failure | Required behavior |
|---|---|
| No caption or LRCLIB hit | Keep MP3; mark lyrics `missing`; offer manual LRC import/editor. |
| Only plain lyrics | Attempt bounded local alignment; otherwise mark `review-needed`. |
| Candidate duration differs materially | Reject as a recording mismatch; do not “fix” with time stretching. |
| Constant timing offset with otherwise strong evidence | Permit bounded offset correction and preserve the original offset/provenance. |
| Nonlinear drift, missing verses, live intro, medley, or alternate arrangement | Reject automatic verification; require another candidate or human review. |
| Simplified/Traditional or title-alias mismatch | Search normalized variants, preserve originals, and require audio/text evidence before verification. |
| LRCLIB `429` | Stop requests and honor `Retry-After`; keep sequential throttling. |
| YouTube public caption accessible only through an undocumented extractor | Treat as a platform-terms risk, not an official supported API path. |
| Musixmatch key/contract unavailable or incompatible | Do not scrape or cache around the restriction; skip the provider. |

## Coverage still unknown

- No first-party source examined publishes a Cantonese coverage percentage for YouTube captions, LRCLIB, or Musixmatch.
- A 20-song convenience probe cannot establish catalog-wide coverage or accuracy.
- A reproducible YouTube top-result caption probe was attempted with `yt-dlp --dump-single-json --skip-download 'ytsearch1:海闊天空 Beyond Official MV'`, but YouTube returned a bot-verification requirement in this environment. No YouTube caption-coverage number is claimed.
- Before release, evaluate a user-relevant benchmark with fixed video IDs and recording durations: at least 100 Cantonese tracks across decades, studio/live/karaoke/cover variants, and both Traditional/Simplified metadata. Record source hit, exact-duration hit, text correctness, timing drift, and human-review outcome.

## Acceptance criteria for the source adapter

- Never auto-verify on title/artist alone.
- Persist provenance and original provider content.
- Filter by recording duration before STT comparison.
- Distinguish creator/standard captions from ASR captions.
- Keep the MP3 independently of lyrics success.
- Expose `verified`, `review-needed`, and `missing` outcomes.
- Back off correctly on provider limits.
- Do not claim a provider grants lyric rights unless its terms explicitly do.
