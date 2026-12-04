# Audit — `github-folder-playlist` v2.0.0, post-production review

**Verdict:** the skill’s core discipline held up in a real build (relax4: 38 files, 413.1 MB, 25/25 verify, deterministic rebuilds). But the run exposed **3 correctness gaps in supported scenarios**, **4 harness/robustness weaknesses**, and a set of drift/ergonomics issues. Findings below are tagged **EXECUTED** (probe run just now or during the build) vs **STATIC** (reasoned from the shipped code, not reproduced end-to-end).

---

## What held in production (keep these)

- Encoding parity `safe="!*'()"` ↔ `encodeURIComponent` — asserted for all 38 names, zero drift.
- CSP-hash rebuild discipline — two independent builds produced byte-identical output and hash `1dQXyCde…`; the “edit template, never the script” rule is exactly right.
- Honest-inventory P7 — 4 duplicate-SHA pairs reported and kept; 0 skipped names.
- The executed/deferred verification split — the split-egress sandbox (API reachable, raw host reset) forced honest deferral of HEAD/`ffprobe`/browser rows; the skill’s ledger culture made that natural.
- Mutation sensitivity — 3/3 mutations caught (but see F4 for *which* check caught it).

---

## P0 — correctness gaps in scenarios the skill claims to support

**F1 · LFS builds cannot pass verification as shipped — and a broken LFS build can false-green.** STATIC, high confidence.
`build_player.py` sets `e["lfs"]` **in memory only**; the report prints an LFS *count*, and nothing writes an annotated inventory. `verify.py` then does `base = cfg["media"] if f.get("lfs") else cfg["raw"]` against the **raw API inventory**, which never has an `lfs` key. Consequences:
- A correct LFS build emits `media.githubusercontent.com` hrefs, verify expects `raw…` → **#03/#25 fail (false red)**. Definition-of-done (“verify exits 0”) is unreachable for the skill’s own `lfs-folder` eval case without undocumented hand-annotation.
- Worse: `is_lfs()` **fails open** on network error (warning to stderr, returns `False`). With blocked egress, a true LFS folder gets raw hrefs (broken playback) and verify *expects raw* → **ALL PASS on a broken player**. That violates P3 at the pipeline level. My relax4 run had zero <1 KB suspects, so this never fired — pure luck of the folder.

**Fix:** builder writes a resolved sidecar (`{out}.inventory.json` with per-file `lfs` + final URL); workflow verifies against the sidecar; probe failures are recorded in the report (`lfs_probe_failed: [names]`) and exit non-zero unless `--allow-unknown-lfs`.

