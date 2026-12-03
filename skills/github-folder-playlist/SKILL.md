---
name: github-folder-playlist
version: 1.2.0
description: >-
  Builds a single self-contained HTML file that presents every media file in a
  public GitHub repository folder as a clickable list, and streams the selected
  file in-page on click with sound in Chrome and compatible browsers. Works from
  both `file://` and `https://` without a backend.
tags: [github, html, video, streaming, autoplay, playlist, zero-dependency]
compatibility: Chrome 70+, Edge 79+, Firefox 67+, Safari 17+ (codec-dependent)
author: OpenClaw skill collection
license: MIT
last_verified: 2026-12-04
---
```

---

## 1. Purpose & Scope

This skill teaches you to **reliably deliver a production-grade, zero-dependency HTML playlist** for the contents of a public GitHub folder. It is not a generic "make a video player" skill — it specifically addresses the intersection of:

- GitHub's hosting behaviors (raw URLs, Contents API, CORS, rate limits, MIME handling)
- Browser media-element quirks (container sniffing, autoplay policy, Range requests)
- Production requirements (security, progressive enhancement, graceful failure)

**Out of scope**: private repos, authenticated access, transcoding, custom CDNs, server-side rendering.

---

## 2. When to Use This Skill

✅ **Apply when** the user asks to:
- Build an HTML page that lists and plays all videos/audio from a GitHub folder
- Make clicking a GitHub-hosted file play it "automatically" in the browser
- Create a zero-install media playlist for a public repo directory
- Solve the problem of `raw.githubusercontent.com` triggering downloads instead of playback

❌ **Do not apply when**:
- The target is a single known file (just link to it with `<video>`)
- The folder is private (this skill assumes public access; the API pattern still works but auth adds complexity)
- The user wants streaming via HLS/DASH, transcoding, or DRM
- The request is "embed GitHub videos in Markdown" (different constraint set — see §13)

---

## 3. Operating Principles

These invariants must hold for every output of this skill. If any is violated, the result is unacceptable.

| # | Principle | Rationale |
|---|---|---|
| P1 | **One click, one play** — left-click on a listed file starts playback with sound in the in-page player, with no secondary "▶ press to play" step | This is the user's core requirement; anything less is a regression |
| P2 | **Honest links** — every listed file is a real `<a href>` with a copyable URL, middle-clickable, working with JS disabled | Progressive enhancement over fragile client-only behavior |
| P3 | **Fail loud, fail specific** — codec failures, network errors, and autoplay blocks produce named status messages, never silent blank boxes | Trust over optimism |
| P4 | **Zero runtime dependencies** — single self-contained `.html` file, no CDNs, no frameworks, no build step | Survives any hosting environment and works from `file://` |
| P5 | **Baked + refreshable** — the file list is embedded at build time but can be re-read from the GitHub Contents API at runtime | Survives folder drift without rebuilding |
| P6 | **CSP-locked** — only the three GitHub hosts are whitelisted; no `unsafe-eval`, no remote scripts | Defense-in-depth against supply-chain and injection risk |

---

## 4. Six-Phase Workflow

Follow these phases in order. Skipping phases is the most common failure mode.

### Phase 1 — Reconnaissance (15% of effort)

Before writing a single line of HTML, you must gather **evidence-based** answers to:

```bash
# 1a. Enumerate the folder via Contents API
curl -sH "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={branch}"

# 1b. Inspect a sample file's raw headers (Content-Type, Accept-Ranges, Content-Disposition)
curl -sI "https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}/{file}.mp4" \
  | grep -iE 'content-type|content-disposition|accept-ranges|content-length'

# 1c. Detect codec (only if you need Safari-compatibility certainty)
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name \
  -of default=nw=1 "https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}/{file}.mp4"
```

**Record these observations in a table** — they drive every downstream decision:

