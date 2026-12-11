# Platform Facts

## Contents
- Endpoints and limits
- Raw-host headers and why playback works
- Range requests and the bounded probe
- Resolved inventory contract
- Codec support matrix
- Codec truth when raw is blocked (Blobs API)
- Autoplay and MediaError
- Pre-flight commands
- Synthetic LFS + name-encoding regression (offline, no egress)
- Browser test matrix

## Endpoints and limits

| Purpose | URL template | Notes |
|---|---|---|
| List folder | `https://api.github.com/repos/{o}/{r}/contents/{p}?ref={b}` | Max 1,000 entries; **returns an object on error** |
| Resolve ref | `https://api.github.com/repos/{o}/{r}/commits/{b}` | `commit.tree.sha` → root tree |
| Folder tree | `https://api.github.com/repos/{o}/{r}/git/trees/{sha}` | Non-recursive walk avoids `truncated` entirely |
| Large folder | `https://api.github.com/repos/{o}/{r}/git/trees/{b}?recursive=1` | Whole repo; check `truncated`; filter prefix **and** direct children |
| Blob bytes | `https://api.github.com/repos/{o}/{r}/git/blobs/{sha}` | Exact blob with `Accept: application/vnd.github.raw` — the codec probe route when raw is blocked (no Range; full blob; ~100 MB cap) |
| Media stream | `https://raw.githubusercontent.com/{o}/{r}/{b}/{p}/{f}` | Correct for non-LFS files |
| LFS media | `https://media.githubusercontent.com/media/{o}/{r}/{b}/{p}/{f}` | Required when the blob is a pointer |
| Web page | `https://github.com/{o}/{r}/blob/{b}/{p}/{f}` | Human-facing link only |

Unauthenticated API: 60 requests/hour/IP. The raw host is not an API and is not a CDN; treat
bulk hotlinking as abuse-prone rather than "unlimited". `fetch_inventory.py` prints its own
`api_requests` spend in its summary and `run_pipeline.py` prints the per-run total after the
gates — the budget never needs counting by hand (v2.5.0 audit F6). Future consideration (v2.4.0 audit
I1): a Sync press could spend less quota with conditional requests (`If-None-Match` + a
stored ETag; a 304 reportedly does not count against the core limit) — but that report was
**Reasoned, not verified** against current GitHub REST docs, so verify the quota treatment
of 304s before implementing; Sync today spends 1 request per press regardless.

Size units: the page's badge and per-row sizes are **MiB** (2^20 bytes, `1048576`),
labelled as such — 2162.9 MiB for 2,268,000,793 bytes (2268.0 decimal MB). The builder
and the template's `mb()` compute the same value in lockstep (P8); do not change the
unit label on one side only. Mixed folders (v2.6.0, v2.5.0 audit F7): the badge reads
`N media · M files · X MiB` — a media-only folder keeps the historical `M files · X MiB`.
Audio-only files play through the shared `<video>` surface (functional); an optional
per-type `<audio>` element is a future consideration — it carries a P8 lockstep cost
and needs the browser matrix first.

## Raw-host headers and why playback works

```
content-type: application/octet-stream
content-disposition: attachment; filename="..."
accept-ranges: bytes
x-content-type-options: nosniff
```

- Top-level navigation to these URLs downloads. A links-only page cannot meet P1.
- `<video>`/`<audio>` sniff the container and ignore `Content-Disposition`.
- `nosniff` request-blocking applies **only** to script-like and `style` destinations. Media is not blocked.
- `application/octet-stream` is not CORB-protected; ORB intentionally allows audio/video by
  sniffing. Do not add a MIME-fixing proxy.
- `Accept-Ranges: bytes` is what makes seeking work.

## Range requests and the bounded probe

`Range: bytes=0-1023` is a *request*, not a guarantee. A host, proxy or service worker that
ignores it replies `200` with the full body — `r.arrayBuffer()` then buffers the entire file
(the largest relax4 clip is 87.9 MB). The template therefore:

1. `206` → `arrayBuffer()` (already bounded);
2. otherwise, if `body.getReader` exists → read **one** chunk, `cancel()`, use it;
3. otherwise → throw `host ignored Range; refusing a full download`.

Python side: `probe_lfs` sends `Range: bytes=0-127` and reads at most 128 bytes.

## Resolved inventory contract

`build_player.py` writes `{out}.inventory.json`:

```json
{"schema": "github-folder-playlist/resolved-v1", "generated": "YYYY-MM-DD",
 "repo": "o/r", "ref": "main", "path": "p", "enumeration": "contents|trees",
 "cfg": {"raw": "...", "media": "...", "blob": "...", "folder": "...", "api": "..."},
 "skipped": [], "files": [{"name": "...", "size": 0, "sha": "...",
                           "media": true, "lfs": true, "url": "https://..."}]}
```

