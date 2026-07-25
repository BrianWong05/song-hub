# Song Hub

Song Hub prepares personally selected music as car-ready local audio with lyrics, then exports chosen recordings to removable USB storage.

## Language

**Song**:
A musical work identified by its title and one or more Artists, independent of any particular recording or video.
_Avoid_: Track, video

**Artist**:
A person or group credited for a Song or a particular performance.
_Avoid_: Singer, YouTube channel

**Audio Source**:
A place a recording of a Song can come from — a site Song Hub can search, a site it can fetch a pasted link from, or the local disk.
_Avoid_: Source, provider, platform

**Source Reference**:
The identity of one recording: an Audio Source's namespace paired with that source's own identifier for it.
_Avoid_: Video ID, source ID, key

**Search Result**:
A recording offered by an Audio Source that may be the desired recording of a Song and can be inspected before selection.
_Avoid_: Song, download, video

**YouTube Session**:
An authenticated YouTube identity Song Hub borrows so its requests are treated as a person's rather than a bot's. Established once by signing in with a dedicated account, then renewed without further sign-in until YouTube invalidates it.
_Avoid_: Login, cookies, Google account

**Download Job**:
A request to turn one selected Search Result, or one imported local file, into a Library Track.
_Avoid_: Task, queue item

**Library Track**:
A confirmed local audio recording with its canonical metadata and any matched lyrics.
_Avoid_: Song, download

**Lyrics File**:
A synchronized `.lrc` text file paired by filename with one Library Track.
_Avoid_: Subtitle, transcript

**Lyrics Candidate**:
Lyrics and timing data proposed for a Library Track by an external source but not yet trusted.
_Avoid_: Verified lyrics, final lyrics

**Lyrics Resolution**:
The verified, review-needed, or missing outcome produced after evaluating Lyrics Candidates against a Library Track.
_Avoid_: Lyrics result, match

**Verified Lyrics**:
A Lyrics Candidate whose text and timing have been confirmed for the exact Library Track, possibly after one constant timing correction.
_Avoid_: Found lyrics, probable lyrics

**USB Export**:
A copy of selected Library Tracks and Lyrics Files prepared for a mounted USB drive.
_Avoid_: Sync, library