| Observation | Why it matters |
|---|---|
| File count, names, sizes | Determines natural sort key, duplicates |
| Content-Type on raw host | `application/octet-stream` is fine for `<video>`, fatal for `<a>` top-level |
| `Accept-Ranges: bytes` | Proves seeking will work |
| `Content-Disposition: attachment` | Proves top-level clicks download — must use `<video>` |
| Codec (`avc1` vs `av01`) | Safari AV1 caveat applies to `av01` |
| Duplicate blob SHAs | Identical-content pairs — list both (user said "all files") or dedupe with note |

### Phase 2 — Constraint Analysis (10% of effort)

Map each observation to an actionable constraint. Use this decision matrix:

| Observation | Constraint | Mitigation |
|---|---|---|
| Raw `.mp4` served as `application/octet-stream` | Top-level `<a>` click triggers download | Intercept clicks and set `<video>.src` (§7.3) |
| `<video>` sniffs the container | Raw URLs stream inside `<video>` despite wrong MIME | Use `<video>` element, not top-level navigation |
| Chrome autoplay blocks sound without user activation | `play()` outside gesture fails silently | Call `play()` synchronously inside click handler |
| `Accept-Ranges: bytes` on raw host | Seeking works natively | Use native controls; no custom scrubber needed |
| GitHub Contents API: 60 req/hr unauthenticated | Aggressive syncing will throttle user | Bake list at build, sync on demand only |
| Safari decodes AV1 only on A17/M3+ hardware | AV1 files fail on older Apple devices | Emit MediaError-code-4 message explicitly |

### Phase 3 — Architecture Decisions (10% of effort)

Apply this priority hierarchy. Higher levels **trump** lower levels when they conflict.

```
1. Correctness of playback (autoplay + seek + sound)
2. Security (CSP, no injection sinks, name allow-list)
3. Browser compatibility (progressive degradation > hard failure)
4. Resilience (baked list + runtime refresh, explicit errors)
5. Performance (single shared <video>, preload=metadata)
6. Aesthetics (minimal, functional CSS)
```

**Required architectural choices** (do not skip):

| Decision | Required choice | Why |
|---|---|---|
| File list embedding | Baked into HTML, refreshed via sync button | API rate limits + deterministic first paint |
| Player layout | Single sticky `<video controls playsinline>` panel | One decode context; shared state; native controls = free a11y |
| Sort order | Natural: resolution group → series (`av`/`gv`) → numeric clip | Lexicographic scrambles `av2` before `av10` |
| Event model | Single delegated `click` on the list container | O(1) listeners regardless of file count |
| Rendering | DOM APIs only (`textContent`, `createElement`) | No HTML-injection surface for remote filenames |

### Phase 4 — Implementation (45% of effort)

Generate the output in this exact layer order. Each layer assumes the previous layers are in place.

#### 4a. Document skeleton
```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline';
               media-src https://raw.githubusercontent.com; connect-src https://api.github.com;
               img-src data:; base-uri 'none'; form-action 'none'">
<link rel="icon" href="data:,">
<title>{folder} · playlist</title>
<!-- inline <style> here -->
</head>
<body>
```

#### 4b. Inline CSS (minimal, theme-aware)
Use CSS custom properties with `prefers-color-scheme` for automatic dark/light theming. Required selectors: sticky `#panel`, `#player`, `#list` (reset), `.item[aria-current]`, focus-visible rings.

#### 4c. Markup (three regions)
1. **`<header>`** — title, folder link, count display, filter input, sync button, auto-next toggle
2. **`<section id="panel">`** — sticky; contains placeholder + `<video>` + now-bar (Prev/Next/name/Download/Blob links) + `role="status"` status line
3. **`<ol id="list">`** — one `<li class="item" data-name="..." data-size="...">` per file, each containing:
   - `<a class="play" href="{rawUrl}">{filename}</a>` (the click-to-play link)
   - Optional `<span class="badge">` (resolution)
   - `<span class="meta">` (size, later duration)
4. **`<noscript>`** notice explaining JS-off fallback

