# Agent Environment Notes — Git Bash (pi `bash` tool)

> Verified **2026-12-20** on this Windows host, inside the pi harness `bash` tool.
> Companion to `~/.config/opencode/agent-env.md`, which describes the **PowerShell 5.1** environment — most of its caveats **do not apply here**.
> Versions and paths drift — re-verify critical facts with §7 commands if this note is stale.
> Purpose: save the next agent from probing. Covers shell identity, path mappings, POSIX toolchain, Windows toolchains, quirks, and inverted assumptions.

## 0. Cheat sheet — what to reach for

| Need | Use | Caveat / do not use |
|---|---|---|
| POSIX text/file pipeline (sort, uniq, cut, tr, wc, head, tail, sha256sum, base64, tee, diff, …) | Directly — GNU coreutils 9.0 at `/usr/bin` | No PowerShell alias shadowing here; `ls`, `sort`, `tee` ARE the GNU tools |
| `sed`, `awk` | Directly — `/usr/bin/sed`, `/usr/bin/awk` | No WSL round-trip needed |
| `chmod`, `timeout`, `id`, `uname`, `kill` | Directly — verified working | `chmod` is mostly cosmetic on NTFS (succeeds, no real ACL change) |
| Python | `python` (3.13.17), `pip` 26.2.2, `uv` 0.14.0 | No `python3` (WindowsApps stub); use `python` |
| Node / JS | `node` v26.15.1, bare `npm` 11.21.3 works | The PowerShell `npm.ps1` execution-policy issue does not apply in bash |
| Git | `git` 2.56.1.windows.2 at `/ucrt64/bin/git` | |
| Search files/text | `rg` (ripgrep) at `/c/Users/jess/.pi/agent/bin/rg`, `grep`, `find` | `grep` is GNU; no alias traps |
| Path translation | `cygpath -w` / `cygpath -u` | `/c/...` ↔ `C:\...` |
| Scratch files | `/tmp` (maps to `C:/Users/jess/AppData/Local/Temp`) | Regular Windows temp; cleaned by OS, don't rely on persistence |
| Interactive Windows console tools | `winpty <command>` | Plain invocation may hang or garble TTY output |
| Missing tools | `rev`, `make`, `gcc`, `jq`, `pnpm`, `yarn`, `python3`, `wget`, `docker`, `gh` | See §5; use WSL or Python/Node equivalents |

## 1. Shell identity — this is real bash, not PowerShell

- Harness `bash` tool runs **`/usr/bin/bash.exe`** — GNU bash **5.3.20(1)-release** (x86_64-pc-cygwin runtime). `$SHELL` → `/usr/bin/bash.exe`.
- `uname -a` → `MINGW64_NT-10.0-26300 ... 3.6.12-d25c02bd ... Msys` — this is **Git for Windows' MSYS2 environment** (Git install root: `C:\Program Files\Git\`, via `cygpath -w /`).
- PowerShell syntax fails here (`$PSVersionTable` → bash syntax error). To run PowerShell for Windows-native tasks: `powershell -Command "..."`.
- User `jess` (uid 197611), `HOME=/c/Users/jess`. Session cwd at verification: `C:/Users/jess/.pi/agent`.
- WSL still reachable via `wsl -e bash /mnt/c/<path>/script.sh` for a real Linux userspace, but is rarely needed here.

## 2. Path mappings

- Windows drives mount at `/c/`, `/d/`, … (`ls /c/` works).
- `/tmp` → `C:/Users/jess/AppData/Local/Temp` (verified via `pwd -W`).
- `cygpath` available at `/usr/bin/cygpath` for Windows ↔ POSIX conversion; `pwd -W` prints the Windows form of a POSIX cwd.
- Most Windows exes accept both `C:\...` and `C:/...` forms; in bash prefer `/c/...` POSIX form to avoid backslash-escape bugs in double quotes.

## 3. POSIX toolchain (verified working)

GNU coreutils **9.0** (`ls --version`), bundled with Git for Windows, at `/usr/bin`:

`ls cat cp mv rm mkdir sort uniq cut tr tee head tail diff wc sha256sum base64 date xargs find grep sed awk chmod id uname whoami sleep seq` — all tested and working, with normal bash behavior:

