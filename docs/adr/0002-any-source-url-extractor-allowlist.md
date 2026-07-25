# Accept any yt-dlp-supported URL, with yt-dlp's extractor allowlist as the trust boundary

Song Hub reduced every pasted URL to an 11-character YouTube video ID or rejected it, so no user-supplied string ever reached yt-dlp. Widening to other Audio Sources — Bilibili, QQ Music, NetEase, Kuwo and the rest — turns that regex into a per-site allowlist someone has to hand-extend forever. So Song Hub now accepts any `https://` URL and hands it to yt-dlp configured with `allowed_extractors: ['default', '-generic']` and `noplaylist: True`. yt-dlp's own extractor table becomes the boundary: each of its ~1,750 named extractors matches only its own hosts, while `file:///etc/passwd` and arbitrary hosts match nothing and are refused before any request is made. Library Track identity falls out of the same call as `extractor_key` + `id`, so no per-site canonicalizer is needed either.

## Considered options

- **Keep canonicalize-or-reject and add a canonicalizer per site.** Preserves the original boundary exactly and fails a bad paste locally, before any network call. But it delivers only the sites someone hand-wrote, each new one is a code change, and the shape it protects against — a raw string reaching yt-dlp — is already covered more thoroughly by yt-dlp's own extractor matching.
- **Pass the raw URL through with yt-dlp's defaults.** Rejected outright: by default yt-dlp routes anything unrecognized to its Generic extractor, which will fetch it. `file:///etc/passwd` matches Generic. With LAN mode able to run passwordless, that is a local-file-read and SSRF primitive reachable by anyone on the Wi-Fi.
- **Hybrid — canonicalize YouTube and Bilibili, pass the rest through.** Keeps the fast local rejection on the two sites used daily. Rejected as two mechanisms doing one job, for a saving of one network round-trip on a paste.

## Consequences

- **`-generic` is a security control, not a tuning flag.** Re-enabling the Generic extractor, or dropping the `allowed_extractors` entry while "simplifying" the options dict, restores the `file://` hole. Any change to it needs a test asserting that `file:///etc/passwd` resolves to no extractor.
- A bad paste is now rejected *after* a metadata request rather than by a local regex, so the failure arrives a second later and costs one network call.
- `noplaylist` carries what URL canonicalization used to do by stripping `list=`; without it a pasted playlist link expands to the whole playlist, which is out of scope.
- Song Hub inherits every site yt-dlp supports, including ones never tested here. The failure taxonomy absorbs this by classifying on yt-dlp's typed `UnsupportedError` and `GeoRestrictedError` rather than on English error strings, which were only ever matched against YouTube's wording.
- Sources that require their own credentials still fail. A QQ Music track behind 綠鑽 raises login-required and is reported as 不在支援範圍 with no retry; making it work would need y.qq.com cookies, which the YouTube-and-Chrome-specific capture in ADR 0001 does not provide.