#### 4d. JavaScript (one IIFE, ~120 LOC, strict mode)

**Required handlers — all must be present:**

```
[delegated click on #list] → playItem(li)
  ├─ preventDefault only on plain left-click (skip Ctrl/Cmd/middle/shift)
  ├─ set <video>.src to <a>.href
  ├─ call video.play() and attach .catch()
  │    ├─ ignore AbortError (newer click superseded)
  │    └─ emit NotAllowedError as friendly status
  ├─ set aria-current on li, clear on previous
  └─ update nowName, download, blob links

[loadedmetadata] → record duration, update meta span
[playing]        → status "Playing: …"
[waiting]        → status "Buffering…"
[ended]          → step(1) if autonext.checked, else idle status
[error]          → switch on video.error.code:
                     1 → ignored (switched files)
                     2 → network error message
                     3 → decode/corrupt message
                     4 → unsupported codec message (Safari AV1)
                     default → generic code-N message

[syncBtn click]  → AbortController with 10s timeout, fetch API,
                    validate type==='file' AND SAFE_NAME.test(name) BEFORE
                    building any URL, re-render list, preserve playing item

[prevBtn/nextBtn click] → step(±1) using visibleItems()
[input on #filter] → toggle .hidden on each li by name substring match
```

**Critical invariants in the JS:**
- `play()` is called **synchronously** inside the delegated click handler — this is what makes the autoplay policy treat it as a user gesture
- No `innerHTML`, `outerHTML`, `insertAdjacentHTML`, or `document.write` anywhere (injection sinks)
- Remote filenames flow through `encodeURIComponent()` into URLs and `textContent` into DOM
- Every `<a target="_blank">` gets `rel="noopener noreferrer"`

### Phase 5 — Verification (15% of effort)

Run **both** static and runtime checks. Do not ship if any static check fails.

#### 5a. Static checklist (run in a script or carefully by eye)

| # | Check | Pass criterion |
|---|---|---|
| 1 | HTML tag balance | All non-void tags open/close symmetrically |
| 2 | Play link count = file count | Every API file has exactly one `a.play` |
| 3 | Play hrefs = API download_urls | Exact set match, no duplicates |
| 4 | Every `<li>` has `data-name` and `data-size` | Non-empty, numeric respectively |
| 5 | All `getElementById` targets exist | Set of used IDs ⊆ set of declared IDs |
| 6 | No HTML-injection sinks | grep for `(innerHTML|outerHTML)\s*=`, `insertAdjacentHTML`, `document\.write` returns nothing |
| 7 | CSP present | `<meta http-equiv="Content-Security-Policy"` exists |
| 8 | Only whitelisted hosts | Set of `https://…/` domains ⊆ `{raw.githubusercontent.com, api.github.com, github.com}` |
| 9 | `play()` rejection handled | `p.catch` present with `AbortError` and `NotAllowedError` branches |
| 10 | MediaError 2/3/4 handled | All three `case` blocks present |
| 11 | Sync validates before URL build | `SAFE_NAME.test` and `type === 'file'` checked before `RAW_BASE + encodeURI(name)` |
| 12 | Sync has timeout | `AbortController` + `setTimeout` wrapping `fetch` |
| 13 | `noopener noreferrer` on every `_blank` | 100% compliance |
| 14 | `preventDefault` in click path | Delegated handler calls it before `playItem` |

#### 5b. Runtime test matrix (in the user's browser)

| Test | Expected |
|---|---|
| Left-click any file | Plays immediately **with sound**, status "Playing: …" |
| Seek mid-file | Works, no console errors |
| Rapid click 3 files | Last click wins, no AbortError leaks |
| Safari on older Apple hardware + AV1 file | Explicit codec-4 message + Download link |
| DevTools Slow 3G | "Buffering…" state, recovers |
| JS disabled | List renders, links open as downloads, `<noscript>` notice visible |
| Keyboard Tab→Enter | Full operability without mouse |
| Filter + Prev/Next | Navigation respects only visible items |
| >60 API calls/hour, then Sync | Friendly rate-limit message, baked list intact |
| Console across all flows | Zero errors/warnings |

