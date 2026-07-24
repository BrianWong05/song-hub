# Song Hub interaction prototypes

## Resolved: core interaction

The user selected **A — guided journey** from the original search-to-USB comparison. The original primary source remains available at `/prototype/core-flow?variant=A|B|C`.

## Open: lyrics confirmation

> Three lyrics-confirmation page variants, switchable via `?variant=`, inside the selected guided-journey direction on `/prototype/confirm-lyrics`.

This branch answers one question: which page best helps a nontechnical user preview synchronized lyrics, understand a timing warning, correct the global offset, approve the LRC, or keep the MP3 without lyrics?

Run it from this worktree:

```sh
npm run prototype
```

Open:

- `http://localhost:4173/prototype/confirm-lyrics?variant=A` — guided listening check
- `http://localhost:4173/prototype/confirm-lyrics?variant=B` — line-by-line timeline
- `http://localhost:4173/prototype/confirm-lyrics?variant=C` — immersive karaoke preview

Use the floating bottom bar or the left/right arrow keys to switch. The prototype uses only in-memory sample state and makes no network requests or real downloads.
