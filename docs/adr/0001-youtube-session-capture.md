# Capture the YouTube Session from a Song-Hub-launched Chrome via DevTools Protocol

YouTube refuses some public recordings until the request proves it comes from a person, and yt-dlp accepts only cookies as that proof — it explicitly refuses both OAuth and password login for YouTube. So Song Hub launches the installed Chrome against its own profile directory with a loopback debug port, lets the user sign in with a dedicated throwaway account, and reads the resulting cookies over the DevTools Protocol. Chrome decrypts them itself and hands them to its own debugger, so the same code works on every platform.

## Considered options

- **Read the user's existing browser cookie jar** (what we shipped first). Uses the main Google account, which yt-dlp's own wiki warns can be banned; cookies rotate underneath us because the browser keeps being used; and Chrome 127+ App-Bound Encryption makes it *impossible* on Windows ([yt-dlp#15401](https://github.com/yt-dlp/yt-dlp/issues/15401)).
- **Manual `cookies.txt` import.** Works everywhere and depends on nothing, but requires the export/import ritual on every renewal.
- **A Firefox profile on Windows** (Firefox stores cookies unencrypted). Fails in the case that motivates it: a Windows machine with only Chrome installed.
- **Google OAuth sign-in inside the app.** Impossible twice over. An OAuth token is an API credential, not a web session cookie, and no conversion between them exists; and Google refuses sign-in inside embedded webviews with `disallowed_useragent`.
- **Auto-exporting `cookies.txt` by reading our own Chrome profile.** Requires reading the encrypted cookie database, which is the exact thing Windows blocks — it fails wherever the first option fails.

## Consequences

- Song Hub holds a live Google session credential in plaintext in its data directory, and the retained Chrome profile holds the same secret. This is tolerable only because the account is disposable; it must never be a primary Google identity.
- The debug port is readable by any local process while open, so it binds loopback only, uses a random free port per launch, and Chrome is killed the moment capture succeeds.
- The profile is retained deliberately as a renewal key: relaunching it headless lets Google refresh an invalidated session without the user signing in again.
- The DevTools client is ~60 hand-rolled stdlib lines rather than a dependency. Connections are short-lived — open, call `Storage.getCookies`, close — which avoids the ping frames and fragmentation a minimal client would mishandle.
