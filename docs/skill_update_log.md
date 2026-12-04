I've internalized the operating instructions. This is a repo maintenance task (Mode D — documentation sync + git operations). Let me plan it out first.
**Plan:**
1. Set up SSH key → clone repo
2. Read all 4 target docs + scan `skills/` for spec-compliant SKILL.md files
3. Read the SSH wrapper skill instructions
4. Sync all 4 docs to the actual skill inventory
5. Commit to `main` → push via wrapper script

Starting with SSH setup and clone:
No `ssh` binary — the wrapper script likely exists precisely for that reason (Python-based SSH). Let me check Python SSH libraries:
paramiko installed. Now validate the key and clone the repo (HTTPS for clone since no ssh binary; the key will be used for push via the wrapper):
Key deserialization failed — let me investigate whether the key file content is intact:
Key file is intact (magic bytes valid). Let me parse the OpenSSH key structure manually to check its validity, and try paramiko's loader:
密钥在结构上是 100% 有效的（未加密的 ed25519，检查整数匹配，填充正确）。`cryptography` 加载失败看起来像是库版本问题。让我直接测试 paramiko：
pip installed to system Python, but active python3 is a venv. Let me install into the correct environment:
Key loads successfully with paramiko (venv). Now cloning the repo via HTTPS:
Repo cloned (16,061 files). Now exploring the top-level structure and the skills folder:
282 entries in `skills/`, 250 with SKILL.md at top level. Let me check the 4 target docs' sizes, then read them:
README 已读取 —— 提到有 218 个技能（可能已过时，而实际已有 250 个 SKILL.md 文件）。让我阅读库存文档并检查这两个副本是否不同：
Both inventory files are identical (synced copies). Let me read the catalog and the inventory's exclusion section:
Now I understand the full doc structure. Let me examine the inventory entry formats for skills with sub-skills and structures:
I have the full format picture now. Let me check git history since the last sync and PyYAML availability:
Now writing the scanner script that validates each skill per the skill-spec:
Scan complete: **271 folders + 11 files → 250 with SKILL.md → 221 spec-compliant** (old docs say 218). Let me diff against the current inventory to identify what changed:
Clean diff: **3 new valid skills** (`full-page-screenshot`, `replicate-web-app`, `web-app-foundation`), 1 new invalid (`ecommerce_website_scaffold` — underscore/hyphen mismatch), and the "SKILL.md" in my old-parse is a regex false positive to verify. Let me inspect:
Confirmed — line 2494 was a section heading (false positive); old = exactly 218 skills. Now let me verify nested sub-skill counts and check the category membership map from the old inventory:
My scanner found more nested SKILL.md than the old doc counted (122 vs 4) — the old inventory evidently applied stricter criteria for what counts as a "sub-skill/template". Let me see how the old doc handled these cases:
The old scanner counted sub-skills for **listed skills at depth-1 only** (design's style-skills at depth 2-3 and loop-builder's test fixtures were excluded; microsoft-foundry counted only `finetuning`, not `models/deploy-model`), while grouping folders list nested sub-skills at any depth. Let me verify grouping folders match, then check the description truncation rule used in the docs:
Grouping folders all match. Truncation is at ~600 display chars. Let me pin down the exact rule (whitespace normalization + pipe handling):
Rules pinned down: catalog escapes `|` as `\|`, inventory keeps raw; both normalize whitespace and truncate at 597+`...` (600 total). Now let me verify invalid-reason strings match the old doc, and extract the exact boilerplate skeleton of both docs:
Two char-count diffs to verify — either those files changed since last sync or a parse nuance. Checking git history:
Files unchanged — the old doc's counts (1477/1130) were off by one; my YAML-parsed counts (1478/1131) are accurate and will be used. Now let me extract the exact document skeletons to replicate:
所有格式详情已获取。现在让我阅读 SSH 包装器 skill（任务 4）以了解推送流程：
SKILL.md 已阅 — 我需要 paramiko ssh shim（附录 A），因为此沙箱中没有 OpenSSH 二进制文件，然后使用 `--key-file` 调用包装器。让我阅读一下包装器脚本本身，以确认其 CLI 和默认远程仓库：
I've fully absorbed the wrapper contract. **Key discovery**: the wrapper computes `repo_root` as two levels above its own location (field-tested as `docs/ssh_git_wrapper_v3.py`), but in this repo it lives three levels deep — so I'll copy it (byte-identical) to `<repo>/docs/` for invocation, exactly matching the runbook's documented usage, and remove it after. Also the default remote is the task-management repo, so I must pass `--remote git@github.com:nordeim/my-pi-agent.git`.