`lfs` is tri-state: `true` pointer, `false` real bytes, `null` **probe failed**. Verify against
this file: it is the only artifact that knows which host each row must use. A raw inventory
has no `lfs` key, so LFS builds false-red and mis-resolved builds false-green against it.

## Codec support matrix

| Codec | Chrome | Edge (Chromium) | Firefox | Safari | Note |
|---|---|---|---|---|---|
| `avc1` H.264 + AAC | Yes | Yes | Yes | Yes | Universal default |
| `av01` AV1 | 70+ | 121+ (earlier needs the store extension) | 67+ | 17+, hardware only (A17 Pro / M3+) | Older Apple devices fail with code 4 |
| `vp09` VP9 | Yes | Yes | Yes | 14+ on macOS Big Sur 11.3+ / iOS 14+; file-based WebM varies | Not a blanket "no" |
| `hev1`/`hvc1` HEVC | 107+ where hardware decodes | Hardware-dependent | 134+ where hardware decodes | Yes | Hardware-gated, not licence-blocked |

Treat every non-H.264 row as device-dependent. Always ship the code-4 path and Download link.
Filename prefixes (`av`, `gv`, `1080`) are **hints, not evidence** — only `ffprobe` settles it.
The v2.4.0 runs produced counterexamples in both directions: relax9's `2160.av50.mp4` was
**H.264 despite its `av` prefix**, and relax10's four sampled `av*` files were all plain
H.264 + AAC. relax9's `720.av9.mp4` carried one AV1 video stream and **no audio track at
all** — a silent clip is a property of the source, not a playback fault; the page names it
at load time ("No audio track in this file - silence is expected.").

**Sampling strategy for large folders** (probing every file is impractical — relax9 is
1.27 GB): probe the first row, one file per resolution family, the smallest file, and any
prefix anomaly; label every unsampled row **Assumed** and hand off the per-family `ffprobe`
command so the user can settle the rest. Never present a prefix-derived guess as probed
truth.

## Codec truth when raw is blocked (Blobs API)

Split egress (`api.github.com` reachable, `raw.githubusercontent.com` blocked) still allows
byte-exact codec probes: fetch the blob through the Git Blobs API and run local `ffprobe` on
the exact bytes:

```bash
curl -s -H "Accept: application/vnd.github.raw" \
  "https://api.github.com/repos/{o}/{r}/git/blobs/{file_sha}" -o sample.mp4
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -of default=nw=1 sample.mp4
```

Assert the downloaded byte length equals the Contents-API `size` for that file before
trusting the probe (the v2.4.0 runs did, on 9 files). Tradeoffs: **1 API request per file**,
no Range support (the full blob transfers — a 46 MB sample nearly blew a 20 s per-call
budget), and a ~100 MB blob cap, so sample, do not bulk-probe. One observed fact that keeps
the media host honest: a `media.githubusercontent.com` 404 for a **non-LFS** path means the
host is *alive*, not unreachable.

## Autoplay and MediaError

Autoplay with sound is allowed after user interaction with the domain (click, tap, key).
Muted autoplay is always allowed. Calling `play()` synchronously inside a delegated `click`
handler satisfies the requirement; `await`, `setTimeout` or a promise chain before `play()`
breaks it. (iOS additionally suppresses autoplay in Low Power Mode.)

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
# headers
curl -sI "{raw_url}" | grep -iE 'content-type|content-disposition|accept-ranges|x-content-type-options'
# codec truth — run one per filename family, not just the first file
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -of default=nw=1 "{raw_url}"
# LFS pointer check (first bytes of a suspect <1 KB file)
curl -s -r 0-127 "{raw_url}" | head -c 60
# automatable header/Range/container probe (JSON evidence; build-time only)
python3 scripts/preflight.py "{raw_url}"
# full chain
python3 scripts/fetch_inventory.py --repo {o}/{r} --ref {b} --path {p} --out inventory.json
python3 scripts/build_player.py inventory.json --repo {o}/{r} --ref {b} --path {p} \
  --template assets/player-template.html --out player.html --lfs-check