**F2 · API error JSON → silent empty player that passes verification.** EXECUTED (probe).
`normalise({"message":"API rate limit exceeded"})` → `[]` (iterating a dict yields string keys, all skipped). Builder exits 0 with 0 rows; verify’s checks are vacuously true on an empty inventory (`0==0` for #02/#03/#05) → **ALL PASS on an empty page**. A rate-limited recon (60 req/h/IP is a documented constraint!) saved via the skill’s own `curl` one-liner is a realistic trigger. **Fix:** `normalise` raises on a dict without `"tree"`; builder refuses 0 files without `--allow-empty`; ship a `fetch_inventory.py` that validates response shape before saving (also fixes F11).

**F3 · Sync destroys natural order.** EXECUTED (probe + live API order).
The builder sorts with `natkey`; the template’s sync handler appends rows in **API response order** — which my live relax4 capture confirms is lexicographic (`av1, av10, av11, … av2`). Probe output: sync renders `av1, av10, av11, av2`; baked order is `av1, av2, av10, av11`. **D4 holds only until the first Sync click.** No static check covers this. **Fix:** mirror the natural comparator in JS and `ok.sort(...)` before rendering; add check #26 “sync path sorts” (presence of a sort call in the sync slice).

---

## P1 — harness & robustness

**F4 · Check #08 misses compound assignment.** EXECUTED (probe + build-time mutation).
`[.](innerHTML|outerHTML)\s*=` does not match `innerHTML +=` / `||=`. In my mutation run, `innerHTML+=` was caught by **#11 (CSP hash), not #08** — fine when the script is hand-edited, but the real attack path is *edit template with a `+=` sink → rebuild → hash matches → #08 silent → sink ships*. The skill’s ledger claim “injected innerHTML → #08” is true only for direct assignment. Verified fix:

```python
r"[.](innerHTML|outerHTML)\s*(?:[+\-*/&|^]|\|\||&&|\?\?)?=|insertAdjacentHTML|document[.]write|\beval\(|\bFunction\("
```

(probe: catches `=`, `+=`, `||=`). Codify all mutations as regression evals (see F12).

**F5 · Name-validation divergence: builder vs verify.** STATIC.
`safe_name()` rejects control chars; verify’s `usable` filter doesn’t. A filename with a control char is *skipped and reported* by the builder but *expected* by verify → false #02/#03/#05 failures. Also #02 counts **all** `<li>`, not `li.item` — any future non-item list element breaks it. Unify the predicate; scope the count.

**F6 · `head()` trusts Range semantics.** STATIC.
The probe sends `Range: bytes=0-1023` but calls `r.arrayBuffer()` without checking `status === 206`. A host/proxy that ignores Range returns 200 + full body → “Test playback” silently downloads up to **87.9 MB** (`gv30`). Check for 206, or read one chunk via `r.body.getReader()` then `cancel()`.

**F7 · Probe samples only the first row.** STATIC + build experience.
relax4 has two filename families (`av`, `gv`) with plausibly different codecs; probing `1080.av1.mp4` says nothing about `gv30`. Probe the **currently selected row** (fallback: first), or one sample per distinct prefix. Cheap change, materially better P3 coverage for heterogeneous folders.

---

## P2 — drift, ergonomics, documentation

**F8 · Template ↔ sample drift forces per-build edits.** The showcase `sample.html` has resolution badges, glyphs, and a source footer; the “tested reference implementation” has none — so matching the exemplar required **11 template edits + 1 builder edit** in my run. Either ship badges as a default (mirrored regex in builder + `row()`, as I did) or drop them from the sample. Add `--title`, `{{FOOTER}}`, and **`{{DATE}}`** placeholders: following the skill’s own edit-the-template guidance, I baked “2026-12-04” into the footer *as static text* — it will silently go stale on every rebuild. Build date must be builder-injected.

**F9 · Row-rendering parity is an undocumented invariant.** Baked rows (Python) and synced rows (`row()`) must render identically; I had to *invent* the mirrored B1 edit. Add invariant **P8** and a warning in Phase 4; ideally a structural check comparing tag sequences.

**F10 · Split egress is unnamed.** The skill says “if you have no network, defer” — my run had **API reachable, raw/media reset**. Reword: “if *any required host* is unreachable, name which, and defer only the affected checks.” Also document `--lfs-check`’s <1 KB gate explicitly.

**F11 · Recon tooling for >1,000 entries.** The Trees path is a manual JSON-surgery instruction; the `large-folder` eval has no tooling behind it. A `fetch_inventory.py` (Contents → Trees fallback, `truncated` subtree walk, rate-limit messaging, shape validation) closes this and F2 together.

**F12 · Evals & packaging.**
- Add harness **mutation cases** (the ledger’s 4, plus `+=`), an **LFS-verify regression** (currently fails — F1), an **error-inventory case** (currently false-greens — F2), and a relax4-style duplicate-SHA/split-egress output case.
- The shared artifact is a *plan document*, not an installable tree; “run, do not read” assumes installed files. My fenced-block extraction initially swallowed trailing `##` headings. Ship the directory or an extractor script.
- Semver scheme has no bug-fix category (F3 is template logic, not wording/check/architecture). Suggest: patch = wording + bug fixes, minor = new check/feature.
- Minor: #14’s `"2:" in js` substring heuristic and #18’s `js.find("L.addEventListener")…` slice are brittle to refactors — document template↔verify lockstep; report should name LFS files, not just count them.

---

## Suggested release: **2.1.0**

| Change | Type |
|---|---|
| Resolved-inventory sidecar + verify against it; fail-loud LFS probe | fix (F1) |
| Shape validation + non-empty guard + `fetch_inventory.py` | fix (F2, F11) |
| JS natural sort in sync + check #26 | fix (F3) |
| #08 compound-assignment regex + `Function(`; unified `safe_name`; `li.item` scoping | check hardening (F4, F5) |
| 206-check in `head()`; probe current row | robustness (F6, F7) |
| `--title`/`{{DATE}}`/`{{FOOTER}}`; badges default; P8 parity invariant | feature (F8, F9) |
| Mutation + LFS + empty-inventory evals; split-egress wording; semver amendment | docs/evals (F10, F12) |

Highest-leverage three: **F1, F2, F3** — each breaks a promise the skill explicitly makes (LFS support, honest inventory, natural sort), and none is caught by the current 25 checks. Happy to draft the patched builder/verify/template and the new eval entries as a follow-up.
