# Agent Environment Notes

> Verified **2026-12-20** on this Windows host. Versions and paths drift — re-verify critical facts with §9 commands if this note is stale.
> Purpose: save the next agent from probing. Covers host/workspace, shells, installed binaries, WSL/wslc, OpenCode harness tools, and skills/config layout.

## 0. Cheat sheet — what to reach for

| Need | Use | Caveat / do not use |
|---|---|---|
| POSIX text/file pipeline (sort, uniq, cut, tr, wc, head, tail, sha256sum, base64, …) | uutils coreutils at `C:\Program Files\coreutils\bin`, via `cmd /c "…"` or full exe path | PowerShell aliases (`ls`, `cat`, `cp`, `mv`, `rm`, `mkdir`, `sort`, `tee`, `diff`, `curl`) and cmd builtins (`echo`, `date`) shadow the exes |
| `sed`, `awk`, `chmod`, `uname`, `id`, `kill`, `timeout`, `rev` | WSL: `wsl -e bash /mnt/c/<path>/script.sh` | Not installed in Windows coreutils |
| Python | `python` (3.13.17), `pip` 26.2.2, `uv` 0.14.0 | No `python3` on Windows (WindowsApps stub). Use `python` |
| Node / JS | `node` v26.15.1, `cmd /c npm.cmd …`, `npx.cmd`, `bun` 1.5.0 | `npm` bare fails (npm.ps1 blocked by execution policy). No pnpm/yarn/deno |
| Linux userspace | `wsl` → Ubuntu-24.04 (WSL2) | Inside WSL: python3 3.12.3, no pip/uv/node |
| Containers | `wslc` 3.0.5.0 (`C:\Program Files\WSL\wslc.exe`) | CLI works; no images pulled, run/build/pull untested |
| Git | `git` 2.56.1.windows.2 | Workspace is NOT a git repo |
| Search files/text | harness `grep`/`glob`/`read`, or `rg` (ripgrep 16.0.0) | |
| Fetch web | harness `webfetch`/`websearch`, or `curl.exe`, `ssh.exe` | PowerShell `curl` is an alias for `Invoke-WebRequest` |
| Scratch files | `C:\Users\jess\AppData\Local\Temp\opencode` | Pre-created and approved |
| OpenCode CLI | Not installed / not on PATH | Configure via files in `~/.config/opencode/` |

## 1. Host, workspace, config

- OS: Windows (`win32`). The `shell` tool runs **Windows PowerShell 5.1** (`powershell.exe`). `cmd /c`, `wsl`, and `wslc` are available from it.
- Home: `C:\Users\jess`. Workspace / cwd: `C:\Users\jess\Documents\Default Project` — **empty** and **not a git repo** at verification.
- Scratch temp: `C:\Users\jess\AppData\Local\Temp\opencode` (pre-created, approved; prefer over generic `/tmp`).
- OpenCode config dir `C:\Users\jess\.config\opencode`:
  - `AGENTS.md` — global instructions (loaded into the system prompt).
  - `agent-env.md` — this file.
  - `service.json` — local service credential; **do not print, echo, or log its contents**.
  - `skills/` — global skills root (§7).
- PowerShell 5.1 encoding quirk: `Get-Content` without `-Encoding UTF8` misreads UTF-8 files (mojibake for `—`, `→`, `…`). Use `Get-Content -Raw -Encoding UTF8`.
- `opencode` CLI is not on PATH; no CLI/SDK access from shell.

## 2. POSIX tools on Windows — uutils coreutils 0.11.0

Location: `C:\Program Files\coreutils\bin` (79 `.exe` files at verification).

**uutils coreutils 0.11.0:** `arch b2sum base32 base64 basename basenc cat cksum comm cp csplit cut date df dirname du echo env expr factor false fmt fold head hostname join link ln ls md5sum mkdir mktemp mv nl nproc numfmt od paste pathchk pr printenv printf ptx pwd readlink realpath rm rmdir seq sha1sum sha224sum sha256sum sha384sum sha512sum shuf sleep sort split stat sum tac tail tee test touch tr true truncate tsort unexpand uniq unlink uptime wc xargs yes`