- **Pipelines & redirection** — `|`, `>`, `>>`, heredocs, `tee`, `tr`, `printf`: verified.
- **Wildcards expand** (bash globbing) — `echo /tmp/pi-test/*.txt` listed files correctly. The PowerShell-env caveat "no `ls part_*`" is void here.
- **`sed` / `awk`** — verified (`sed 's/hello/goodbye/'`, `awk '{print NR": "$0}'`).
- **`timeout`** — GNU semantics verified (`timeout 2 sleep 5` → exit code 124).
- **`grep`, `find`, `sha256sum`, `sort`, `uniq -c`** — verified.
- **`ln -s`** — succeeds, but **without Windows Developer Mode/admin it silently creates a copy, not a true symlink** (verified: target was a 22-byte regular file). If symlinks matter, verify with `ls -l` or use `cygwin` native symlinks via `MSYS=winsymlinks:nativestrict`.
- **`chmod`** — exits 0 but is largely cosmetic on NTFS; don't rely on it for permissions.

**Genuinely missing (verified absent):** `rev`. Also not found: `make`, `gcc`, `jq` — use WSL or Python/Node replacements.

## 4. Windows toolchains on PATH (verified in this shell)

| Tool | Version | Path / notes |
|---|---|---|
| `python` | 3.13.17 | `C:/Users/jess/AppData/Local/Programs/Python/Python313/python` |
| `pip` | 26.2.2 | same install's `Scripts/` |
| `uv` | 0.14.0 | `C:/Users/jess/.local/bin/uv` |
| `node` | v26.15.1 | `C:/Program Files/nodejs/node` |
| `npm` | 11.21.3 | bare `npm` works in bash (sh shim) — no `npm.cmd` workaround needed |
| `git` | 2.56.1.windows.2 | `/ucrt64/bin/git` |
| `curl` | present | `/ucrt64/bin/curl` — and `curl` is real curl here, not an `Invoke-WebRequest` alias |
| `ssh` | present | `/usr/bin/ssh` |
| `tar` | present | `/usr/bin/tar` |
| `rg` | present | `/c/Users/jess/.pi/agent/bin/rg` (harness-provided) |
| `winpty` | present | `/usr/bin/winpty` |
| `cygpath` | present | `/usr/bin/cygpath` |

- `bun` 1.5.0 exists per the PowerShell inventory (`~/.bun/bin/bun.exe`) but was **not verified on this shell's PATH** — call by full path or add to PATH if needed. *(Assumed, not verified here.)*
- `pnpm`/`yarn` not installed — AGENTS.md §6 prefers `pnpm` for Node; use `npm` or `bun` instead and note the deviation.

## 5. Quirks vs the PowerShell environment (agent-env.md)

- No cmd/PowerShell alias shadowing — `ls`, `cat`, `sort`, `tee`, `diff`, `curl` are the real tools.
- No `Get-Content` UTF-8 mojibake issue — bash reads UTF-8 files natively; but be alert for **CRLF line endings** in Windows-created scripts (heredocs and `.sh` files should be LF — a "syntax error near unexpected token" often means CRLF).
- Windows console programs that detect a TTY can misbehave under MSYS pipes — use `winpty` when a tool hangs or prints nothing (e.g., `winpty node`).
- `wsl`, `wslc`, `powershell`, `cmd /c` are all invocable from bash when genuinely needed (Linux userspace, containers, registry/services/COM).
- `/dev/null`, process substitution `<(cmd)`, and `&>` work as expected.

## 6. Common wrong assumptions — inverted from the PowerShell doc

- "`sed`/`awk` need WSL" → **no**, native at `/usr/bin`.
- "Wildcards aren't expanded" → **they are** (bash globbing).
- "`npm` must be `npm.cmd`" → **no**, bare `npm` works.
- "`curl` is an Invoke-WebRequest alias" → **no**, real curl.
- "`ln -s` fails with a privilege error" → **worse in a way**: it silently copies. Check `ls -l` if symlinks matter.
- "Get-Content needs `-Encoding UTF8`" → not applicable; bash handles UTF-8, watch CRLF instead.
- "`rev`, `make`, `gcc`, `jq` exist" → **no** (rev verified missing; others not on PATH).
- `python3` → still a Store stub; use `python` (same as PowerShell env).

## 7. Quick re-verification commands (bash)

```bash
# shell identity
echo $SHELL; uname -a; bash --version | head -1; cygpath -w /

# toolchain versions
ls --version | head -1; git --version; python --version; pip --version
node --version; npm --version; uv --version

# availability probe
for t in sed awk chmod timeout ln grep find xargs sha256sum rev make gcc jq bun; do
  printf "%-10s" "$t"; command -v "$t" >/dev/null 2>&1 && echo "OK  $(command -v $t)" || echo "MISSING"
done

# path mappings
cd /tmp && pwd -W; ls /c/ >/dev/null && echo "/c/ mapping OK"
```