First, per the SKILL.md troubleshooting note, let me verify the wrapper's on-disk BEGIN delimiter isn't actually corrupted (display redaction artifact):
The `True` confirms real BEGIN bytes exist in the file, but my printed constant may itself be redacted by the display layer. Let me check via base64 (redaction-proof):
Base64 decodes to `-----BEGIN OPENSSH PRIVATE KEY-----` (35 chars) — the on-disk constant is intact; the earlier `[REDACTED:...]` display was exactly the redaction artifact the SKILL.md warns about. No repair needed.
Now let me map the exact structural skeleton of the old inventory (separators, section boundaries) before writing the generator:
I noticed possible category inconsistencies between README narrative and catalog table (e.g. `laravel-12`). Let me extract exact category membership from both the catalog and inventory and cross-check:
Catalog and inventory agree perfectly (218, same categories, alphabetical within each). Let me verify the laravel-12 oddity directly in the inventory before deciding on README blurb fixes:
已确认 —— 实际的类别成员资格与一些 README 的简介存在出入。让我列出分类 3 和 5 的实际成员，以准确评估我所涉及的 README 简介：
Category ground truth established. The README cat-3 blurb's "Laravel 12" mention is erroneous (it's in cat 1) — I'll fix that during the sync. Let me verify exact entry spacing/format in the raw inventory, then write the generator:
One fix needed: my scanner truncated nested descriptions at 400 chars, but the docs display up to 600. Let me fix and re-scan:
Now writing the document generator — it reproduces the exact established format with refreshed data:
Generated. Now the critical verification — the git diff should show ONLY expected changes:
Diff reveals metadata-order nuances: the old doc emitted License/Author/Version in **frontmatter key order** (charts: Author→Version→License; pptx-unified: License→Version→Author), and shows field removals I must verify against actual frontmatter. Let me inspect:
The old scanner promoted `metadata.author`/`metadata.version` sub-keys and preserved frontmatter key order. Let me confirm with full frontmatter dumps of the affected skills:
Rule confirmed: old generator promoted `metadata.author`/`metadata.version` and emitted License/Author/Version in frontmatter source order (metadata sub-keys at the `metadata` position, in internal order). Let me see the full remaining diff to catalog all changes:
All discrepancies trace to the `metadata:` promotion + key-order rule. Let me view the diff tail to catalog any other change types (titles, file counts, descriptions), then fix the scanner:
Diff fully cataloged. The remaining fixes: `metadata:` promotion + key ordering. Let me verify the two nested-name changes are genuine frontmatter changes, and check aminer/memory-architecture key order:
All verified — nested names genuinely changed; order follows frontmatter source order including `metadata` sub-keys. Updating the scanner and generator:
Diff is now clean — remaining changes are only genuine data updates (nested skill renames reflect actual frontmatter changes since last sync). Let me check the catalog diff:
Catalog diff is exactly as expected. Now running comprehensive validation of the generated docs:
Analyzing the 4 failures: #1 was my test's wrong expectation (`vue-3-nuxt` sorts before `web-app-foundation` — the doc order is correct), and #2-4 look like test-regex bugs. Let me re-verify with corrected checks:
All checks pass. The three generated docs are fully synced and validated. Now the surgical README.md edits:
Typo in my old_str ("VITE" vs "Vite") — atomic failure, nothing applied. Retrying with correct text:
Unicode nuance likely. Let me extract the exact line bytes:
Line 3 already shows 221 — the first MultiEdit may have partially applied. Let me check the current state:
First MultiEdit applied edits 1-4 then stopped at the #5 failure. Applying the remaining three edits:
All README edits applied. Final verification — complete README diff plus a check for any stale "218" references:
All 4 docs synced, no stale refs, clean working tree (only target files modified). Now committing — checking git identity first:
Committed `89bc61b7` to main (4 files, +122/−51), tree clean. Now the push — setting up the paramiko ssh shim per the SKILL.md Appendix A (outside the repo, venv python that has paramiko):
Shim works — GitHub authenticated the key (the "Invalid command" message is GitHub's expected response to a non-git command, confirming auth success). Now deploying the wrapper to `docs/` (matching the field-tested two-level path) and running the dry-run:
Dry-run passed (exit 0) — auth works, remote `main` is at `130402fe` (our base, fast-forward). Executing the real push:
**Push succeeded and verified** — remote `main` @ `89bc61b` == local HEAD. Now the runbook's post-push steps: independent remote verification, cleanup of the wrapper copy, and shredding the operator key:
The `&&` chain broke at my verification mistake (bare `ls-remote` had no `GIT_SSH_COMMAND`), so the key shredding did NOT run yet — key still intact. Redoing verification properly with the env var, then cleanup:
**独立验证通过**：远程 `main` 分支 == 本地 HEAD == `89bc61b7c8682d0d815f1caa7edd47bd09c952df`。最终清理：
All done — clean tree, branch synced with origin. Writing the worklog:
Done. **Commit `89bc61b7` is pushed to `main` and independently verified** (remote ref == local HEAD == `89bc61b7c8682d0d815f1caa7edd47bd09c952df`).

## Verification ledger

| Claim | Evidence |
|---|---|
| **Scan: 221 spec-compliant skills** | 271 top-level folders scanned → 250 with `SKILL.md` → 221 pass validation (`name` lowercase/digits/hyphens ≤64 matching folder, `description` ≤1024), 29 fail, 21 grouping — all cross-checked against the prior 2026-10-02 sync |
| **What changed since last sync** | +3 new skills (`full-page-screenshot`→cat 5, `replicate-web-app` & `web-app-foundation`→cat 1: counts 28→29, 50→52); +1 exclusion (`ecommerce_website_scaffold`, name/folder mismatch); 2 nested sub-skill renames; 2 off-by-one char-count corrections |
| **All 4 docs updated** | Inventory pair regenerated byte-identically (established convention, incl. `metadata.author/version` promotion + key-order + 600-char truncation rules); catalog rows 218→221; README counts fixed in 4 places + new-skill mentions + dropped erroneous "Laravel 12" from the cat-3 blurb |
| **Push via wrapper, main only** | Followed the SKILL.md runbook: paramiko ssh shim (Appendix A, no OpenSSH binary in sandbox) → dry-run exit 0 → real push exit 0 with wrapper's built-in verification → independent `git ls-remote` match |
| **Key hygiene** | Key never entered the repo; wrapper's temp key + my operator key both shredded post-verification; working tree clean |

**Suggested next steps:** fix the 29 excluded skills' frontmatter (e.g. `ASR`/`TTS`/`VLM` name casing, `ecommerce_website_scaffold` underscore→hyphen, over-length descriptions) so they pass validation on the next sync — the exclusions table in `skills-inventory.md` lists each one's exact reason.

I'll continue the task from where we left off. Let me set up a structured plan and check the current workspace state first.
The worklog shows the previous session completed a full docs sync (commit `89bc61b7` pushed to main). Now I'll verify the current state of the clone, scripts, and environment.
Clone is clean and current at `89bc61b7` (our previous push). The paramiko ssh shim exists. Now let me get the full workspace skills inventory and find the venv with paramiko.
All 67 workspace skills have SKILL.md files. Now let me examine the ssh shim, the scanner script, and the repo's skill list to plan the merge.
The shim relies on `/home/z/.venv/bin/python3`. Let me verify that venv, and simultaneously check the skill-creator git history for regressions.
The venv is ready (paramiko 5.1.0 + cryptography 44.0.3). skill-creator has 2 commits in history. Let me examine the most recent sync commit for potential regressions.
That commit made a large change (489 lines) to skill-creator. Let me do a deep regression analysis — comparing section structure between the old and new versions.
The new version is substantially larger (33KB vs 13KB). Let me check if key old sections' content was preserved or lost, and compare against the workspace's skill-creator version.
The repo's skill-creator is nearly identical to the workspace canonical version — only minor frontmatter differences. Let me verify no conceptual content was lost in the sync commit and check the subfolder parity.
Concepts are all preserved. Let me check the invisible character difference and subfolder parity between repo and workspace skill-creator.
关键发现：该同步提交未触及支持文件（无回归），且仓库中保留了 3 个额外文件。让我修复行对齐检查，然后开始核心刷新工作——扫描工作区技能的规范合规性。
Differences resolved: the repo's skill-creator is actually slightly MORE refined than the workspace version (better wording, richer frontmatter). **Regression check verdict: NO regression** — the sync commit grew the skill 13KB→33KB, preserved all concepts and support files, and kept 3 repo-specific extras.

Now let me scan the workspace skills for spec compliance.
50 workspace skills are spec-compliant; 17 have header issues. Now let me compute the overlap with the repo's 221 valid skills.
Interesting — 8 workspace skills (ASR, TTS, VLM, etc.) are neither in "common" nor "ws-only", meaning matching folders already exist in the repo (possibly as invalid/grouping entries). Let me check those.
Complete picture achieved. `LLM` (workspace) ↔ `llm` (repo) is a case-insensitive common match, and 7 skills are common-but-invalid on both sides. Let me verify the recent commits didn't touch skill-creator, then measure the actual content differences across all common skills.
Regression check fully closed: recent commits never touched skill-creator; the only sync (08a9a877) was verified non-regressive. Now let me measure actual content differences across all 61 common skill pairs.
Only 19 of 61 common pairs differ — a very manageable merge scope. Let me examine the specific differing files to determine merge direction for each.
Now let me examine each differing SKILL.md to determine the merge direction. Starting with the first batch:
Fascinating — the repo is often AHEAD of the workspace (repo has richer versions). Let me look at the actual diffs for these pairs.
Clear pattern emerging: the repo often holds the *refined* versions (condensed compliant descriptions, extra Cross-References sections). Let me examine the remaining pairs.
Most pairs: repo is richer, differences are additive (repo has extra sections). Let me verify whether the workspace versions have any unique content the repo lacks — the true "merge" check.
Refined analysis: most pairs need no merge (repo ⊇ workspace). True merge candidates: **agent-browser** (98 ws-unique lines), **design** (292 ws-unique lines), **pdf** (briefs differ), plus small items. Let me dig into each.
Key decisions crystallizing: charts/fullstack-dev/agent-browser → keep repo (all ws content covered); quiz-mastery's `.claude/settings.json` is a machine-local artifact → skip. Now the three real cases: **design**, **pdf**, **aminer-free-academic**.
The pdf case needs ground truth from the shared (identical) script files to determine which side's references are current. Let me check.
pdf verdict: repo is current (shared cover.md confirms "Template 07 Crystal Blue"/"Template 04 Academic Symmetric" — repo's references correct, workspace's stale). Let me verify the last pdf detail, then resolve design and aminer-free-academic.
pdf confirmed: repo is current (stale section reference + nonexistent Template 05 in workspace version). Now the design skill — the hardest case. Let me study its diff structure closely.
aminer-free-academic verdict: workspace version is newer (current `publicapi.chatglm.cn` gateway, matching the already-synced aminer-daily-paper pattern). Now the design skill deep-dive:
The design skill is a genuine two-generation divergence. Let me check if the repo's metadata block is a pi-agent platform convention, and examine the support file diffs.
Only 2 repo skills carry that metadata block — it's a specific variant, not a platform-wide convention. Let me examine the design support files' diffs to complete the merge decision.
Let me check the internal consistency requirements — how the workspace design SKILL.md references its support files.
All other design family files are identical — confirming the workspace's 3 diverged files are the current generation. Let me do a final quality read of the support files to solidify the merge direction.
The workspace quality-gate.md reveals the metadata convention evolved into proper frontmatter. Let me check the family-wide frontmatter convention to finalize the design merge approach.
Family convention confirmed: metadata belongs in frontmatter. Final check — does the workspace quality-gate/design-system-generation cover the repo's unique sections (editability markers, Project Card, Type Roles)?
设计合并已完全解析 —— WS TIER-1 核心涵盖了所有 repo gates（真实性 #4、anti-slop #7、可编辑性 #8），且两个支持文件自 2026 年 7 月以来均未更改，确认 WS 是当前的世代。现在让我检查 4 个候选的添加项以及最后一个 `agent-browser` 细节。
agent-browser confirmed (repo covers all commands). The 4 additions are clean and distinct from existing repo research skills. Let me verify no duplication with repo's `research`/`research-and-web` and check the additions' file lists.
All verification complete. The plan is locked. Let me update the todo list and review the docs generator before executing the merge.
The generator loads established category assignments from the existing inventory and needs `NEW_CATEGORIES` entries for new skills. Let me check where the aminer/research family skills are categorized.
Category assignments determined: `aminer-deep-search` → cat 4 (aminer family), the other three → cat 8 (document/content outputs, matching the existing `research` skill). Now let me write the merge execution script.
Let me clean up a leftover dead-code block in the script before running:
Merge applied. Let me validate the merged design/SKILL.md and re-scan the repo.
**225 valid skills** confirmed (+4), invalid/grouping unchanged. Now let me update the docs generator with the new category assignments.
Docs regenerated correctly: cat 4: 11→12, cat 8: 24→27, total 225. Now the README surgical updates:
Now the surgical README updates via MultiEdit:
All README edits applied. Now let me run comprehensive validation on the regenerated docs.
29/30 — the single "failure" is a bug in my check itself (a 2-column table row has 3 pipes, not 4). Let me re-verify with the correct expectation:
All checks pass. Let me do a final integrity check on the merged design file, then review the push runbook.
Pre-existing whitespace confirmed (leaving untouched). Now let me read the push runbook before committing.
The runbook is clear. Let me check the wrapper's repo-root resolution logic to run it correctly from this repo.
The wrapper needs `--remote` override and must run from `docs/` (two-levels-up repo-root check). Let me check the repo's verification gate situation first, then commit.
The gate targets `extensions/*.ts` (untouched), but let me run the typecheck anyway to honor the runbook's verification rule:
Gate is N/A (markdown-only change, no node_modules — same as the previous docs-only push). Now let me save the SSH key outside the repo and validate it:
Key validated (ed25519, loads correctly). Now the two atomic commits:
Let me check the author convention used by the previous session's commit:
Consistent with the previous session's author. Now commit 2 — the docs alignment:
Both commits on main, tree clean. Now the push sequence per the runbook — deploy wrapper copy, verify integrity, dry-run first:
Dry-run clean — auth works, fast-forward `89bc61b7..4e63b1b1` confirmed. Now the real push:
Push verified by the wrapper (`remote refs/heads/main @ 4e63b1b == local HEAD`). Now the post-push hygiene — independent re-verification, wrapper copy removal, key shredding:
The `&&` chain broke at the direct ls-remote (shim needs the key via GIT_SSH_COMMAND, which only the wrapper sets). Let me redo the cleanup steps properly and verify via the HTTPS remote:
Everything verified and cleaned up. Let me update the worklog and finalize:
All done! Here's the wrap-up:

**✅ skill-creator regression check — clean.** Only commit `08a9a877` ever touched it (canonical sync, 13KB→33KB, all concepts and support files preserved); recent commits never did.

**✅ Skills refresh (merge method):**
- **Added 4** spec-compliant skills: `aminer-deep-search`, `experiment-suite`, `literature-survey`, `research-explorer`
- **Merged 2**: `design` (current-generation body + repo platform metadata promoted into frontmatter) and `aminer-free-academic` (updated to the live API gateway)
- **Verified 55 other common pairs** already current in the repo (checked byte-level against shared ground-truth files) — no blind overwrites
- **Skipped 2** non-compliant workspace skills (`contentanalysis`, `stock-analysis-skill`) per your spec-compliance rule

**✅ Docs aligned** — all four files now reflect **225 skills** (cat 4: 11→12, cat 8: 24→27), 30/30 validation checks passed.

**✅ Pushed to main** — commits `092b9c12` + `4e63b1b1`, remote ref verified == local HEAD via the SSH wrapper runbook; key shredded after.

**Suggested next steps:** review the design merge on GitHub (the most opinionated change — metadata now in frontmatter); optionally fix the 2 skipped skills' headers locally and I can add them in a follow-up; or address the 29 standing exclusions (e.g., condensing `aminer-free-academic`'s 1478-char description would graduate it into the catalog).

