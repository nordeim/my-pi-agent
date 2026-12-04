# Troubleshooting and Routing

## Contents
- Pitfalls and fixes
- Decision trees
- Hosting alternatives
- Related skills

## Pitfalls and fixes

| Symptom | Root cause | Fix |
|---|---|---|
| Click downloads the file | No JS interception, or JS disabled | Delegated handler with `preventDefault`; keep the `<noscript>` notice |
| Loads but silent | `play()` called after an `await` | Call it synchronously in the handler |
| Black player, code 4 | Unsupported codec on this device | Named message + Download; run the probe to confirm the container |
| "Video" is ~130 bytes of text | Git LFS pointer | Rebuild with `--lfs-check`; media host URL |
| Files missing from the list | >1,000 entries, or UI truncation | Git Trees API; check `truncated` |
| Legitimate files missing after Sync | Over-strict filename allow-list | Minimal validation only; report skipped names |
| Baked list works, Sync breaks | Path segments unencoded, or `encodeURI` used | Encode every segment; `encodeURIComponent` for names |
| Baked and synced URLs differ | Python `quote` vs JS `encodeURIComponent` | `safe="!*'()"` in the builder |
| Page loads but no JS runs | Inline script edited after build | Rebuild so the CSP hash matches |
| Seeking fails | No Range support or `moov` at end | Confirm `Accept-Ranges`; owner remuxes with `+faststart` |
| Sync HTTP 403/429 | 60 req/hour unauthenticated | Baked list remains; retry later |
| Sync hangs | No timeout | `AbortController` + 10 s abort |
| `av10` sorts before `av2` | Lexicographic sort | Natural key with digit-run splitting |
| Probe reports `html` | Wrong ref/path, or file deleted | Re-enumerate; check the branch |

## Decision trees

**Can this file play in-page?**
```
On a GitHub raw/media host?
├─ No  → different problem (CORS / hosting); out of scope
└─ Yes → media extension?
          ├─ No  → plain new-tab link (still listed)
          └─ Yes → LFS pointer?
                    ├─ Yes → media host URL
                    └─ No  → raw URL; ship the code-4 fallback regardless
```

**What happens on click?**
```
Plain left-click, no modifiers, row has a.play?
├─ Yes → preventDefault; set video.src; play() synchronously
└─ No  → let the browser handle it (new tab, copy link, download)
```

**`play()` rejected — why?**
```
AbortError        → ignore (superseded)
NotAllowedError   → "press play" hint
NotSupportedError → codec guidance + Download
other             → named status, never silent
```

## Hosting alternatives

Default is the raw host — no third party. If a folder must be served with correct MIME types,
the **owner** can commit the player as `index.html` and enable GitHub Pages (same-origin), or
publish the media to a CDN they control. Public mirrors such as jsDelivr exist but route
media through a third party; they are out of scope by default and must be an explicit,
disclosed user choice.

## Related skills — do not conflate

| Task | Why it differs |
|---|---|
| Embed video in a GitHub README | Markdown renderer blocks raw URLs; requires attachment upload URLs |
| HLS/DASH streaming | Segmented manifests and a manifest-aware server; not folder enumeration |
| Raw-preview browser extension | Rewrites response headers via `declarativeNetRequest`; this skill needs no extension |
| Single-file embed | One `<video src>`; no inventory, no sync, no player page |