### Phase 6 — Delivery (5% of effort)

- **Handoff file**: the single `.html` file. No dependencies, no build instructions.
- **Run instruction**: "save, double-click, click a file."
- **Optional hosting**: commit as `index.html` in the folder; enable GitHub Pages if desired.
- **Maintenance**: press "Sync from GitHub" for folder drift; rebuild only if the repo itself moves.
- **Honest caveats in the handoff message**:
  - Playback depends on file codec (cite §5a pre-flight output if available)
  - Duplicates listed if blobs share SHAs (call out explicitly)
  - Safari AV1 requires recent hardware

---

## 5. Technical Reference

### 5a. GitHub endpoints (all public, CORS-enabled, rate-limited)

| Purpose | URL template | Rate limit |
|---|---|---|
| List folder contents | `https://api.github.com/repos/{o}/{r}/contents/{p}?ref={b}` | 60/hour per IP (unauth), 5,000/hour (token) |
| Single file metadata | `https://api.github.com/repos/{o}/{r}/contents/{p}/{f}?ref={b}` | same |
| Download stream | `https://raw.githubusercontent.com/{o}/{r}/{b}/{p}/{f}` | no rate limit on reads, but serves with `Content-Disposition: attachment` |
| Blob page (web UI) | `https://github.com/{o}/{r}/blob/{b}/{p}/{f}` | — |

### 5b. Headers raw host returns for `.mp4`

```
content-type: application/octet-stream          ← WRONG for <a> top-level
content-disposition: attachment; filename="..." ← ignored by <video>
accept-ranges: bytes                            ← enables seeking
```

**This combination is what makes the skill work**: top-level clicks download (bad), but `<video>` sniffs the container and streams correctly (good).

### 5c. Browser codec support matrix

| Codec | Chrome | Edge | Firefox | Safari | Notes |
|---|---|---|---|---|---|
| `avc1` (H.264) | ✅ | ✅ | ✅ | ✅ | Universal; use when possible |
| `av01` (AV1) | ✅ 70+ | ✅ 121+ | ✅ 67+ | ⚠ A17/M3+ only | Safari fallback to code-4 message |
| `vp09` (VP9) | ✅ | ✅ | ✅ | ❌ | Never use if Safari matters |
| `hev1` (HEVC) | ❌ | ⚠ Edge only | ❌ | ✅ | Chrome has no license; avoid |

### 5d. MediaError codes (spec reference)

| Code | Name | User-facing message |
|---|---|---|
| 1 | `MEDIA_ERR_ABORTED` | *Ignore* — user switched files |
| 2 | `MEDIA_ERR_NETWORK` | "Network error — check connection and click the file again" |
| 3 | `MEDIA_ERR_DECODE` | "Decode error — file may be corrupt or use unsupported codec" |
| 4 | `MEDIA_ERR_SRC_NOT_SUPPORTED` | "This browser cannot play the file — try Chrome/Edge/Firefox, or use Download" |

### 5e. Chrome autoplay policy (current, verified 2026-12)

Autoplay **with sound** is allowed when:
- The user has interacted with the domain (click/tap/keyboard) ← **this is the key**
- Or the media engagement score is high (for returning sites)
- Or on mobile, "low power mode" is off

Muted autoplay is always allowed.

**Operational consequence**: calling `play()` **synchronously** inside a delegated `click` handler satisfies the user-activation requirement. Never wrap it in `setTimeout`, `await fetch()`, or a promise chain — those break the gesture link.

---

## 6. Decision Trees

### 6a. "Can I make this file play in-page?"