我将接续我们之前的工作，进行 `my-pi-agent` 代码仓库的迭代技能更新。让我首先制定计划并检查当前的工作空间状态。
The worklog shows Tasks 1 and 2 completed successfully — the repo is now at 225 spec-compliant skills with docs synced. Now for Task 3: the mattpocock/skills merge exercise. Let me verify the workspace state.
The clone is clean on main @ 4e63b1b1. Now let me clone the mattpocock/skills repo (Task 2).
Cloned successfully. Let me explore the structure and understand the repo's conventions.
格式符合技能规范。现在让我检查一下我的现有扫描工具，并使其适配 mattpocock 仓库的结构（技能嵌套在分类文件夹下）。
现在让我查看 mattpocock 仓库的 README 和规范文档以了解上下文，然后编写一个适配的扫描器。
已理解 Repo 结构。现在让我为 mattpocock repo 编写一个适配的扫描器（Task 3）。
All 38 mattpocock skills are spec-compliant. Now let me check name overlaps with the my-pi-agent repo and review descriptions for ranking.
值得注意的是：38 个 `mattpocock` skill 中有 28 个已经存在于 `my-pi-agent` 中（名称相同）—— 因此这项工作确实需要进行真正的合并。让我对比一下这些常见 skill 的版本以确定时效性，并提取描述进行排名。
Now let me examine the actual diffs on the 16 divergent common skills to determine which side is current (repo-ahead vs repo-stale).
The pattern is clear: mattpocock HEAD is *newer* (e.g., the upstream `CONTEXT.md`→`GLOSSARY.md` rename, new `/implement-spec`+`/pr`+`/retro` flow in ask-matt). Let me check how these skills arrived in the repo and view the remaining diffs.
有意思的是 —— 对于 `handoff`，仓库副本似乎是一个更丰富的分支。在决定合并方向之前，让我先检查一下 `handoff`、`domain-modeling` 和 `codebase-design` 的上游历史。
现在让我验证一下其他存在差异的技能是否只是上游的旧快照（而不是本地增强版本），并检查 `handoff` 的 `agents/openai.yaml` 差异。
所有 15 个存在差异的通用技能均已确认是过时的上游快照（可安全快进）；只有 `handoff` 是本地分叉。现在让我提取所有描述，以构建通用实用性排名（任务 4）。
All 38 descriptions reviewed. Now let me examine the repo's `handoff` local fork in full and the `agents/openai.yaml` diffs, then finalize the ranking.
The `handoff` analysis is complete — the repo's rich fork already absorbs most upstream value; only the precise temp-dir resolution and the `openai.yaml` interface block are worth merging in. Now let me check the repo's doc category scheme for placing the 3 new skills.
The doc-generation pipeline is understood. Let me check the remaining details (pr/CREDITS.md, LICENSE) and then write the ranking + merge execution.
已收集所有详细信息。现在让我生成排名报告（已逐项列出，根据通用实用性进行排名），然后执行合并。
Task 4 complete — ranking documented. Now writing the merge execution script (Task 5).
The additions failed because `rmtree` expects an existing folder. Let me patch the script to be idempotent and safe to re-run.
合并已成功执行，且完全符合预期的文件更改。让我抽样检查关键合并，并重新扫描代码库。
**228 valid skills** confirmed (+3 new). Now updating the doc generator with new-skill categories and regenerating the three docs.
统计数据排除了这 3 个新技能（cat 7 保持在 32，总数为 225）—— 文档没有变化。让我检查一下生成器的主逻辑，看看原因。
Found it — `scan_skills.py` writes JSON to **stdout**, but I piped it to the terminal instead of redirecting into `scan_results.json`, so the generator read the stale 225-skill file. Let me fix that and regenerate.
文档已成功重新生成 —— cat 7 = 35，total = 228。现在进行 README 的细微修改。
All README edits applied. Now let me run a comprehensive verification suite on the full change set.
Both failures are check-expectation bugs, not real problems: README has exactly 4 "228" spots (as documented in prior syncs), and the handoff `openai.yaml` converged to be byte-identical with upstream (the interface block I merged matches upstream exactly). Let me correct the checks.
All 101 checks pass. Now let me commit in two logical commits (skills merge, then docs sync), following the established convention.
Both commits created cleanly on main. Now for the push — let me re-read the wrapper SKILL.md runbook and check the environment.
Runbook understood. Let me verify the environment (shim, venv) and run a syntax sanity check on the shell script we merged.
Environment verified (shim + venv intact, no system ssh — as expected). Now saving the operator key outside the repo with 0600 perms.
Key validated — fingerprint matches the worklog record (`3ddaNlFhMz1JXiGEDgVEaRsUzI4Ev0IpGEEB7NnU4PU`). Now deploying the wrapper copy per the runbook.
Dry-run passed — auth OK, remote at 4e63b1b1, fast-forward to 1b6fb01d confirmed. Executing the real push.
Push verified by the wrapper (remote main @ 1b6fb01d == local HEAD). Now cleanup and independent re-verification.
Push fully verified and cleanup complete. Let me record the worklog entry for Task 3.
The mattpocock/skills merge exercise is complete and pushed. Here's what was done:

**Scan & rank** — All 38 bundled skills in `mattpocock/skills` are spec-compliant. I ranked them on a documented rubric (frequency / breadth / maturity per the repo's own curation tiers / autonomy) and selected the top 20.

**Merge (top 20)** — 28 already existed in your repo (added 2026-08-22):
- **11 refreshed** to upstream HEAD — proven stale verbatim snapshots; notable changes include the upstream `CONTEXT.md`→`GLOSSARY.md` rename (incl. `GLOSSARY-FORMAT.md`), wizard template fixes, and refined flows
- **handoff** — true merge: kept your rich local fork, adopted upstream's temp-dir resolution precision + harness interface metadata
- **3 added**: `implement-spec`, `pr`, `retro` (all referenced by the refreshed flow)
- 5 already current (research, prototype, writing-for-agents, to-spec, grill-me)

**Docs & push** — All 4 docs aligned to **228 skills** (cat 7: 32→35); 101 verification checks passed; commits `2ffec8a2` + `1b6fb01d` pushed to main via the SSH wrapper with remote-ref verification, then keys shredded and temp copies removed.

**Suggested next steps**: (1) a later re-sync when mattpocock's `in-progress` beta skills (chief-of-staff, loop-me, writing-*) graduate; (2) consider refreshing the runner-ups (triage, wayfinder, improve-codebase-architecture) if you adopt their issue-tracker setup; (3) optionally tackle the 29 non-compliant skills sitting in the exclusions list.

I'll continue with the skills refreshment exercise, now targeting the `michael-denyer/pstack-claude` repo. Let me set up a task plan and check the current workspace state first.
The worklog shows Tasks 1–3 are complete (repo is at commit `1b6fb01d`, 228 spec-compliant skills). Now I'll execute the same exercise with the `michael-denyer/pstack-claude` repo. Let me check the workspace state.
The LS tool is timing out. Let me try a Bash approach instead.
Workspace state confirmed: `my-pi-agent` clone is clean on main @ `1b6fb01d` (Task 3's verified push). Now let me clone the `pstack-claude` repo and explore its structure.
Cloned `pstack-claude` @ `903e738` — it's a Claude Code plugin repo. There's no top-level `skills/` dir, so let me find where SKILL.md files live.
The repo bundles **67 skills** under `plugins/pstack/skills/`. Let me examine their YAML headers, the NOTICE file (attribution info), and check for overlap with my-pi-agent's existing skills.
All skills carry YAML frontmatter. Let me check the NOTICE file and previous scanner script structure, then write a scanner for pstack.
NOTICE reveals three upstream lineages (all MIT): pstack-derived core skills, cursor-team-kit skills, and thermos skills. Overlap with my-pi-agent is only 3 skills (`tdd`, `teach`, `unslop`). Let me review the previous scanner to reuse its validation logic.
Let me quickly resolve the 67-vs-65 count discrepancy, then write the pstack scanner.
Clear now: **65 skill folders, each with one SKILL.md** (my earlier eyeball count of 67 was off). Let me write the pstack scanner script.
All **65 pstack skills are spec-compliant** (0 invalid). `poteto-mode` is a dependency hub (74 files, referenced by 20+ skills via platform mappings). Let me dump the descriptions to build the usefulness ranking.
Now let me analyze the structural dependencies (subagents, plugin-level references) that affect portability when merging into my-pi-agent.
Portability analysis complete. Now let me run the Task-3-style provenance analysis on the 3 overlapping skills (`tdd`, `teach`, `unslop`) in my-pi-agent.
Now let me compare content of the 3 overlapping skills to determine merge strategy.
The two `unslop` copies are same-lineage siblings — my-pi-agent's is a richer evolved fork, pstack's has stable rule IDs cited by other skills. Let me see both fully and check cross-citations.
`unslop` provenance is clear: my-pi-agent's copy is the fuller cursor/pstack snapshot (Lauren Tan MIT license, richer with "Adding soul" + 5 extra rules); pstack's is a pruned port. Now let me map functional neighbors in my-pi-agent to calibrate the ranking's marginal-value column.
Regex extraction was incomplete — let me use proper YAML parsing.
Let me examine poteto-mode's structure (the dependency hub) and its platform mappings, plus pstack's release history for maturity evidence.
Now let me verify poteto-mode's self-containedness (agents/licenses inside the skill folder) — critical for the merge.
poteto-mode is fully self-contained (carries licenses + agent defs + the Pi tool mapping my-pi-agent needs). Let me check my-pi-agent's convention for LICENSE files in vendored skills.
Convention confirmed: source-distribution licenses travel when provided (poteto-mode self-carries); otherwise verbatim copy with provenance documented (Task 3 precedent). Let me inspect the remaining selected skills' reference files.
Note: pstack uses a `user-invocable: false` frontmatter flag (opposite convention of Claude's `disable-model-invocation`). Let me check which selected skills carry extra frontmatter keys, since docs generation must handle them correctly.
Let me check how scan_skills.py (my-pi-agent's scanner) handles extra frontmatter keys — the docs pipeline depends on it.
Pipeline confirmed: only `license/author/version` are extracted for docs — `user-invocable` is silently ignored. Now let me check generate_docs.py's category structure before writing the ranking.
Analysis complete. Now let me write the ranking document — the itemization of all 65 skills with the usefulness rubric.
Ranking documented. Now the merge script — copying the top 20 verbatim with upstream-parity verification.
Merge verified: 20 skills, 98 files, byte-identical to upstream. Now re-scan the repo (248 expected) and update the doc generator's categories.
Scan confirms **248 valid** (+20), invalid/grouping unchanged. Let me check the structure-dirs convention (playbooks/ missing from poteto-mode's structure list).
The `structure` allowlist (scripts/references/scenes/routes/engines + setup.sh) is the established doc convention — keeping it. Now updating NEW_CATEGORIES in generate_docs.py.
文档已按照计划类别重新生成（cat5: 29→31, cat6: 23→35, cat7: 35→40, cat8: 27→28）。现在开始对 README 进行精细修改。
All locations identified. Let me read the exact lines to make surgical edits.
All README edits applied. Now let me write the verification script — first checking the doc formats.
Grep patterns need anchoring. Let me check the inventory entry format precisely.
Entries confirmed present. Now the comprehensive verification script.
23 failures — but they look like check bugs, not doc bugs. Let me inspect the actual formats.
All three are check bugs (catalog uses `**bold**` rows; summary says `**248 skills**`; README line-20 trailing space is pre-existing at HEAD). Fixing the verify script.
All 202 checks pass. Let me confirm the repo's verification gate scope (poteto-mode carries .ts files as skill data), then commit.
Gate N/A confirmed (tsc only checks `extensions/**`). Now committing — skills first, then docs (Task-3 convention).
Both commits on main, tree clean. Now the push phase — first verify the environment (shim, venv) per the runbook.
Environment intact. Now writing the operator key to `/home/z/my-project/.ssh/id_ed25519` (outside the repo, 0600).
Key validated (same operator key as Tasks 2–3). Now deploying the wrapper copy and running the dry-run push.
Dry-run clean (fast-forward `1b6fb01d..94f67b03`). Executing the real push.
Push verified by the wrapper. Now the independent cross-check, wrapper-copy removal, and key shredding.
Push verified end-to-end. Updating the worklog with Task 4's record.
Done — the pstack-claude refresh exercise is complete and pushed to `main`. 

**What happened:** All 65 bundled skills passed spec validation; I ranked them with a documented usefulness rubric, merged the top 20 (10 workflows incl. `architect`, `poteto-mode` with its Pi mapping, `fix-ci`, `deslop` + 10 auto-invoked principles), kept the richer existing `tdd`/`teach`/`unslop` lineages untouched, and synced all four docs to 248 skills. Both commits passed 202 verification checks, and the SSH-wrapper push was confirmed against the remote before the key was shredded.

**Suggested next steps:**
- Review the ranking rationale (`scripts/pstack_ranking.md`) — 42 candidates remain available for a future wave, e.g. `typescript-best-practices` or the thermos audit suite.
- Try `poteto-mode` in your Pi agent — its `references/pi-tools.md` mapping was written for exactly this runtime.
- Point me at another source repo whenever you want the next iteration.
Skills refresh 2026-10-23 (workspace-default merge audit + spec-compliance fixes):
- Refresh audit: compared all 67 workspace-default skills against the repo library. 64 common; repo versions verified as enhanced supersets (spec-compliant names, extended descriptions, Cross-References sections, richer frontmatter) — overwriting from workspace defaults would have regressed them, so common skills were left intact (merge = union already achieved). pdf repo copy is ahead (palette.cascade rename, cover template split); skill-creator history checked (8a211714 import -> 08a9a877 canonical sync): no regression, all 6 referenced paths resolve, repo extras (references/output-patterns.md, references/workflows.md, scripts/init_skill.py) preserved.
- Workspace-only additions audited: LLM -> repo already has llm (compliant); stock-analysis-skill -> repo already has stock-analysis; contentanalysis -> repo already has content-analysis. No duplicates added.
- 29 formerly non-compliant skills fixed to pass skill-spec validation:
  * Renamed folders (git mv, history-preserving): ASR->asr, TTS->tts, VLM->vlm, ecommerce_website_scaffold->ecommerce-website-scaffold; name fields aligned to folders.
  * Name fixes: ai-news-collectors, pdf-old-20260806, podcast-generate, qingyan-research.
  * Descriptions condensed to <=1024 chars (trigger clauses preserved): aminer-free-academic, dotnet-9, fastapi-sqlalchemy, fastify, flutter, go-web, hono, htmx, keystonejs-6, nestjs, nextjs16-react19-tailwindv4-trpcv11-drizzle-better-auth, phoenix-1-7, ponytail, rails-8, react-native-expo, rust-web, solidstart, spring-boot-3, tauri-2, translation-engine.
  * Added missing YAML header: how-to-git-push-using-ssh-wrapper.
- Cross-reference path updates for the renames: image-generation, image-edit, video-understand (../VLM/ -> ../vlm/ etc., 5 links).
- Docs regenerated with the original generator rules (248 -> 277 skills, 14172 files): skills-catalog.md (+29 rows, Category Summary + How to Use preserved), skills-inventory.md + docs/skills-inventory.md (byte-identical copies; exclusion table now 29 -> 0; Summary Statistics refreshed), README.md counts + category tallies.
- New per-category counts: 59/18/24/17/31/36/40/30/12/10 = 277. 21 grouping folders remain excluded by design.
Skills refresh 2026-10-23 (mattpocock/skills top-30 merge by general usefulness):
- Source scan: cloned https://github.com/mattpocock/skills.git @ 5beb35b (MIT); all 38 bundled skills passed strict skill-spec validation (0 failures). Full itemized ranking with rubric and dispositions recorded in the session's ranking artifact (scripts/mattpocock_ranking.md outside the repo).
- Collision analysis: 31 of 38 names already exist in the library. 26 byte-identical to upstream (prior merge 2ffec8a2) -> no action; 5 differ; 7 missing.
- The 5 differing resolved: handoff repo copy is a richer local fork that already absorbed upstream's unique value (temp-dir resolution, suggested-skills, redaction) -> untouched. The other 4 were blob-proven pure stale upstream snapshots (no local edits) and were refreshed to upstream HEAD: ask-matt (pre-954ee7f), improve-codebase-architecture + triage (pre-d80fa0f GLOSSARY rename), wayfinder (pre-8295b8e). Descriptions and auxiliary files unchanged — only SKILL.md bodies evolved.
- 4 missing skills added verbatim (top-30 members): writing-fragments, writing-shape, writing-beats (explore/exploit writing craft) and chief-of-staff (long-running goals via coordinated subagents + wiki memory). Each is self-contained (SKILL.md + agents/openai.yaml); extra frontmatter keys (disable-model-invocation, argument-hint) are spec-tolerated.
- Excluded from the top 30 (8): grill-me, wait-what, setup-ts-deep-modules, migrate-to-shoehorn, scaffold-exercises (already present, left untouched), loop-me, claude-handoff, setup-matt-pocock-skills (not added: personal-workflow niche / Claude-CLI-specific variant of handoff / suite meta-installer).
- Docs regenerated with the original generator rules (277 -> 281 skills, 14180 files): skills-catalog.md (+4 rows), skills-inventory.md + docs/skills-inventory.md (byte-identical copies; Summary Statistics refreshed: 302 top-level folders scanned), README.md counts (5 places) + category tallies.
- New per-category counts: 59/18/24/17/31/36/41/33/12/10 = 281. 21 grouping folders remain excluded by design.
Skills refresh 2026-10-23 (pstack-claude top-30 merge, iteration 2 by general usefulness):
- Source scan: re-cloned https://github.com/michael-denyer/pstack-claude.git @ 356c6e0 (v0.9.102, MIT); all 65 bundled skills passed strict skill-spec validation (0 failures). Full itemized ranking with rubric and dispositions recorded in the session's ranking artifact (scripts/pstack_ranking.md outside the repo; rubric: Frequency/Breadth/Maturity/Autonomy/Portability).
- Collision analysis: 23 of 65 names already exist in the library (prior merge 5258b9fc, pstack top-20 from v0.9.101). 20 byte-identical to upstream v0.9.102 (fast-forward held) -> no action; 3 differ (tdd, teach, unslop) -> repo copies re-verified as the richer lineage and left untouched.
- Top 30 selected; 15 net-new skills added verbatim (tree parity verified vs upstream): figure-it-out (auditable playbook for large/ambiguous work), benchmark-checklist (vet perf measurements), correct (make repeated agent mistakes impossible), why (cited design-rationale discovery, 12 reference files), create-verification-skill (project-local driver/verify skill generator), thermo-nuclear-review + thermo-nuclear-code-quality-review (strict branch audits), show-me-your-work (decision trail for unattended work), recall (reconstruct working context), principle-attack-the-premise, principle-boundary-discipline, principle-explain-the-number, principle-make-operations-idempotent, principle-minimize-reader-load, principle-model-the-domain.
- Excluded from the top 30 (35 unmerged, incl. 6 already-present no-action members ranked below the cut this wave: poteto-mode, deslop, principle-guard-the-context-window, principle-never-block-on-the-human, principle-laziness-protocol, principle-subtract-before-you-add, get-pr-comments): notable exclusions create-formal-verification-skill (TLA+/Kani niche), typescript-best-practices (TS-only breadth), swarm/arena/interrogate/reflect (pstack Agent-harness coupling), setup-pstack/poteto-help (pstack runtime meta).
- Cross-links of added skills resolve: ../poteto-mode/ (present), ../why/ + ../benchmark-checklist/ (added this wave), ../principle-prove-it-works/, ../principle-guard-the-context-window/. One dangling see-also by design: principle-attack-the-premise -> principle-redesign-from-first-principles (excluded, soft pointer).
- Docs regenerated with the original generator rules (281 -> 296 skills, 14212 files): skills-catalog.md (+15 rows), skills-inventory.md + docs/skills-inventory.md (byte-identical copies; Summary Statistics refreshed: 317 top-level folders scanned), README.md counts (4 places) + category tallies 31->34, 36->45, 41->44 + prose entries.
- New per-category counts: 59/18/24/17/34/45/44/33/12/10 = 296. 21 grouping folders remain excluded by design.
Skills refresh 2026-10-23 (garrytan/gstack top-30 merge by general usefulness):
- Source scan: cloned https://github.com/garrytan/gstack.git @ 4a98e407 (v1.91.181.0, MIT). 63 candidate folders with their own SKILL.md -> 62 valid, 1 failed (connect-chrome: symlink to open-gstack-browser, name != folder). Root SKILL.md (repo meta-router, no own subfolder) and test/fixtures/.../{alpha,beta} (fixtures) not candidates. Full itemized ranking with rubric recorded in the session's ranking artifact (scripts/gstack_ranking.md outside the repo; rubric: Breadth x3 / SDLC centrality x2 / Portability x2 / Depth / Agent-leverage, max 50).
- Collision analysis: 1 of 62 names already in the library: retro. Repo's retro (pstack lineage: session retrospective, disable-model-invocation, 679 words) has a different contract than gstack's retro (weekly team retrospective from commit history, v2.0.0, 10.3k words) -> different lineage, repo version kept, no overwrite.
- Top 30 selected; 30 net-new skills added verbatim (tree parity verified vs upstream): spec (five-phase intent -> executable spec), review (pre-landing PR review with specialist checklists), careful + guard (destructive-command guardrails / full safety mode), investigate (root-cause debugging), qa (fix browser/API/CLI/job/worker/webhook bugs), context-save + context-restore (persist/restore working context), ship (tests -> review -> VERSION -> CHANGELOG -> PR), design-review (designer's-eye visual QA + fixes), test-audit (find low-value tests), learn (project learnings), design-consultation (complete design-system proposal), freeze + unfreeze (directory-scoped edit restrictions), document-generate (missing docs from scratch), eval-plan (preregistered evals with spend-gated pilots), diagram (English/mermaid -> excalidraw + SVG), cso (security audit), plan-ceo-review / plan-eng-review / plan-design-review / plan-devex-review (four-lens plan reviews), office-hours (YC office hours), deslop-shared-libs (shared-code extractions), make-pdf (markdown -> publication PDF), devex-review (live DX audit), land-and-deploy (land + deploy workflow), design-shotgun (AI design variants + comparison board), document-release (release docs audit).
- Excluded from the top 30 (32): retro (collision); qa-only + gstack-openclaw-ceo-review / -investigate / -office-hours / -retro (variants superseded by the richer primary: qa, plan-ceo-review, investigate, office-hours, retro); skillify (paper score ~30 but hard-coupled to /scrape + Aside browser infra — replaced by document-release); below-cut: autoplan, benchmark, health, design-html, browse, canary, codex, scrape, ios-qa, ios-design-review, ios-fix, ios-clean, setup-deploy, landing-report, ios-sync, pair-agent, plan-tune, setup-browser-cookies, benchmark-models, setup-gbrain, sync-gbrain, open-gstack-browser, hackernews-frontpage, gstack-upgrade, gstack (capy installer).
- Portability note: top-level gstack skills ship an auto-generated preamble calling ~/.claude/skills/gstack/bin/gstack-skill-start; each explicitly defines degraded mode (script absent -> safe defaults -> proceed with the task), so the methodology remains usable without the gstack runtime. Copies are verbatim; incidental gstack CLI mentions remain.
- Cross-links of added skills resolve: review -> ../qa/ (added this wave). No dangling see-also introduced.
- Docs regenerated with the original generator rules (296 -> 326 skills, 14464 files): skills-catalog.md (+30 rows, Category Summary updated), skills-inventory.md + docs/skills-inventory.md (byte-identical copies; Summary Statistics refreshed: 347 top-level folders scanned), README.md counts (4 places) + category tallies 18->22, 34->37, 45->54, 44->54, 33->36, 10->11 + prose entries for all 30 additions.
- New per-category counts: 59/22/24/17/37/54/54/36/12/11 = 326. 21 grouping folders remain excluded by design.

Skills refresh 2026-10-23 (emilkowalski/skills top-20 merge by general usefulness):
- Source scan: cloned https://github.com/emilkowalski/skills.git @ 2d22863 (MIT, © 2026 Emil Kowalski). 15 candidate folders (flat skills/<name>/SKILL.md) -> 15/15 valid, 0 failed strict skill-spec validation (3 skills carry the spec-legal extra frontmatter key disable-model-invocation). Full itemized ranking with rubric recorded in the session's ranking artifact (scripts/emil_ranking.md outside the repo; rubric: Breadth x3 / SDLC centrality x2 / Portability x2 / Depth / Agent-leverage, max 50 — same structural dimensions as prior waves).
- Selection vs "top 20": only 15 candidates exist, so all 15 were selected by rank; 1 name collision left 14 net-new adds. Collision: prototype — repo's mattpocock-lineage prototype (commit 6dedab7a; broader contract: question-driven LOGIC.md state-model branch + UI.md variant-switcher branch + prototype lifecycle/capture rules) kept; emil's UI-only, explicit-invocation-only variant skipped (no rename — spec requires name == folder name; no cross-lineage content grafts), consistent with prior-wave collision handling (retro kept, tdd/teach/unslop kept).
- 14 net-new skills added verbatim (tree parity verified vs upstream, +21 files): emil-design-eng (design-engineering craft philosophy — taste, polish, animation decisions; wave's top rank 50/50), break-ui (adversarial worst-case-data UI stress testing), animate (build an animation from scratch — purpose, tool, properties, curve, duration, interruption; RECIPES.md), mobile-native (web-app native feel on phones — sticky hover, 100vh, input zoom, safe areas), animation-performance (frame-budget diagnostics — composite-only properties, main-thread avoidance, will-change), review-animations (strict motion review gate; STANDARDS.md; disable-model-invocation), improve-animations (codebase animation audit -> prioritized self-contained plans; AUDIT.md, PLAN-TEMPLATE.md), find-animation-opportunities (restraint-filtered motion opportunity search), apple-design (WWDC fluid-interface principles translated for the web), pick-ui-library (curated frontend dependency picks; disable-model-invocation), write-swift (modern Swift through 6.4 — value types, Swift 6 concurrency, generics, performance, Swift Testing), animation-vocabulary (vague motion description -> exact term reverse-lookup glossary), animate-expo (React Native/Expo motion — Reanimated, Gesture Handler, haptics; RECIPES.md), ask-sonner (author-authored Sonner toast library guide; API.md).
- Category placement follows repo precedent: 10 -> Frontend Development & UI Engineering (prototype, react-native-expo, tailwind-patterns precedent), 3 -> Testing, QA & Performance (animation-performance, break-ui, improve-animations), 1 -> Code Quality, Security & Architecture (review-animations, gstack review precedent).
- Docs regenerated with the original generator rules (326 -> 340 skills, 14485 files): skills-catalog.md (+14 rows, Category Summary updated), skills-inventory.md + docs/skills-inventory.md (byte-identical copies; Summary Statistics refreshed: 361 top-level folders scanned), README.md counts (4 places) + category tallies 59->69, 37->40, 54->55 + prose entries for all 14 additions.
- New per-category counts: 69/22/24/17/40/55/54/36/12/11 = 340. 21 grouping folders remain excluded by design.

Skills enhancement review 2026-11-27 (workspace-skill merge evaluation, zero-overwrite policy):
- Source scan: 241 workspace skill folders (sandbox default library) vs 350 repo folders with SKILL.md -> 237 name matches, 113 repo-only, 4 workspace-only (ASR, LLM, TTS, VLM — uppercase names that violate the lowercase skill-spec; the repo already carries byte-identical lowercase twins asr/llm/tts/vlm, so nothing to add).
- Match classification (evidence: SHA-256 per file + heading/word-level section diffs, scripts/compare_skills.py + scripts/section_diff.py outside the repo): 227/237 SKILL.md byte-identical; 4 skills (image-edit, image-generation, image-search, video-understand) are repo = workspace + an already-added Cross-References section; 6 genuinely divergent (agent-browser, charts, pdf, fullstack-dev, pptx, skill-creator) — in every case the repo copy is the richer or corrected lineage.
- Divergent detail: agent-browser repo is 3.4x larger (0.29.1 full reference vs older condensed variant; the workspace's only uncovered claim, a global --timeout flag, is factually wrong for CLI 0.43.0 — it exists only on webmcp/flow subcommands — so merging it would inject an error); charts repo adds Cross-References + shared best practices, every workspace section is a word-level subset; pdf repo adds Quick Start + creative-brief routing + STSong zero-dependency font fallback, and the workspace variant references cover Templates 05/09/12 that do not exist in its own typesetting/cover.md (stale); fullstack-dev repo adds Cross-References (11 sibling links) + shared Next.js 16 practices; pptx repo fixed the spec-invalid name: ppt -> pptx (bodies byte-identical); skill-creator repo top-level carries the enriched fork (extended description + license + lean-prompt/explain-the-why guidance) — the workspace copy is the byte-identical twin of the older executive-deck-skill-suite bundled variant plus an empty scripts/__init__.py.
- Workspace-only extra files assessed and rejected as junk/empty: astro-7 draft-update-s.zip (230KB scratch), kimi-docx validator .NET binaries (Validator + .pdb), kimi-xlsx 77MB KimiXlsx ELF binary, markdown-to-web scratch pdf+zip, trustskill security_categories/*.txt all 0 bytes, skill-creator-zai/web-frameworks empty scripts/__init__.py. No merge performed anywhere — policy: enhance only, never replace/overwrite; nothing in the workspace library met the bar.
- Duplicates re-validated at HEAD: 27 same-name groups (26 identical — merged in the docs by tools/skills_docs.py; 1 divergent: skill-creator across executive-deck-skill-suite / financial-analysis / top-level, correctly flagged "NAME COLLISION - content differs; do not merge" because the financial-analysis copy is a different, self-consistent docx-era skill whose SKILL.md references its own workflows.md/output-patterns.md/init_skill.py) + 3 near-identical top-level pairs (pdf vs pdf-old-20260806 97.7%, skill-creator vs skill-creator-zai 99.6%, greploop vs greploop-apps 90.3%) all highlighted in the catalog's Duplicating skills section.
- Docs regenerated with the repo generator (tools/skills_docs.py, 2026-11-27): counts unchanged from the 2026-11-27 remediation run (343 valid skills, 92 unique bundled sub-skills from 138 copies, 7 excluded, 22 grouping folders, 10 loose files) — this wave is a no-op for the inventories by design (no skill trees changed); regenerated anyway to confirm determinism and to keep the mirror consistent with the audit at HEAD.

Analysis artifacts relocated 2026-11-27 (workspace -> docs/):
- The workspace-skill enhancement review above referenced its evidence scripts as "outside the repo"; per follow-up request, the three artifacts are now committed under docs/ verbatim (SHA-256 verified against the originals): compare_skills.py (repo-vs-workspace overlap scanner: file-set hashes, SKILL.md identity, sandbox-only/repo-only file classification), section_diff.py (heading- and word-level section comparator for the divergent skills), overlap_report.json (the full machine-readable 2026-11-27 scan result: 350 repo skills / 241 workspace skills / 237 name matches, per-match identical/differing/sandbox-only/repo-only file lists). Paths cited in the review entry map as scripts/compare_skills.py -> docs/compare_skills.py, scripts/section_diff.py -> docs/section_diff.py, scripts/overlap_report.json -> docs/overlap_report.json. No other files touched; inventories unchanged.

Skills enhancement review 2026-12-04 (workspace-skill merge re-evaluation, zero-overwrite policy):
- Re-ran docs/compare_skills.py against the current sandbox default library, which shrank to 18 skills since the 2026-11-27 review (241 -> 18; the scan result is committed as docs/overlap_report_20261204.json): 353 repo folders vs 18 workspace folders -> 14 name matches, 339 repo-only, 4 workspace-only (ASR, LLM, TTS, VLM).
- Match classification (evidence: SHA-256 per file + content diffs): 4/14 SKILL.md byte-identical (docx, skill-finder-cn, task-review, xlsx); 4 skills are repo = workspace + an already-added Cross-References section (image-edit, image-generation, image-search, video-understand); 6 divergent (agent-browser, charts, fullstack-dev, pdf, pptx, skill-creator) — in every case the repo copy is the richer or corrected lineage, re-confirmed against today's files.
- Divergent detail: agent-browser repo is 2.7x larger and the workspace copy carries the spec-invalid `name: Agent Browser`; charts repo keeps the repo-adapted Cross-References (they link repo-only skills such as design/ and visual-design-foundations/) while the workspace body is content-equivalent; fullstack-dev repo uses the canonical init URL (workspace points at a timestamped cache copy); pdf repo adds Quick Start + creative routing + 3 files (incl. typesetting/cover-legacy.md) and its briefs' cover-template numbering matches typesetting/cover.md (Templates 01/03/04/06/07), while the workspace briefs are stale (reference non-existent Template 05 and old 05/09/12 numbering); pptx repo keeps the corrected `name: pptx` (workspace still `name: ppt`); skill-creator repo carries 3 extra reference files and the enriched description, and the workspace's only extra file is an empty scripts/__init__.py.
- Workspace-only ASR/LLM/TTS/VLM re-checked: byte-identical to the repo lowercase twins asr/llm/tts/vlm except the `name:` line, whose uppercase casing violates the skill spec — the repo twins remain the correct versions; nothing to add.
- Verdict: no merges applicable — every repo skill is equal to, a strict superset of, or the corrected lineage over its workspace counterpart; policy remains enhance-only, never replace/overwrite. No skill trees changed in this wave.

Skills remediation 2026-12-04 (github-folder-playlist v2.0.0 -> v2.1.0):
- Applied the v2.1.0 components from skills/github-folder-playlist/docs/improvement_patching_plan.md §4 (validated end-to-end by docs/patching_plan_validation_report.md Parts 1-2) to the shipped skill, together with the validation report's four Part-3 corrective deltas: check #24 scoped to the builder's own placeholder tokens outside baked rows (a legitimate filename containing `{{` no longer false-reds; an unfilled {{ROWS}} still trips it); the trees-prefix eval fixture pinned to >=1 KB sizes with the #27 behaviour documented; {{DATE}} added to the template sub-line so the builder substitution is no longer a no-op; and the `{{` guard extended to --date. SKILL.md tree comment corrected to the actual 219-line template.
- Re-verification executed: live Runbook A on jeremiahwongyip/misc peace/relax4 (fetch 38 files / 433,150,969 B / 4 duplicate-SHA pairs / 0 LFS suspects; build exit 0 with resolved sidecar; verify 30/30 ALL PASS) plus a 33/33 fixture runbook covering determinism, error/empty guards, LFS tri-state (incl. live probes on the reachable raw host), 6/6 mutations, all regression fixtures, the extended guards and JS/Python sort parity on 62 names. Browser matrix still deferred (no browser). Full evidence: docs/patching_plan_validation_report.md Part 4.
- Docs realigned via tools/skills_docs.py (2026-12-04): skills-inventory.md + docs/skills-inventory.md playlist entry updated (Files 15 -> 16, Version 2.0.0 -> 2.1.0) and the curated supersession note refreshed to v2.1.0 in skills/skills-catalog.md + both inventories; README.md supersession mention updated to v2.1.0. Skill count unchanged (346) — this wave bumps an existing skill's version, no adds/removes.

Skills remediation 2026-12-05 (github-folder-playlist v2.1.0 -> v2.1.1):
- Validated docs/v2.1_suggested_patching_plan.md (F15 + LFS fixture + evals delta + runbook) against the shipped builder line-by-line before applying, and by execution after: three defects in the plan's fixture script were found and corrected pre-merge (expected row tags omitted the builder's resolution badge; the L8 'full' case measured the 2 MiB wire body as the blob size so the 132-byte pointer was never a suspect — contradicting the plan's own section-2 table; dead post-loop code). Full evidence: skills/github-folder-playlist/docs/v2.1.1_patching_plan_validation_report.md.
- F15 fixed in scripts/build_player.py: without --lfs-check an LFS suspect was labelled lfs:false (asserted real bytes), producing an exit-0, 30/30-green player whose hrefs return pointer text. Now an unprobed suspect is lfs:null -> tagged LFS? -> exit 3 -> verify #27 red unless --allow-unknown-lfs (which never silences the verifier). Verified by the new offline fixture scripts/fixtures/run_lfs_regression.py: pre-patch L6 KNOWN-GAP reproduced the defect; post-patch all 11 cases (incl. the --slow 12 s timeout case) PASS with 0 refused non-fixture URLs.
- Real-folder verification on jeremiahwongyip/misc peace/relax5 (the user-supplied folder): inventory 31 files / 249,009,326 B / 3 duplicate-SHA pairs / 0 LFS suspects (git-tree + raw-host content-range equivalent of the Contents API — the API itself was rate-limited all session, disclosed in the report); build exit 0; verify 30/30 ALL PASS; page byte-identical to the independent run (21,748 B, SHA-256 7ce78cc7bdb71dbd..., CSP hash koB27...); deterministic rebuild identical; pre-patch vs post-patch builder output byte-identical on the 0-suspect folder; 6/6 mutations caught; JS<->Python sort parity closed by execution (Node 24, 47 names) — a deferral in both prior test-execution runs. Browser matrix and codec still deferred (no browser / no ffprobe).
- evals/evals.json: +8 lfs-* regression cases (12 total) with the lfs-unprobed-suspect case reflecting post-patch behaviour, plus a conventions block fixing must_fail as inclusion semantics (G5) and naming the regression runner; references/platform-facts.md: synthetic-LFS runbook table + numbering_gaps union hint (G4); references/troubleshooting.md: exit-3 row extended to unprobed suspects; SKILL.md bumped to v2.1.1, last-verified 2026-12-05, exit-code wording updated, fixture wired into Phase 5 and section 8.
- M1 re-checked: skills/github-folder-media-player/ was already deleted at 33e5b557 — no action; the supersession remains documented via metadata.supersedes. L1 applied: superseded material (78 KB v2.0 patching plan, alternate-model transcript, two session logs, sample artifact) moved to repo-level docs/skill-audit-archive/github-folder-playlist/ with a docs/README.md marking the kept trail historical; skill docs/ 341 KB -> 148 KB.
- Docs realigned via tools/skills_docs.py (2026-12-05): github-folder-media-player row removed from the catalog + both inventories (stale since its deletion), playlist entry updated (Files 18, Version 2.1.1), curated obsolete note refreshed to 'removed from the library; git history retains it', README.md counts 346 -> 345 in four places and category 10 18 -> 17. 170/170 repo consistency tests pass.

Skills enhancement review 2026-12-05 (workspace-skill merge re-evaluation, zero-overwrite policy):
- Re-ran docs/compare_skills.py against the current sandbox default library (19 skill folders — one more than the 2026-12-04 review): 353 repo folders vs 19 workspace folders -> 14 name matches, 339 repo-only, 5 workspace-only (ASR, LLM, TTS, VLM, site-deploy — site-deploy is new since 2026-12-04).
- Match classification (evidence: SHA-256 per file + section-level heading/word diffs, docs/compare_skills.py + scripts/merge_candidates.py outside the repo): 4/14 SKILL.md byte-identical (docx, skill-finder-cn, task-review, xlsx); 4 skills repo = workspace + the already-added Cross-References section (image-edit, image-generation, image-search, video-understand); 6 divergent (agent-browser, charts, fullstack-dev, pdf, pptx, skill-creator) — in every case the repo copy remains the richer or corrected lineage, re-confirmed against today's files: agent-browser repo is 3.2x the size, covers every workspace option flag (--session/--json/--full/--headed/--cdp all present) while the workspace copy carries the spec-invalid name 'Agent Browser'; charts/pdf have no sandbox-only sections (pdf repo also adds the STSong-Light zero-dependency fallback and 3 repo-only files, and its briefs' cover-template references align with its own typesetting/cover.md); pptx differs from the workspace copy only by the corrected name line (repo 'pptx' vs workspace spec-invalid 'ppt'); skill-creator repo is enriched (extended description, license, lean-prompt/explain-the-why guidance, +3 files) and the workspace's only extra file remains an empty scripts/__init__.py.
- fullstack-dev divergence is new since 2026-12-04: the workspace variant is now a different-purpose skill (ZCode 'Sandbox Preview': preview-panel gateway, port 3000, scripts/preview-check.mjs, publishing via site-deploy) rather than an older copy of the repo's Next.js 16 development skill. Merging it would inject sandbox-only infrastructure guidance plus dangling cross-references (preview-check.mjs, site-deploy — neither in this repo) into a generic skill; treated as a same-name/different-function collision, no merge.
- Workspace-only skills re-checked: ASR/LLM/TTS/VLM bodies remain byte-identical to the repo lowercase twins asr/llm/tts/vlm except the name: line, whose uppercase casing violates the skill spec — the repo twins stay canonical. site-deploy (new) is ZCode-Sites-specific (zcode-site CLI + ZCode Sites cloud runtime, both absent from this repo and its environment) with no counterpart by name or function among repo skills -> no correspondence, nothing to enhance; documented as workspace-only.
- Verdict: no merges applicable — every repo skill is equal to, a strict superset of, or the corrected lineage over its workspace counterpart; policy remains enhance-only, never replace/overwrite. No skill trees changed in this wave; the docs regeneration above reflects the v2.1.1 remediation and the removal of the already-deleted media-player row, not any workspace merge.
