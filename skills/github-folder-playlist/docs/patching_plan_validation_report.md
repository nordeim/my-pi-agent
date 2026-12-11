# Validation Report — `findings_and_suggestions_for_improvement.md` + `improvement_patching_plan.md`

**Scope.** Independent execution-based validation of (a) all 14 audit findings
(F1–F14) against the shipped v2.0.0 components, and (b) the proposed v2.1.0
components embedded in the patching plan (§4), via the plan's own runbook (§5).

**Environment.** Python 3.12.16, Node available; `api.github.com` and
`raw.githubusercontent.com` both reachable during the run (raw host honors
`Range`: probe returned `206` with exactly 128 bytes).

**Bottom line.**
- All 14 findings **CONFIRMED** (11 by executed probe, 3 by static code
  inspection where a browser would be required).
- The proposed v2.1.0 code **passes the full runbook**: happy path 30/30
  checks on the live relax4 folder, byte-identical deterministic rebuilds,
  error/empty guards, LFS tri-state, all 6 mutations, and JS↔Python sort
  parity on 57 names. Two *eval-expectation* inconsistencies inside the plan
  document itself were found (below); the v2.1.0 code is unaffected by both.
- v2.1.0 was **applied** to the shipped components on 2026-12-04 together with
  the four Part-3 corrective deltas — see Part 4 for the application record
  and re-verification evidence.

---

## Part 1 — Findings vs. shipped v2.0.0 (all confirmed)

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| F1a | Correct LFS build false-reds verification | **CONFIRMED (executed)** | Build with `--lfs-check` + monkeypatched pointer=True emits `media.githubusercontent.com` hrefs; `verify.py` vs. the raw inventory fails `#03 href set == expected URL set` |
| F1b | Failed LFS probe fails open → false green | **CONFIRMED (executed)** | `is_lfs()` network failure → raw hrefs; verify vs. raw inventory prints `ALL PASS` on the broken player |
| F2 | API error object → empty player that passes | **CONFIRMED (executed)** | `normalise({"message": …})` → `[]`; builder exit 0, page written, verify prints `ALL PASS` |
| F3 | Sync destroys natural order | **CONFIRMED (executed)** | Live Contents API returns `1080.av1, av10, av11, av12…` (lexicographic); shipped sync handler contains no `.sort(` |
| F4 | `#08` misses compound assignment | **CONFIRMED (executed)** | Old regex misses `innerHTML+=`, `innerHTML\|\|=`, `Function(`; proposed regex catches all 6 probe samples |
| F5 | Name-validation divergence | **CONFIRMED (executed)** | Control-char filename skipped by builder but expected by verify → `FAILED: 02, 03, 05`; `#02` counts all `<li>`, not `li.item` |
| F6 | `head()` trusts Range semantics | **CONFIRMED (static)** | Shipped `head()` calls `arrayBuffer()` with no status check, no `getReader`/`cancel` path |
| F7 | Probe samples only first row | **CONFIRMED (static)** | Probe uses `L.querySelector('a.play')` + message "Probing first media file..." |
| F8 | Template↔sample drift | **CONFIRMED (static)** | `docs/sample_playlist.html` rows carry `<span class="badge">1080p</span>`; shipped template/rows emit none; footer text is static |
| F9 | Row-render parity undocumented | **CONFIRMED (static)** | SKILL.md invariants table stops at P7 |
| F10 | Split egress unnamed | **CONFIRMED (static)** | Phase 1 wording is "if you have no network" |
| F11 | No >1,000-entry tooling | **CONFIRMED (static)** | `scripts/` contains only `build_player.py`, `verify.py` |
| F12 | Evals/packaging gaps | **CONFIRMED (static)** | `evals/evals.json` has no mutation, regression, error-inventory or split-egress cases |
| F13 | Verify counts every Trees blob | **CONFIRMED (executed)** | 3-blob Trees fixture (1 direct child): builder emits 1 row, verify fails `02/03/05` against the same file |
| F14 | `{{SCRIPT_SRC}}` filename rewritten | **CONFIRMED (executed)** | Row `data-name` becomes `'sha256-<digest>.mp4'`; check `#25` fails |

## Part 2 — Proposed v2.1.0 (plan §4 components), runbook §5 executed