```
Is the file on raw.githubusercontent.com?
├─ No  → different skill (CORS / proxy hosting required)
└─ Yes → is extension .mp4/.webm/.ogg/.m4a/.mp3/.wav/.flac?
          ├─ No  → link-only; don't try <video>
          └─ Yes → codec supported by target browser (§5c)?
                    ├─ Unknown → implement code-4 fallback anyway (§4d)
                    └─ Known   → implement; note Safari AV1 caveat in handoff
```

### 6b. "User clicked a link — what happens?"

```
Left-click, no modifier keys?
├─ Yes → preventDefault; set <video>.src; play(); return
└─ No  → let browser handle normally (open in new tab, copy link, etc.)
```

### 6c. "play() returned a promise that rejected — why?"

```
err.name === "AbortError"       → ignore (newer click superseded)
err.name === "NotAllowedError"  → autoplay blocked → status hint
err.name === "NotSupportedError"→ codec unsupported → code-4 message
otherwise                       → log, surface friendly message
```

---

## 7. Common Pitfalls & Fixes

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | Click downloads the file | User clicked the `<a>` normally, no JS intercept | Delegated click handler with `preventDefault` before setting `<video>.src` |
| 2 | Video loads but no sound | Autoplay blocked by policy | Ensure `play()` is called **synchronously** inside the click handler, not after an `await` |
| 3 | Video loads but won't play at all | Codec unsupported on this browser | Emit code-4 message with explicit browser alternatives |
| 4 | Seeking fails / jumps | File has no `moov` atom at start AND server doesn't support Range | Pre-flight checks `Accept-Ranges: bytes`; if missing, repo owner must `ffmpeg -movflags +faststart` |
| 5 | Sync button fails after 60 uses | Unauthenticated API rate limit | Bake list at build; only refresh on demand; surface friendly "rate limit" message |
| 6 | Folder drift after a rename | Baked names don't match new repo | "Sync from GitHub" button re-reads the API; validate names before URL build |
| 7 | `innerHTML` with API filenames | Injection vulnerability | Always use `textContent` + `encodeURIComponent` |
| 8 | Files play in Chrome but silent-fail in Safari | AV1 codec + older Apple hardware | Explicit code-4 message; never hide the Download link |
| 9 | "Sync from GitHub" hangs | No timeout on `fetch` | `AbortController` + `setTimeout(ctl.abort, 10000)` |
| 10 | Sort shows `av10` before `av2` | Lexicographic instead of natural sort | Custom `sortKey()` that extracts resolution + series + numeric clip |

---

## 8. Anti-Patterns (explicitly forbidden)

Do **not**:

- ❌ Use `innerHTML` to render the file list (injection sink for remote filenames)
- ❌ Wrap `play()` in `setTimeout` or after an `await` (breaks user-activation link)
- ❌ Use a third-party streaming proxy ("fix MIME types for me") — adds latency, tracking, and single-point failure
- ❌ Rely on `Content-Disposition` header manipulation — `<video>` ignores it; top-level `<a>` is doomed
- ❌ Make every file a separate `<video>` element (decodes them all at once; catastrophic memory usage)
- ❌ Use `<iframe src="rawUrl">` for video (will download)
- ❌ Build a custom scrubber/controls UI (accessibility regression for no gain; native controls are free and correct)
- ❌ Skip the `<noscript>` path (violates P2)
- ❌ Dedupe duplicates silently when the user asked for "all files" (violates trust)
- ❌ Skip CSP — GitHub Pages and `file://` don't block it, and it's one line of defense

---

## 9. Worked Example: `my-repo-name/media-player/folder1`

The canonical test case that shaped this skill. Folder inventory as of 2026-12-04:

- 24 files, all `.mp4`, ~185 MB total
- Two duplicate blob pairs: `1080.av3 ≡ 1080.av12` and `720.av1 ≡ 720.av21`
- Numbering gaps: `av8, av9, av15, av17, av19, av21` exist only in 720p
- Codec unverified (sandbox has no network egress)

