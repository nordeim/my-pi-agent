# Troubleshooting and Routing

## Contents
- Pitfalls and fixes
- Decision trees
- Ephemeral sandboxes and short-budget runners
- Hosting alternatives
- Related skills

## Pitfalls and fixes

| Symptom | Root cause | Fix |
|---|---|---|
| Click downloads the file | No JS interception, or JS disabled | Delegated handler with `preventDefault`; keep the `<noscript>` notice |
| Loads but silent | `play()` called after an `await` | Call it synchronously in the handler |
| Black player, code 4 | Unsupported codec on this device | Named message + Download; run the probe to confirm the container |
| "Video" is ~130 bytes of text | Git LFS pointer | Rebuild with `--lfs-check`; media host URL |
| **Builder exits 3, `lfs_probe_failed` non-empty** | Raw host unreachable (probe failed), or LFS suspects left unprobed because `--lfs-check` was omitted — both are an unknown LFS state, and `false` is reserved for probed real bytes | Rebuild with `--lfs-check` and working egress, or disclose and pass `--allow-unknown-lfs`; never ship a silent guess |
| **LFS build fails verify #03/#25** | Verified against the **raw** inventory, which has no `lfs` key | Verify against `player.html.inventory.json` (resolved sidecar) |
| **`ALL PASS` on an empty page** | API error object saved as inventory; set checks were vacuous | `fetch_inventory.py` validates shape; builder refuses 0 files; verify #30 |
| **Row count wrong with a Trees inventory** | Verifier counted every blob in the repo | Pass `--path`; 2.1.0 filters prefix + direct children in both scripts |
| **List reorders after Sync** | API returns lexicographic order; only the builder sorted | JS `nk()`/`cmp()` + `res.ok.sort(...)`; verify #26 |
| **Probe downloads the whole file** | Host ignored `Range`, `arrayBuffer()` buffered everything | Require `206`, else one chunk + `cancel()`; verify #29 |
| **`innerHTML +=` shipped despite #08** | Old regex matched only direct assignment | Compound-assignment regex; run the mutation evals after any harness edit |
| **Verify says `OVERRIDDEN: 08 …`** | `--allow-sinks` was used — the only disclosed override for the sink check | The exit code is 0 but 08 failed; manually audit the inline script before shipping, or fix the sink and re-verify |
| **Sync fails “no usable files” on a hand-built page** | The template's `safe()` was hand-copied and lost the backslash guard (`indexOf('')` instead of `indexOf('\\')`), so `safe()` returns false for EVERY name | Never hand-copy the template script — rebuild from `assets/player-template.html`; verify #15 now asserts both `safe()` guards, so a transcription defect cannot pass |
| **`python script.py` dies with `SyntaxError: Non-ASCII character`** | `python` is Python 2 on that machine (2.7 cannot parse the scripts’ non-ASCII docstrings) | Use `python3` (every documented command does); `bootstrap.py` also self-guards and exits legibly under any Python < 3.8 |
| **Verify results look absurd — a regex "matches everything", checks fail en masse, or a mutation "passed" without changing anything** | `verify.py` or the skill files themselves were hand-copied or re-implemented through a lossy channel instead of fetched as bytes — backslashes and regexes got mangled (the v2.2 audit's meta-failure) | Never re-implement or hand-copy the toolchain: fetch byte-exact, verify `checksums.sha256` (see SKILL.md §8), and run `scripts/run_pipeline.py` so no gate can be skipped |
| Files missing from the list | >1,000 entries, or UI truncation | `fetch_inventory.py` Trees walk; check `truncated` |
| Legitimate files missing after Sync | Over-strict filename allow-list | Minimal validation only; report skipped names |
| Baked list works, Sync breaks | Path segments unencoded, or `encodeURI` used | Encode every segment; `encodeURIComponent` for names |
| Baked and synced URLs differ | Python `quote` vs JS `encodeURIComponent` | `safe="!*'()"` in the builder — gated from both sides since v2.6.0: verify #23 (template bytes) + #33 (sidecar recompute), mutation 10, fixture L13/L14 |
| Baked and synced rows look different | Only one side was edited (P8) | Mirror builder row emission and `row()`, then rebuild |
| Page loads but no JS runs | Inline script edited after build | Rebuild so the CSP hash matches |
| Footer date is stale | Date hand-written into the template | Use `{{FOOTER}}`/`{{DATE}}`; `--date` for reproducible rebuilds |
| Seeking fails | No Range support or `moov` at end | Confirm `Accept-Ranges`; owner remuxes with `+faststart` |
| Sync HTTP 403/429 | 60 req/hour unauthenticated | Baked list remains; retry later |
| Sync hangs | No timeout | `AbortController` + 10 s abort |
| `av10` sorts before `av2` | Lexicographic sort | Natural key with digit-run splitting |
| Probe reports `html` | Wrong ref/path, or file deleted | Re-enumerate; check the branch |
| Sync refuses: "listing hit the Contents API 1,000-entry cap" | The folder grew past the 1,000-entry Contents cap between build and Sync — the guard refuses instead of silently truncating (verify #31) | Rebuild with `fetch_inventory.py` (its Trees walk has no cap) and re-deliver; the page disables its own Sync button when the cap fires (v2.6.0) — rebuilding is the only remedy, the Trees walk is build-time only |
| Status shows "Script failed integrity …" at load | The saved copy's inline script was corrupted in transit (CSP hash no longer matches, JS died silently) | Re-save the file and check its SHA-256 against the published digest, or rebuild — the sentinel names the defect the baked rows cannot |
| A filename containing a backslash is skipped and reported | `safe()`/`safe_name()` reject `\\` deliberately (GitHub permits it, but it is the Windows path separator and a cross-platform hazard) | Deliberate skip-and-report (P7-honest); percent-encoding backslashes instead is a possible future change, not today's behavior |

## Decision trees

**Can this file play in-page?**
```
On a GitHub raw/media host?
├─ No  → different problem (CORS / hosting); out of scope
└─ Yes → media extension?
          ├─ No  → plain new-tab link (still listed)
          └─ Yes → 0 < size < 1024?
                    ├─ No  → raw URL; ship the code-4 fallback regardless
                    └─ Yes → probe first 128 bytes
                              ├─ pointer  → media host URL (lfs: true)
                              ├─ media    → raw URL (lfs: false)
                              └─ failed   → lfs: null → builder exit 3, row tagged LFS?
```

**Which inventory do I verify against?**
```
Did the builder resolve LFS (or could it have)?
├─ Yes → {out}.inventory.json  (resolved-v1: per-file url + lfs)
└─ No  → raw Contents array, or Trees object WITH --path
          └─ media suspects <1 KB present? → #27 fails: resolve first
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

## Ephemeral sandboxes and short-budget runners

Sandboxes that wipe the workspace between calls, recycle workers mid-run, or cap each
execution at ~20 s are normal operating conditions for this skill (both v2.4.0 runs ran in
one). The recipe:

- **Build and emit in one call.** Run the stages back-to-back — or `run_pipeline.py` when
  it fits the cap — and emit the artifact, or at least its SHA-256 and byte count, to the
  durable transcript immediately after the build. Bytes that only ever existed inside the
  sandbox die with the worker.
- **The deterministic rebuild is the recovery primitive.** After a wipe, re-run the same
  commands with the same `--date` and assert the rebuilt page's SHA-256 is byte-identical to
  the published one before re-delivering. Recovery is a hash comparison, not a hope.
- **A wiped tree costs quota.** Re-bootstrapping the skill spends ~14 API requests on the
  Contents route (0 via raw when raw is healthy — prefer it); cache the verified tree or the
  inventory outside ephemeral storage where possible (`--inventory` reuses a listing, and
  `bootstrap.py` is resumable — files whose sha256 already matches are never re-fetched).
  With neither git nor a local script available (API-only cold start), the two-file base64
  recipe is in SKILL.md §8 — no improvisation needed.
- **Per-call caps: run the stages individually.** `fetch_inventory.py`, `build_player.py`,
  `verify.py`, `mutate.py --all` and `fixtures/run_lfs_regression.py` are separate commands
  whose outputs land in files — a killed call loses nothing but the call itself. This is a
  sanctioned route, not gate-skipping: every stage still runs and still gates.
- **Name the constraints in the handoff.** Worker recycles and split egress are disclosed
  facts, not surprises — report which checks ran where, as the v2.4.0 runs did.

## Hosting alternatives

Default is the raw host — no third party. If a folder must be served with correct MIME types,
the **owner** can commit the player as `index.html` and enable GitHub Pages (same-origin), or
publish the media to a CDN they control. Public mirrors such as jsDelivr exist but route
media through a third party; they are out of scope by default and must be an explicit,
disclosed user choice. To keep the page rebuilt and verified automatically — or to build
without a local Python environment — adapt `assets/build-playlist.yml`: commit `inventory.json`
to the media repo and the Action builds, verifies (34 checks) and commits the page.

## Related skills — do not conflate

| Task | Why it differs |
|---|---|
| Embed video in a GitHub README | Markdown renderer blocks raw URLs; requires attachment upload URLs |
| HLS/DASH streaming | Segmented manifests and a manifest-aware server; not folder enumeration |
| Raw-preview browser extension | Rewrites response headers via `declarativeNetRequest`; this skill needs no extension |
| Single-file embed | One `<video src>`; no inventory, no sync, no player page |
