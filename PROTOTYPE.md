# Song Hub core interaction prototype

> Three variants of the search-to-USB flow, switchable via `?variant=`, on the throwaway `/prototype/core-flow` route.

This branch answers one question: which interaction model best supports exact recording selection, a small download queue, lyric review, Library management, and USB export without exposing downloader settings?

Run it from this worktree:

```sh
npm run prototype
```

Open:

- `http://localhost:4173/prototype/core-flow?variant=A` — guided journey
- `http://localhost:4173/prototype/core-flow?variant=B` — Library workspace
- `http://localhost:4173/prototype/core-flow?variant=C` — visual pipeline

Use the floating bottom bar or the left/right arrow keys to switch. The prototype uses only in-memory sample state and makes no network requests or real downloads.