**Applied phases**:
- **Phase 1**: API gave exact filenames + sizes + blob SHAs; raw HEAD confirmed `Accept-Ranges: bytes` and `Content-Disposition: attachment`
- **Phase 2**: Mapped attachment-header + octet-stream to "must use `<video>`" constraint
- **Phase 3**: Baked 24-file list with natural sort; single sticky player; sync button optional
- **Phase 4**: ~20 KB self-contained HTML, strict CSP, delegated click handler, 13 static checks
- **Phase 5**: 13/13 static checks pass; runtime matrix deferred to user's browser
- **Phase 6**: Handoff with explicit Safari-AV1 caveat and duplicate-pair note

---

## 10. Output Template

Every output of this skill must contain these sections, in this order:

1. **Analysis summary** — what the reconnaissance found (file count, totals, duplicates, codec)
2. **Constraint table** — mapped observations → mitigations
3. **Decision rationale** — the priority hierarchy and why each architectural choice was made
4. **The complete HTML file** — single code block, ready to save
5. **Verification evidence** — which static checks passed, which runtime tests the user must run
6. **Honest caveats** — unknowns (codec, Safari behavior) called out explicitly
7. **Pre-flight commands** — the exact `curl`/`ffprobe` commands to resolve unknowns on the user's machine

Skipping the caveats or pre-flight sections is a quality regression.

---

## 11. Maintenance & Evolution

This skill was last verified against:
- GitHub Contents API v3 (public, unauthenticated)
- `raw.githubusercontent.com` headers (2026-12)
- Chrome/Edge/Firefox/Safari autoplay policies as of late 2026

**Trigger a skill review when**:
- GitHub changes raw-host MIME handling
- Browsers tighten autoplay policy further
- New codecs gain hardware-decode support in Safari
- The Contents API schema changes (rename `download_url`, `type`, etc.)

**Version bump rules**:
- Patch (1.2.x): wording, example updates
- Minor (1.x.0): new decision-tree branch, new pitfall
- Major (2.0.0): architectural change (e.g., private repo support added)

---

## 12. Self-Assessment Checklist

Before declaring the task complete, confirm you can answer **yes** to every question:

- [ ] Did I verify the folder actually exists and enumerate it via the API?
- [ ] Did I inspect raw-host headers to confirm `Accept-Ranges` and `Content-Disposition`?
- [ ] Is every file represented by a real `<a href>` (progressive enhancement)?
- [ ] Is `play()` called synchronously inside the click handler (autoplay compliance)?
- [ ] Is every MediaError code (1-4) handled with a distinct user-facing message?
- [ ] Does the sync button validate filenames before building URLs?
- [ ] Does the sync button have a timeout?
- [ ] Are all `<a target="_blank">` links tagged `rel="noopener noreferrer"`?
- [ ] Is CSP pinned to only the three GitHub hosts?
- [ ] Is there a `<noscript>` fallback?
- [ ] Have I run the 14 static checks?
- [ ] Have I called out codec/Safari unknowns honestly?
- [ ] Have I called out duplicate blobs if any exist?
- [ ] Did I provide the pre-flight commands the user can run to verify codec?

If any box is unchecked, do not ship — return to the relevant phase.

---

## 13. Related Skills (do not conflate)

| Skill | How it differs |
|---|---|
| **GitHub Markdown video embed** | Different constraint: Markdown renderer blocks raw URLs and custom `<video>`; requires uploading as attachments to get `github.com/user-attachments/assets/…` URLs |
| **HLS/DASH streaming** | Requires segmented manifests + a server that respects `.m3u8`/`.mpd`; not a single-folder enumeration problem |
| **GitHub Raw Previewer** (Hilalum extension, MV3) | Solves the same MIME issue by rewriting HTTP headers; this skill avoids headers entirely by using `<video>` |
| **Embedding media in README.md** | GitHub's Markdown renderer supports drag-drop attachments but **not** raw URLs; requires the upload flow, not folder enumeration |