| Runbook | Result |
|---|---|
| A. Happy path (live API, `mygithubaccount/misc` `media-repo/folder4`) | fetch: 38 files, 4 duplicate-SHA pairs, 0 LFS suspects · build exit 0 (sidecar + report) · verify **30/30 ALL PASS** |
| B. Determinism | two builds → identical SHA-256 (`eaecf2f0…`) |
| C. Error + empty guards | `{"message": …}` → exit 2, no page written; `[]` → exit 2 |
| D. LFS tri-state | probe unknown → build exit 3, `lfs_probe_failed` listed, verify fails `#27`; probe pointer → exit 0, sidecar, ALL PASS; vs. raw inventory → fails `#03`+`#27` (sidecar requirement proven) |
| E. Mutations (6/6) | rename→25, sink-direct→08, sink-compound→08, script-edit→11, drop-playsinline→19, drop-sync-sort→26 — each fails its named check |
| Regression fixtures | trees-prefix (sidecar ALL PASS; raw+`--path` fixed; no `--path` → 02 fails) · empty+`--allow-empty` (#30 guards) · control-char (skipped by builder, verify ALL PASS vs sidecar — unified `safe_name`) · placeholder-filename row intact (F14 fixed) |
| P8 parity (plan §3 listed "no node confirmed") | **executed**: Python `natkey` ≡ JS `nk()`/`cmp()` on 57 names (38 live + 19 adversarial), identical order |

## Part 3 — Issues found in the plan document itself (not in the code)

1. **`placeholder-filename` regression expectation is half-wrong.** The F14
   code fix works (row intact, `#25` passes), but the expectation "#24 and
   #25 pass" is false: a legitimate filename containing `{{` trips check
   `#24 no unfilled placeholders` (`"{{" not in page`). Either scope `#24` to
   the known placeholder tokens or amend the expectation.
2. **`trees-prefix` regression expectation conflicts with `#27`.** With the
   fixture's 10-byte `.mp4` sizes (LFS suspects), `verify --path media` fails
   `#27 LFS resolution complete` — by design — not "exits 0". Use ≥1 KB
   fixture sizes or amend the expectation.
3. Minor: the v2.1.0 template ships `{{FOOTER}}` but no `{{DATE}}` token, so
   the builder's `{{DATE}}` substitution is a no-op (date flows via
   `DEFAULT_FOOTER`); §1's change matrix implies both.
4. Minor: `--date` is not covered by the `{{` guard that `--title`/`--footer`
   get; a `--date '{{X}}'` would trip `#24`.

## Verdict

The audit's findings are real and the v2.1.0 patch is sound and now
executed end-to-end with the evidence above. Remaining gap: the browser
matrix (needs a real browser) — unchanged from the plan's own ledger.

---

## Part 4 — Application record (2026-12-04, second pass)

v2.1.0 from plan §4 was applied to the shipped components (SKILL.md,
references/, assets/player-template.html, scripts/build_player.py,
scripts/verify.py, evals/evals.json, plus the new scripts/fetch_inventory.py)
via exact-fenced extraction, together with the four Part-3 corrective deltas:

1. **#24 scoped (issue 1).** `"{{" not in page` was false-red on a legitimate
   filename containing `{{`. Check #24 now matches the builder's own token
   names (`TITLE|COUNT|ROWS|CONFIG|SCRIPT_SRC|FOOTER|DATE`) **outside the
   baked rows** (`<li class="item">…</li>` stripped first), where only the
   builder writes. The `placeholder-filename` regression now passes #24 **and**
   #25 (verified below); an unfilled `{{ROWS}}` still trips it because it sits
   outside row markup.
2. **trees-prefix expectation amended (issue 2).** `evals/evals.json` now
   pins the fixture size (4,096 bytes) and documents that sub-1-KB media
   fixtures fail #27 by design until resolved via the sidecar.
3. **`{{DATE}}` token added (issue 3).** The template sub-line now carries
   `baked {{DATE}}`, so the builder's `{{DATE}}` substitution is no longer a
   no-op and the baked date stays visible even with a custom `--footer`.
4. **`{{` guard extended to `--date` (issue 4).** The builder rejects a
   `--date`-supplied placeholder marker exactly like `--title`/`--footer`.

Minor consistency fix: SKILL.md's tree comment corrected to the actual
219-line template.

**Re-verification of the applied files (executed):** live Runbook A on the real
`mygithubaccount/misc` `media-repo/folder4` folder — fetch 38 files / 433,150,969 B /
4 duplicate-SHA pairs / 0 LFS suspects, build exit 0 with resolved sidecar,
verify **30/30 ALL PASS**; plus a 33/33 fixture runbook: deterministic rebuild
(identical SHA-256), error/empty guards (exit 2), LFS tri-state (exit 3 / 0,
#27 gate, sidecar-vs-raw false-red proof), live network probes on the reachable
raw host (real bytes → `False`; 404 → `None`), 6/6 mutations each failing its
named check (including a new unfilled-token → #24 case), trees-prefix with
`--path`, control-char and placeholder filename regressions, `--allow-empty`
gating, the extended `--date`/`--title` guards, and JS↔Python sort parity on 62
names (Node 24). Still deferred: the browser matrix (no browser in this
environment) — the same three new rows the plan calls out remain unproven
statically.