**Other binaries in the same dir:** `grep 0.2.0`, `find 0.10.0`, `xargs 0.10.0`, `coreutils-manager 2026.9.3`.

**Not in coreutils bin:** `sed`, `awk`, `chmod`, `chown`, `rev`, `uname`, `id`, `whoami`, `kill`, `nice`, `nohup`, `expand`. (`timeout` is absent from bin; `C:\Windows\System32\timeout.exe` is Windows' own, different semantics.) Use WSL for the GNU versions.

**Verified-working sample** (ran with full exe paths / `cmd /c`):
- Pipelines: `seq 1 10 | tac | head -n 3` → `10 9 8`; `sort fruit.txt | uniq -c`; `printf "a,b,c\n" | tr "," "\n" | wc -l`; `printf "hello_world\n" | tr "a-z" "A-Z" | cut -d_ -f2` → `WORLD`; `wc -m` counts UTF-8 chars correctly.
- Files: `mkdir -p`, `cp`, `mv`, `rm`, `touch`, `stat -c "%n %s bytes"`, `realpath`, `mktemp -p . tmp.XXXXXX`, `split -l 2 fruit.txt part_` (creates `part_aa`, `part_ab`, …), `csplit -s -f chunk_ fruit.txt "/cherry/"`, `truncate -s 4`, `dirname`, `basename`.
- Hashes/encoding: `sha256sum`, `md5sum`, `sha1sum`, `b2sum`, `cksum`, `base64` encode and `-d` decode round-trip.
- Misc: `grep -c`, `find . -name "*.txt" | xargs -n1 basename`, `xargs -I{}`; `nl -s:`, `tac`, `paste -d,`, `comm -12`, `join`, `factor 360`, `numfmt --to=si 1500000` → `1.5M`, `shuf -i 1-49 -n 3`, `od -An -tx1 -N4`, `fold -w 4`, `tee`, `date -u +%Y-%m-%dT%H:%M:%SZ`, `printf`, `expr 6 "*" 7` → 42, `true`/`false`/`test -f`, `df -h .`, `du -sh .`, `nproc` → 8, `arch` → `x86_64`, `sleep 1`, `hostname`, `uptime`, `tsort`, `fmt -w 20`, `yes | head -n 2`, `pathchk -p`, `printenv`.

**Quirks (verified):**
- **Shadowing:** PowerShell aliases `ls cat cp mv rm mkdir sort tee diff curl` call cmdlets, not the exes. In `cmd.exe`, `echo` and `date` are builtins (`date +%F` starts cmd's date prompt). **Fix:** call the full path (`& 'C:\Program Files\coreutils\bin\ls.exe'`) or run a `cmd /c` script with the bin dir prepended to PATH. Inside a `.cmd` batch file, `echo` is still cmd's builtin — invoke `printf.exe`/`echo.exe` for escape sequences.
- **Wildcards are not expanded:** neither PowerShell nor cmd globs for native exes, and uutils `ls part_*` errors with `os error 123`. List the directory, or use `find … | xargs …`.
- **`ln -s` fails** with `A required privilege is not held by the client` (needs Developer Mode or admin). Hard links (`link` / `ln`) untested.
- `echo -n` inside cmd prints a literal `-n`; use `printf.exe "hello"` for no-newline output.
- uutils aims for GNU CLI compatibility but is a separate implementation — confirm before relying on obscure flags.

## 3. Windows toolchains and binaries (verified on PATH)

| Tool | Version | Path / notes |
|---|---|---|
| `python` | 3.13.17 | `C:\Users\jess\AppData\Local\Programs\Python\Python313\python.exe`; `py -0p` shows `-V:3.13` |
| `pip` | 26.2.2 | bundled with Python 3.13; `pip list` shows only `pip` installed (no extra packages) |
| `uv` | 0.14.0 | `C:\Users\jess\.local\bin\uv.exe`; `uv python list` works (downloadable CPython 3.15/3.16 available, not installed) |
| `node` | v26.15.1 | `C:\Program Files\nodejs\node.exe`; `node -e` works |
| `npm.cmd` | 11.21.3 | `npm` bare fails: `npm.ps1` blocked by PowerShell execution policy. Use `cmd /c "npm.cmd …"` or `& "C:\Program Files\nodejs\npm.cmd"` |
| `npx.cmd` | — | `C:\Program Files\nodejs\npx.cmd` |
| `bun` | 1.5.0 | `C:\Users\jess\.bun\bin\bun.exe` |
| `git` | 2.56.1.windows.2 | `C:\Program Files\Git\cmd\git.exe` |
| `rg` | 16.0.0 | `C:\Users\jess\.cache\opencode\bin\ripgrep\16.0.0-…\rg.exe` |
| `curl.exe` | 8.22.0 | `C:\Windows\System32\curl.exe`; PowerShell `curl` alias shadows it |
| `tar` | bsdtar 3.8.9 | `C:\Windows\System32\tar.exe` |
| `ssh`, `scp` | OpenSSH | `C:\Windows\System32\OpenSSH\` |
| `winget` | v1.30.320 | `…\WindowsApps\winget.exe` |
| `code` (VS Code CLI) | — | `C:\Users\jess\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd`; present, version probe via cmd failed |
| `wsl`, `wslc`, `bash` | — | see §4–§5; `bash` (WindowsApps shim) enters WSL |

**Not on PATH / missing (verified absent):** `python3` (WindowsApps Store stub — prints "Python was not found"), `pnpm`, `yarn`, `deno`, `tsc`, `gh`, `wget`, `zip`, `unzip`, `7z`, `ffmpeg`, `docker`, `podman`, `make`, `cmake`, `gcc`, `g++`, `clang`, `rustc`, `cargo`, `go`, `java`, `javac`, `dotnet`, `sqlite3`, `psql`, `mysql`, `jq`, `yq`, `fd`, `fzf`, `openssl`, `choco`, `scoop`, `pwsh`, `opencode`. (May exist outside PATH; not verified.)

> Note: `AGENTS.md` prefers `pnpm` for Node and `uv` for Python. `pnpm` is not installed here — use `npm.cmd` or `bun`; `uv` is available.

## 4. WSL — Ubuntu 24.04.5 LTS (WSL2)

- Command: `wsl` (`C:\Windows\system32\wsl.exe`). Default distro **Ubuntu-24.04**, default version **2**. WSL1 is not supported on this machine. Distro is `Stopped` until used (starts on demand).
- `wsl -l -q` → `Ubuntu-24.04`. `wsl -e bash ...` or Windows `bash -c ...` enters WSL (Linux 6.18.58.1-microsoft-standard-WSL2 x86_64).
- **Inside the distro:**
  - user `jess`, home `/home/jess`; cwd mirrors the Windows cwd as `/mnt/c/Users/jess/Documents/Default Project`.
  - GNU coreutils **9.4** (`ls`, etc.), `sed`, `awk`, `grep`, `xargs` available.
  - `python3` **3.12.3** (`/usr/bin/python3`). **No `pip`, `pip3`, `uv`, or `node`** installed in the distro.
  - `npm`/`npx` resolve to `/mnt/c/Program Files/nodejs/*` (Windows shims) via interop.
  - Windows binaries reachable under `/mnt/c`: `python.exe` → 3.13.17, `node.exe` → v26.15.1, coreutils `ls.exe` → uutils 0.11.0, `wslc.exe`.
- **Invocation tip:** set `$env:WSL_UTF8='1'` before calling `wsl` so output isn't garbled UTF-16 in PowerShell. Inline `wsl -e bash -lc '…'` quoting gets mangled from PowerShell — write a script to the Windows temp dir and run `wsl -e bash /mnt/c/Users/jess/AppData/Local/Temp/opencode/<script>.sh` (use LF line endings).
- Use WSL when you need GNU-only tools (`sed`, `awk`, `chmod`, `uname`) or real Linux paths. Do **not** use it for Python 3.13/pip/uv/node — use the Windows toolchains (or `/mnt/c/...` exes).

## 5. wslc — WSL containers CLI

- Path `C:\Program Files\WSL\wslc.exe` (also visible from WSL at `/mnt/c/Program Files/WSL/wslc.exe`). Version **3.0.5.0**.
- `wslc info` works: client WSL 3.0.5.0, kernel 6.18.58.1-1, Direct3D 1.611.1, Windows 10.0.26300.9974, server session manager 3.0.5, 0 sessions.
- `wslc list` and `wslc images` → both empty (no containers, no images).
- Subcommands (from `--help`): `container`, `image`, `network`, `registry`, `settings`, `system`, `volume`, `attach`, `build`, `cp`, `create`, `exec`, `events`, `export`, `images`, `import`, `info`, `inspect`, `kill`, `list`, `…` (run/pull-style commands exist; not exercised).
- `wslc info` reports settings file `C:\Users\jess\AppData\Local\wslc\settings.yaml`, but that file did not exist at verification (dir contains only `sessions`) — treat as created on demand.
- **Untested:** pulling an image or running a container.

## 6. OpenCode harness tools

Direct tools exposed in this session (use directly, not via `execute`):

| Tool | Purpose / key limits |
|---|---|
| `read` | File or non-recursive dir listing, numbered lines. Max 2,000 lines / 50 KiB per page; lines capped at 2,000 chars. PNG/JPEG/GIF/WebP/PDF up to 20 MiB passed to model. |
| `write` | Create/overwrite text file; auto-creates parent dirs. |
| `edit` | Exact-text replacement; `oldString` must match once unless `replaceAll`. |
| `shell` | Run host shell (PowerShell 5.1 here). Optional `timeout` (ms, default 120,000, max 600,000) and `background: true`. |
| `glob` | Path patterns (`**/*.ts`), default limit 100, 30 s. |
| `grep` | Regex/literal content search; default limit 100 lines, 30 s. |
| `webfetch` | Fetch HTTP(S) URL as markdown/text/html; timeout ≤120 s; no binary. |
| `websearch` | Web search via selected integration. |
| `question` | Multiple-choice question to user with free-form fallback. |
| `subagent` | Child session (always background; nesting depth 1). |
| `skill` | Load one skill's instructions by exact path-derived ID. |
| `execute` | **Code Mode** JS runtime. Has `tools`, `search`, `fetch`, `sessionID`; no filesystem, imports, or timers. Call catalog tools as `await tools.<name>({...})` / `await tools.<namespace>.<tool>({...})`. |

Inside `execute` (Code Mode catalog, this session):
- Tools: `generate_image`, `generate_video`, `classify`.
- Namespaces: `automation` (scheduled/recurring jobs), `browser` (desktop-app browser tabs/snapshots), `opencode` (`session.create`/`move`, `worktree_create`/`list`/`remove`), `rune` (UI tools for sessions in OpenCode desktop).
- `search({ query })` looks up catalog tool signatures.

Conditional / not present here:
- `patch` (multi-file patch) is only exposed for supported GPT models; otherwise use `edit` + `write`.
- MCP servers, plugins, and skills extend the tool catalog; MCP tools live under their server namespace and are reachable through `execute` unless `codemode: false`.
- The exact exposed set can vary by model/provider/config. Reference: <https://opencode.ai/docs/tools/>.

## 7. Skills and config layout

- Global skills root: `C:\Users\jess\.config\opencode\skills` — the **only** skills source present. Compat dirs verified absent: `~/.claude/skills`, `~/.agents/skills`, project `.opencode/skills`, `.claude/skills`.
- Tree shape: 376 top-level dirs; **354** have a top-level `SKILL.md` (registered folder skills); **22** are grouping dirs with no top-level `SKILL.md`; **621** `SKILL.md` files recursively. A nested `SKILL.md` inside another skill's folder belongs to that skill and is **not** a separate skill.
- Root-level `*.md` files (5): `skill-creator-selector.md` is a valid flat skill (has `name`/`description` frontmatter). `agents-skill.md`, `bundled_skills_selection_for_modern_web_project.md`, `droid-skills-list.md`, and `skills-catalog.md` have no frontmatter — OpenCode registers them as IDs but they lack `description`, so they are never advertised or loaded as skills.
- **`skills-catalog.md`** — generated index (658 lines, ~195 KB; regenerated 2026-12-08 by `tools/skills_docs.py` from `tools/skills_audit.py`). Lists 346 valid skills in 10 categories + 92 bundled sub-skills, plus validation/exclusion sections. It can lag disk: currently missing `hostinger-vps-deployment` and 7 folders excluded by stricter Agent Skills/Claude platform rules (`claude-design`, `claude-md`, `git-guardrails-claude-code` — reserved word `claude` in name; `hono`, `rust-web`, `vue-3-nuxt` — XML tag in description; `evidence-driven-testing` — bad `compatibility`). OpenCode itself still registers those 7.
- Skill IDs are path-derived and case-sensitive; frontmatter `name` is only the display label. Discovery precedence: built-in → `.claude/skills` → `.agents/skills` → `~/.config/opencode/skills` → project `.opencode/skills` → config `skills[]`. Docs: <https://opencode.ai/docs/skills>.
- To find a skill: scan `skills-catalog.md` (may lag), or `Get-ChildItem ~/.config/opencode/skills -Recurse -Filter SKILL.md`; then load with the `skill` tool using the exact path-derived ID (e.g. `skill-creator-selector`, `agent-browser`).

## 8. Common wrong assumptions to avoid

- `python3` exists and works → **no** (Store stub); use `python`.
- `npm install …` works → **no**; use `npm.cmd` (or `bun`).
- `pnpm`/`yarn` installed → **no**.
- `sed`/`awk` available on Windows host → **no**; use WSL or Python/Node/rg.
- `ls`, `cat`, `sort`, … in PowerShell are coreutils → **no**, aliases; use full exe paths or `cmd /c`.
- Wildcards work for native exes → **no** (`ls *.txt` fails; pipe from `find`).
- `curl` is curl → **no** in PowerShell (Invoke-WebRequest alias); use `curl.exe` or `webfetch`.
- Workspace is a git repo → **no** (empty dir, no `.git`).
- WSL has modern Python/Node → **no** (python3 3.12.3; no pip/uv/node inside; Windows exes reachable at `/mnt/c`).
- `wslc` has images ready → **no** (empty list).
- Reading files with `Get-Content` shows correct UTF-8 → use `-Encoding UTF8`.
- `service.json` is safe to cat → **no**, contains a secret.

## 9. Quick re-verification commands (PowerShell)

```powershell
# toolchain versions
python --version; pip --version; uv --version; node --version
cmd /c "npm.cmd --version"; git --version; bun --version; rg --version | Select-Object -First 1
& 'C:\Program Files\coreutils\bin\ls.exe' --version | Select-Object -First 1
& 'C:\Program Files\WSL\wslc.exe' --version

# environment
Get-Location; Test-Path .git; (Get-ChildItem -Force | Measure-Object).Count
Get-Command opencode -ErrorAction SilentlyContinue

# WSL (UTF-8 output)
$env:WSL_UTF8='1'; wsl -l -v

# skill tree counts
$s = "$env:USERPROFILE\.config\opencode\skills"
(Get-ChildItem $s -Filter SKILL.md -File -Recurse).Count
(Get-ChildItem $s -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'SKILL.md') }).Count
```

Full probe sample for coreutils (working pattern):

```powershell
cmd /c 'set "PATH=C:\Program Files\coreutils\bin;%PATH%" & printf "b\na\nc\na\n" | sort | uniq -c'
```
