# Platform Facts

## Contents
- Endpoints and limits
- Raw-host headers and why playback works
- Codec support matrix
- Autoplay and MediaError
- Pre-flight commands
- Browser test matrix

## Endpoints and limits

| Purpose | URL template | Notes |
|---|---|---|
| List folder | `https://api.github.com/repos/{o}/{r}/contents/{p}?ref={b}` | Max 1,000 entries per directory |
| Large folder | `https://api.github.com/repos/{o}/{r}/git/trees/{b}?recursive=1` | Check `truncated`; fetch subtrees if set |
| Media stream | `https://raw.githubusercontent.com/{o}/{r}/{b}/{p}/{f}` | Correct for non-LFS files |
| LFS media | `https://media.githubusercontent.com/media/{o}/{r}/{b}/{p}/{f}` | Required when the blob is a pointer |
| Web page | `https://github.com/{o}/{r}/blob/{b}/{p}/{f}` | Human-facing link only |

Unauthenticated API: 60 requests/hour/IP. The raw host is not an API and is not a CDN; treat
bulk hotlinking as abuse-prone rather than "unlimited".

## Raw-host headers and why playback works

```
content-type: application/octet-stream
content-disposition: attachment; filename="..."
accept-ranges: bytes
x-content-type-options: nosniff
```

- Top-level navigation to these URLs downloads. A links-only page cannot meet P1.
- `<video>`/`<audio>` sniff the container and ignore `Content-Disposition`.
- `nosniff` request-blocking applies **only** to script-like and `style` destinations
  (Fetch: "Should response to request be blocked due to nosniff?"). Media is not blocked.
- `application/octet-stream` is not CORB-protected; ORB intentionally allows audio/video by
  sniffing. Do not add a MIME-fixing proxy.
- `Accept-Ranges: bytes` is what makes seeking work.

## Codec support matrix

| Codec | Chrome | Edge (Chromium) | Firefox | Safari | Note |
|---|---|---|---|---|---|
| `avc1` H.264 + AAC | Yes | Yes | Yes | Yes | Universal default |
| `av01` AV1 | 70+ | 121+ (earlier needs the store extension) | 67+ | 17+, hardware only (A17 Pro / M3+) | Older Apple devices fail with code 4 |
| `vp09` VP9 | Yes | Yes | Yes | 14+ on macOS Big Sur 11.3+ / iOS 14+; file-based WebM varies | Not a blanket "no" |
| `hev1`/`hvc1` HEVC | 107+ where hardware decodes | Hardware-dependent | 134+ where hardware decodes | Yes | Hardware-gated, not licence-blocked |

Treat every non-H.264 row as device-dependent. Always ship the code-4 path and Download link.

## Autoplay and MediaError

Autoplay with sound is allowed after user interaction with the domain (click, tap, key).
Muted autoplay is always allowed. Calling `play()` synchronously inside a delegated `click`
handler satisfies the requirement; `await`, `setTimeout` or a promise chain before `play()`
breaks it. (iOS additionally suppresses autoplay in Low Power Mode — a Safari behaviour, not
a Chrome one.)

| `video.error.code` | Meaning | Message |
|---|---|---|
| 1 | Aborted | Ignore — a newer click superseded it |
| 2 | Network | "Network error — click the file again." |
| 3 | Decode | "Decode error — file may be corrupt." |
| 4 | Source unsupported | "Unsupported codec/container here — try Chrome/Edge/Firefox, or Download." |

`play()` promise rejections: `AbortError` (ignore), `NotAllowedError` (press-play hint),
`NotSupportedError` (same guidance as code 4).

## Pre-flight commands

```bash
curl -sI "{raw_url}" | grep -iE 'content-type|content-disposition|accept-ranges|x-content-type-options'
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -of default=nw=1 "{raw_url}"
```

Slow start with a valid codec usually means the `moov` atom is at the end; the owner can
remux once: `ffmpeg -i in.mp4 -c copy -movflags +faststart out.mp4`.

## Browser test matrix

| Test | Expected |
|---|---|
| Chrome/Edge/Firefox: left-click a media row | Plays immediately with sound; status "Playing: …" |
| Seek mid-file | Works, no console errors |
| Rapid-click three rows | Last click wins; no unhandled rejections |
| Test playback button | Names the container: `mp4` / `webm` / `audio` / `lfs` / `html` / `unknown` |
| Safari macOS + iOS | Plays H.264; AV1 only on recent hardware; otherwise code-4 message + Download |
| iOS inline | Player stays inline (`playsinline`), no forced fullscreen |
| `file://` vs `https://` | Identical behaviour; Sync and probe work from `file://` |
| JavaScript disabled | List renders; links open raw files as downloads; `<noscript>` visible |
| Keyboard only | Tab to a row, Enter plays; filter and Prev/Next operable |
| Filter active, then Next | Navigates only visible rows |
| Throttled network | "Buffering…" then recovers |
| Sync after rate limit | Friendly message; baked list intact |
| Console across all flows | Zero errors or warnings |