python3 scripts/verify.py player.html player.html.inventory.json
```

Slow start with a valid codec usually means the `moov` atom is at the end; the owner can
remux once: `ffmpeg -i in.mp4 -c copy -movflags +faststart out.mp4`.

Recon note (G4): `fetch_inventory.py` reports `numbering_gaps` as the **union** of clip
numbers across all families and (v2.5.0) `numbering_gaps_by_family` — gaps within each
prefix family's own span (`1080.av*` vs `720.gv*`, …), which is the honest view for
mixed-resolution folders (relax10's union is gap-free while each family alone is missing
the other's numbers). Treat both as hints; the family key is the filename prefix before
the trailing clip number.

## Synthetic LFS + name-encoding regression (offline, no egress)

relax4/relax5 contained zero sub-1 KB media, so the LFS branch was never exercised on
real data. This fixture exercises it deterministically with a local stand-in host —
and since v2.6.0 it also gates the name-encoding parity on adversarial filenames
(v2.5.0 audit F3: both real folders were ASCII, so `space`/`unicode`/`!*'()` names
were never exercised anywhere outside prose).

```bash
python3 scripts/fixtures/run_lfs_regression.py --skill-dir . --json lfs_report.json
python3 scripts/fixtures/run_lfs_regression.py --skill-dir . --slow   # adds the 12 s timeout case
```

The fixture resolves the skill root from its own file location, so bare invocation
(`python3 scripts/fixtures/run_lfs_regression.py`) works from any cwd; `--skill-dir` remains
available for explicit overrides. Scratch files (lfs_inv.json, lfs_*.html) land in the
current working directory.

Only the transport is substituted; `probe_lfs`, `main()`, the sidecar and `verify.py`
all run unmodified, and the shim refuses any non-fixture URL. Exit 0 = all cases as
specified; a `KNOWN-GAP` line is an expected deviation with a tracked finding.

| Case | Build exit | Verify (sidecar) | Proves |
|---|---|---|---|
| L1 resolved | 0 | 0 | pointer -> media host, tag LFS |
| L2 404 / L3 reset | 3 | 1 (#27) | tri-state null, never a guess |
| L4 override | 0 | 1 (#27) | override cannot silence the verifier |
| L5 small real media | 0 | 0 | gate is not a size heuristic |
| L6 no --lfs-check | 3 | 1 (#27) | unprobed suspect = unknown (F15), exit 3 |
| L8 Range ignored | 0 | 0 | Python read bounded to 128 B |
| L9 1023/1024 | 0 | 0 | gate boundary exact |
| L10 mixed folder | 0 | 0 | non-media listed too; natural order av1 < av2 < av10 (P7/P8) |
| L11 error object | 2 | — | shape guard |
| L12 hang (--slow only) | 3 | 1 (#27) | timeout resolves to named unknown, never a guess |
| L13 encoding parity | 0 | 0 | unicode/space/`!*'()` names — exact %20/UTF-8-hex bytes on both sides of the parity |
| L14 encoding drift | 0 | 1 (#33) | a builder whose JSSAFE drifts cannot ship green (verify recomputes) |

L7 is retired (no case carries that id); 13 cases total, L12 included only with `--slow`, and
L13/L14 (v2.6.0) gate the `quote(safe="!*'()")` ↔ `encodeURIComponent` parity — the same
gap the v2.5.0 audit flagged (F3) as never exercised on live adversarial data.

Still deferred: the browser `head()` bounded read and real GitHub LFS behaviour.

## Browser test matrix

| Test | Expected |
|---|---|
| Chrome/Edge/Firefox: left-click a media row | Plays immediately with sound where the source has an audio track; status "Playing: …" |
| A clip with no audio track | Named status at load time: "No audio track in this file - silence is expected." — silence is the source's property, not a fault |
| Seek mid-file | Works, no console errors |
| Rapid-click three rows | Last click wins; no unhandled rejections |
| Test playback button | Probes the **selected** row (else first visible); names it and the container: `mp4`/`webm`/`audio`/`lfs`/`html`/`unknown` |
| Probe on a host that ignores Range | One chunk read then cancelled, or a named refusal — never a full-file download |
| **Order after Sync** | Identical to the baked order (`av2` before `av10`); badges identical (P8) |
| **Sync with an unreachable raw host** | "LFS unverified: …" warning, rows tagged `LFS?`, baked list otherwise intact |
| Safari macOS + iOS | Plays H.264; AV1 only on recent hardware; otherwise code-4 message + Download |
| iOS inline | Player stays inline (`playsinline`), no forced fullscreen |
| `file://` vs `https://` | Identical behaviour; Sync and probe work from `file://` |
| JavaScript disabled | List renders; links open raw files as downloads; `<noscript>` visible |
| Keyboard only | Tab to a row, Enter plays; filter and Prev/Next operable |
| Filter active, then Next | Navigates only visible rows |
| Throttled network | "Buffering…" then recovers |
| Sync after rate limit | Friendly message; baked list intact |
| Console across all flows | Zero errors or warnings |
