# Audit trail — historical, not part of the skill contract

These files are **provenance for the current release** (read on demand; `SKILL.md` never
loads them):

- `findings_and_suggestions_for_improvement.md` — original v2.0.0 audit findings
- `patching_plan_validation_report.md` — executed validation record of the v2.0→v2.1 plan
- `v2.1_audit_report.md` — the audit that cleared v2.1.0 and raised M1/L1
- `v2.1_suggested_patching_plan.md` — the F15/LFS-fixture plan (applied in 2.1.1)
- `v2.1_test_execution_1.md`, `v2.1_test_execution_2.md` — the two relax5 execution runs
- `v2.1_test_execution_comparison.md` — comparative verdict of the two runs
- `v2.1.1_test_execution_1.md`, `v2.1.1_test_execution_2.md` — the relax4/relax3 independent runs against v2.1.1 (both hand-inlined the pipeline; both delivered a transcription-broken `safe()`, and run 1 hand-miscomputed the count badge)
- `v2.1.1_suggested_patching_plan.md` — the plan validated and applied in 2.2.0 (its check-08 regex replacement was rejected by execution: the shipped regex never reproduced the reported false positive, and the proposed replacement misses the `sink-compound` mutation)
- `v2.2.0_patching_plan_validation_report.md` — executed validation record of the v2.1.1 plan
- `v2.2_suggested_patching_plan.md` — the v2.2 audit (fetch integrity, mutation no-op, CI budget, orchestrator)
- `v2.2_test_execution.md` — the relax6 execution run against v2.2.0
- `v2.3.0_patching_plan_validation_report.md` — executed validation record of the v2.2 plan (all seven suggestions applied: checksums + fetch integrity, `mutate.py`, `run_pipeline.py`, `preflight.py`, `--token-env`, CI hardening, fixture cwd fix)
- `v2.3_suggested_patching_plan.md` — the v2.3 audit (check-08 false positive, restricted-Python contingency, partial-tree fetch, tiny-media guidance)
- `v2.3_test_execution.md` — the relax7 execution run against v2.3.0 (hand-replicated under restricted Python; its baked list holds 48 rows while the badge claims 62 — the hand-assembly hazard, live)
- `v2.3.1_patching_plan_validation_report.md` — executed validation record of the v2.3 plan (three documentation suggestions applied; the regex suggestion rejected by execution — already remediated in 2.2.0 and strictly stronger than the proposed replacement)
- `v2.3.1_test_execution_1.md`, `v2.3.1_test_execution_2.md` — the two relax8 execution runs against v2.3.1 (all gates green both times; the lossy-channel and split-egress hazards predicted by the skill materialized in both runs and were neutralized by design)
- `v2.3.1_suggested_patching_plan_1.md` — findings F1–F10 (bootstrap, budget accounting, coverage wording, fixture prose, MiB badge, discoverability, CSP relaxations)
- `v2.3.1_suggested_patching_plan_2.md` — the second independent evaluation (quick-start, `--skip-mutations`, preflight UX, fetch helper)
- `v2.4.0_patching_plan_validation_report.md` — executed validation record of the two v2.3.1 plans (bootstrap.py shipped as the Phase 0 gate; MiB relabel in full P8 lockstep; F8 found already implemented; F9 rejected as intentional redundancy; all other items applied)
- `v2.4.0_test_execution_1.md`, `v2.4.0_test_execution_2.md` — the two relax10 execution runs against v2.4.0 (gates green both times; the ephemeral-sandbox and last-mile hazards materialized and were improvised around — those improvises became v2.5.0 features)
- `v2.4.0_suggested_patching_plan_1.md` — findings F1–F9 (ephemeral recipe, artifact digest mandate, title suffix, silent sources, Blobs-API codec route, sampling strategy, mutation-7 prose fragility, per-family gaps, run-vs-read wording)
- `v2.4.0_suggested_patching_plan_2.md` — findings M1/M2/L1–L6/I1–I2 (sync 1,000-cap guard, last-mile delivery + integrity sentinel, unpinned-ref warning, constrained runners, focus-not-obscured, ETag future note)
- `v2.5.0_patching_plan_validation_report.md` — executed validation record of the two v2.4.0 plans (sync cap guard + checks 31/32 + mutations 8/9; artifact digest in the builder report and output contract; runtime integrity sentinel; ephemeral-sandbox recipe; per-family gaps; F7's suggested wording corrected against mutate.py's authoritative bytes; I1 deferred by its own precondition)

Superseded material (the 78 KB v2.0 patching plan, alternate-model transcript, session
logs, sample artifact) was moved out of the installable tree to
**`docs/skill-audit-archive/github-folder-playlist/`** at the repo root (L1 cleanup);
git history retains every byte.
