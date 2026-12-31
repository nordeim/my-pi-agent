I'll run this as a full six-phase job: **analyze → plan → validate (research) → implement → verify (execute) → deliver**. Starting with the analysis and research plan, then executing extensive searches.

## Phase 1–2: Analysis & Research Plan

**Intent extracted from the source text:** an unprivileged, root-free, cron-free, systemd-free recipe to launch and *keep alive* a background bash/Python "monitoring job" that survives terminal/session disconnect — specifically inside hostile-to-daemons environments (agent sandboxes like Qwen.ai/Z.ai, CloudLinux/CageFS shared hosting like Hostinger's cheap tiers), with honest caveats about reapers, limits, and reboots.

**Research question matrix:**

| # | Question | Method |
|---|----------|--------|
| Q1 | Exact Anthropic Agent Skills / SKILL.md spec (frontmatter fields, limits, structure) | Web + primary docs |
| Q2 | Precise `setsid`/`nohup` semantics incl. edge cases (pgroup-leader failure, SIGHUP paths, stdin, buffering) | man pages + **live experiments** |
| Q3 | `KillUserProcesses` real defaults per distro; linger as no-root upgrade | docs + sources |
| Q4 | CloudLinux LVE/CageFS + Hostinger policy on long-running user processes | vendor docs |
| Q5 | Qwen.ai / Z.ai sandbox lifecycle & reaping behavior | public docs; label unverifiable gaps |
| Q6 | Robust supervision without cron/systemd: flock, pidfiles, backoff, graceful stop, log capping | best practices + **live experiments** |

## Phase 3: Research execution
Round 1 complete — I have the spec sources and core man pages located. Now extracting the authoritative spec text and man pages, plus a second search round on hosting policy and supervision details.
The code sandbox errored on that batch — I'll retry with smaller, defensive steps, and pull the key Hostinger policy page found in the last search.
# Deep-Dive Research → Spec-Compliant Skill: `keeping-background-services-alive`

## 1 · Research plan (executed)

| Phase | Questions investigated | Method |
|---|---|---|
| Analyze | Intent of source text: unprivileged, sudo/cron-less persistence of a "monitoring job" across terminal close, logout, sandbox reaping, reboots | Decomposed every claim into a testable assertion |
| Plan | (a) Anthropic Agent Skills spec constraints; (b) `setsid`/`nohup`/bash signal semantics; (c) logind `KillUserProcesses`; (d) CloudLinux/CageFS/LVE + Hostinger policy; (e) Qwen.ai/Z.ai/E2B-class sandbox lifecycles; (f) supervision without cron/systemd (flock, pidfiles, zombies, backoff) | 3 search rounds (~20 queries) + targeted extraction of primary sources (spec, man pages, vendor docs) |
| Validate | Which claims hold in a *real* constrained sandbox? | Executed 10+ live experiments in this code sandbox (itself a Debian container, PID 1 = `python3`, no cron/systemd — the exact target class) |
| Implement | Skill package: `SKILL.md` + hardened supervisor + environment probe + evidence reference | Wrote files; fixed 2 real bugs found by regression tests |
| Verify | Spec lint (PyYAML + constraint checks), `bash -n`, functional suite T1–T10 | All checks pass; ledger below |
| Deliver | Files inline + install instructions + verification ledger + deferred debt | This message (no repo/SSH wrapper exists in this environment, so no commits) |

## 2 · Findings that shaped the skill (and correct the source text)

**Spec.** `name` ≤64 chars, lowercase/digits/hyphens, no edge/double hyphens, must equal the directory name; `description` ≤1024 chars covering *what + when*; optional `license`, `compatibility` (≤500), `metadata` (string map), experimental `allowed-tools`; body <500 lines with progressive disclosure into `scripts/`/`references/`, one level deep [[2]]. Anthropic's own skill-creator says descriptions should be "pushy" because Claude under-triggers skills, and all "when to use" info belongs in the description [[11]].

**Mechanics — confirmed.** POSIX `nohup` sets SIGHUP to ignored and recommends explicit `</dev/null` for stdin portability [[39]]; GNU `nohup` additionally redirects tty-stdin to an *unreadable* fd and creates `nohup.out` 0600 ([coreutils manual](https://www.gnu.org/software/coreutils/manual/html_node/nohup-invocation.html)). Interactive bash resends SIGHUP to its job table when it receives SIGHUP — so `nohup` is **not** redundant alongside `setsid` [[117]]; `huponexit` (default off) covers normal exits [[116]].

**Mechanics — corrections to the source text (all Verified live here):**
1. **`$!` is not always the daemon PID.** util-linux `setsid` ≥2.32 *forks* when already a process-group leader — which it is under interactive job control — so `$!` is the short-lived parent, not the daemon [[31]][[216]]. Verified under a real PTY: `$!`=51 exited; daemon was PID 53 with its own SID.
2. **`KillUserProcesses` upstream default is `yes`, not `no`** (systemd 230+) [[53]]; Debian ships a patched default of `no` [[212]] and Arch builds `--without-kill-user-processes` [[211]] — the source text is right about Ubuntu but not universal. When `yes`, logind kills the session **cgroup**, which `setsid` cannot escape and `nohup` cannot block; rootless escapes are `systemd-run --user --scope` and self-linger (polkit `set-self-linger` defaults yes) [[176]].
3. **`nohup` ignores only SIGHUP.** SIGTERM killed the detached daemon in-test; host reapers/OOM use TERM/KILL.
4. **Zombies lie to liveness checks.** `kill -0` and `/proc/PID` succeed for zombies; this sandbox's PID 1 (`python3`) never reaps orphans [[133]] — observed 12 accumulated zombies. Status logic must treat `Z*` as dead.
5. **Missing `exec` leaks orphans on stop** — regression test caught TERM killing the wrapper bash while the Python payload kept running; fixed with `exec` + process-group sweep.
6. **Sandbox filesystems reset between tool calls** — observed twice during this very session; the skill's idempotent "ensure" pattern is the only reliable strategy.

**Environments.** E2B-class sandboxes: background commands survive disconnect, but command timeout defaults 60s and sandbox timeout 5 min with destructive `kill` default [[123]][[129]]; OpenAI-style interpreters expire ~20 min idle [[82]]; Together sessions last 60 min [[84]]; Qwen-Agent's interpreter is an isolated Docker container [[182]]. **Qwen.ai/Z.ai internal lifetimes are undocumented → labeled Assumed.** Hostinger official: Web/Cloud plans get dashboard cron only, direct crontab is VPS-only, and the panel can stop all running processes [[233]]; hPanel cron supports every-minute schedules [[98]]; Hostinger sells both CloudLinux VPS [[151]] and KVM Ubuntu/Debian VPS [[165]]. LVE memory caps kill processes inside the LVE [[66]]; cPanel-style hosts may run a Background Process Killer [[188]]. `flock` locks auto-release on death (even SIGKILL) — no stale-lock problem [[150]].

## 3 · The skill package (all files verified; hashes at end)

```text
keeping-background-services-alive/
├── SKILL.md                    # 185 lines, spec-linted
├── scripts/
│   ├── bgdaemon.sh             # supervisor: start|stop|status|restart|logs|list
│   └── probe-env.sh            # environment fingerprint + persistence verdict
└── references/
    └── environments.md         # per-environment evidence, sources, upgrade paths
```

### `SKILL.md`

````markdown
---
name: keeping-background-services-alive
description: "Keep servers, workers, bots, and monitoring jobs running in the background as an unprivileged user with setsid + nohup + bash -c, without sudo, cron, or systemd. Use whenever a process must survive terminal/SSH disconnects or persist between agent tool calls in constrained environments: AI coding sandboxes (Qwen.ai, Z.ai, code interpreters, E2B-like containers), cheap shared/CloudLinux/CageFS hosting such as Hostinger web/cloud plans, or unprivileged VPS accounts. Covers environment probing, hardened launch one-liners, single-instance flock locking, pidfiles with PID-reuse guards, crash-restart supervision with backoff, heartbeats, log capping, graceful stop, and honest persistence limits (logout killers, LVE/cgroup reapers, sandbox timeouts, reboots)."
compatibility: "Linux with bash, util-linux setsid and flock, coreutils nohup, procps ps. No root, cron, or systemd required. BusyBox variants may lack setsid --fork and fractional sleep."
metadata:
  version: "1.0.0"
---

# Keeping Background Services Alive

Launch, verify, monitor, and cleanly stop persistent background processes ("monitoring
jobs", workers, bots, pollers) as an unprivileged user, using `setsid` + `nohup` +
`bash -c`. Built for constrained environments: AI agent sandboxes, CloudLinux/CageFS
shared hosting, and unprivileged VPS accounts. Never claims "runs forever".

## Persistence reality (read first)

| Threat | Survives? | Why / mitigation |
|---|---|---|
| Terminal or SSH close (kernel SIGHUP) | Yes | `setsid`: new session, no controlling terminal; `nohup`: SIGHUP ignored |
| Shell exit / HUP resend to its job table | Yes | `nohup`'s ignored SIGHUP is inherited across exec; optionally `disown` too |
| Logout with logind `KillUserProcesses=yes` | **No** | logind kills the session's cgroup (scope), regardless of session ID. Use `systemd-run --user --scope` or `loginctl enable-linger` (see references/environments.md) |
| SIGTERM/SIGKILL from host reaper, LVE cap, cgroup OOM | **No** | Nothing in userspace blocks SIGKILL. Shrink footprint; respect host policy |
| Sandbox idle timeout / session teardown | **No** | Relaunch idempotently each session; keep durable state outside the sandbox |
| Machine reboot | **No** | Needs a boot hook (user cron `@reboot`, systemd user unit + linger, panel scheduler) |

State which rows apply to the current environment, and verify empirically before
claiming success. Label claims: Verified (observed), Reasoned (from docs), Assumed.

## Workflow

1. **Probe** the environment: `bash scripts/probe-env.sh`
2. **Launch** with the managed runner (Option A) or the hardened one-liner (Option B)
3. **Verify** detachment and liveness (mandatory, see below)
4. **Monitor**: status / logs / heartbeat; re-`start` at the top of every agent session
5. **Stop** cleanly when done; leave no orphans
6. **Report** what was verified, what is assumed, and which threats remain

## Option A - managed service (recommended)

`scripts/bgdaemon.sh` is a self-contained bash supervisor. It provides:

- single instance via `flock -n` (kernel releases the lock on death - no stale locks)
- pidfile written by the supervisor itself, validated against `/proc/PID/cmdline`
  (PID-reuse guard) before any signal is sent
- crash-restart with exponential backoff 1s -> 60s (reset after a >=60s stable run)
- heartbeat file updated every poll; log capping via copytruncate (5 MiB, 1 backup)
- graceful stop: TERM -> wait -> KILL of the whole process group + orphan sweep
- private state: `umask 077`, dirs 0700, files 0600, under
  `${BGDAEMON_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/bgdaemon}/NAME/`

```bash
bash scripts/bgdaemon.sh start monitor python3 -u "$HOME/app/monitor.py"
bash scripts/bgdaemon.sh status monitor        # exit 0=running 1=stopped 2=stale
bash scripts/bgdaemon.sh logs monitor 100
bash scripts/bgdaemon.sh restart monitor       # reuse stored command
bash scripts/bgdaemon.sh stop monitor
bash scripts/bgdaemon.sh list
```

Shell-string payloads (venv, chains) - keep `exec` on the final command so signals
reach the real worker, not a wrapper shell:

```bash
bash scripts/bgdaemon.sh start worker bash -c 'source "$HOME/venv/bin/activate" && exec python3 -u "$HOME/app/worker.py"'
```

Tunables (environment variables): `BGDAEMON_HOME` (state root), `BGDAEMON_POLL`
(heartbeat poll, default 5s), `BGDAEMON_MAX_LOG` (bytes, default 5242880),
`BGDAEMON_STOP_TIMEOUT` (TERM->KILL escalation, default 10s).

`start` is idempotent ("ensure"): if the service is running it prints
`already-running` and exits 0. This is the safe call to repeat every session.

## Option B - raw one-liner (no scripts available)

```bash
setsid nohup bash -c 'exec python3 -u "$HOME/app/worker.py"' >>"$HOME/app/worker.log" 2>&1 </dev/null &
```

| Piece | Purpose |
|---|---|
| `setsid` | New session + process group; detaches controlling terminal so terminal-close SIGHUP never reaches the process |
| `nohup` | Sets SIGHUP to ignored (inherited by children); covers the shell resending HUP to its job table |
| `bash -c` with `exec` | Wraps the whole chain; `exec` replaces the wrapper so signals hit the payload directly |
| `>>log 2>&1` | Append stdout, then point stderr at the same file. Order matters: `2>&1 >>log` is wrong |
| `</dev/null` | Detach stdin; prevents tty reads (SIGTTIN stops) and lingering session holds |
| `&` | Return the prompt immediately |

Verified pitfalls (do not skip):

- **`$!` is not always the daemon PID.** util-linux `setsid` (>= 2.32) forks when it
  is already a process-group leader - which it is under interactive job control
  (`cmd &` from a login shell). Then `$!` is the short-lived parent. From
  non-interactive shells (scripts, agent tool calls) it execs in place and `$!` is
  correct. Option A always launches from a non-interactive shell and has the
  supervisor write its own pidfile, so it is immune.
- **Zombies are not alive.** `kill -0 PID` and `/proc/PID` existence both succeed for
  zombies. Check `ps -o stat= -p PID` and treat `Z*` as dead. Containers whose PID 1
  is not a reaper (e.g., a python/node entrypoint) accumulate zombies for orphaned
  processes; they are inert but count against process limits (LVE NPROC).
- **`nohup` ignores only SIGHUP.** SIGTERM/SIGKILL from reapers, OOM killers, and
  `logind` still terminate the process. Detachment is not protection.
- **Without `exec`, stopping leaks orphans**: TERM kills the wrapper bash while the
  payload keeps running, reparented to PID 1. Always `exec` the final command.
- **Buffered logs look like failure.** Use `python3 -u` (or `PYTHONUNBUFFERED=1`).

## Verify (mandatory before claiming success)

```bash
bash scripts/bgdaemon.sh status NAME
ps -o pid,ppid,sid,pgid,tty,stat,etime,args -p PID
```

Expect all of: `SID == PID`, `PGID == PID`, `TT = ?` (no controlling terminal),
`STAT` starts with `S` (never `Z`), `PPID = 1` after the launcher exits,
`heartbeat_age` <= ~2x poll, and the service log growing. For Option B, locate the
daemon with `ps`/`pgrep -f` on a unique marker and check the same fields.

## Monitoring across agent sessions

Sandboxes may be recycled between tool calls or sessions (filesystem included).
At the start of each session: run `start` (idempotent) then `status`. If state is
gone, recreate it; treat the sandbox as ephemeral compute. Push durable outputs
somewhere that outlives the sandbox (artifact/download storage, remote endpoint).
A stale heartbeat (> 2x poll) means the supervisor or payload died - read
`supervisor.log` in the service directory before restarting.

## Stop cleanly

`bash scripts/bgdaemon.sh stop NAME` sets a stop flag, sends TERM to the supervisor
(which TERMs and reaps the payload), then escalates to KILL of the entire process
group after `BGDAEMON_STOP_TIMEOUT`, and sweeps any orphaned grandchildren that
still carry the group ID. Never use broad `pkill -f` patterns: they match the
calling shell itself and unrelated processes. The PID-reuse guard refuses to signal
a PID whose `/proc/PID/cmdline` is no longer this service's supervisor.

## Environment matrix (summary)

| Environment | Disconnect | Session end / idle | Reboot | Strategy |
|---|---|---|---|---|
| Agent sandbox (Qwen.ai, Z.ai, E2B-like) | Yes, while sandbox lives | **No** - timeouts/reapers; FS may reset | No | Ensure-pattern each session; externalize state; extend sandbox timeout only if you control the harness API |
| Hostinger web/cloud (CloudLinux + CageFS) | Usually, within LVE caps | At host discretion; resource panel can stop all processes | No | Keep footprint tiny; hPanel cron is the sanctioned persistence path (direct crontab is VPS-only) |
| Unprivileged VPS (Debian/Ubuntu, incl. Hostinger KVM/CloudLinux VPS) | Yes (`KillUserProcesses=no` distro default) | Yes, until reboot/reaper | No | Upgrade to user cron `@reboot` or systemd user unit + linger when permitted |

Read `references/environments.md` before making environment-specific promises; it
contains the evidence, sources, logind mechanics, and sanctioned upgrade paths.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Dies exactly at logout | logind `KillUserProcesses=yes` (upstream default; Debian/Ubuntu patch it to no) | `systemd-run --user --scope ...`, `loginctl enable-linger`, or panel cron |
| Dies after minutes of inactivity | Sandbox idle reaper / session timeout | Ensure-pattern per session; raise timeout via harness API if available |
| Killed under load; 500/503/508 on site | LVE PMEM/VMEM/NPROC/CPU/EP caps or cgroup OOM | Shrink RSS/CPU; single instance; check `probe-env.sh`; limits are host policy, not negotiable |
| `setsid: Operation not permitted` | util-linux < 2.32 under job control (group leader) | Launch from a script/non-interactive shell, or fork first |
| Log file empty for a long time | Python stdio buffering | `python3 -u` / `PYTHONUNBUFFERED=1` |
| `status` reports STALE | Supervisor was killed (reaper/OOM/host action) | Read `supervisor.log`; `start` again; consider sanctioned scheduler |
| Duplicate instances after restart | Pidfile-only locking raced | Use Option A: `flock` is authoritative and auto-released on death |
| Zombies accumulate | Non-reaping PID 1 in container | Inert, but count toward NPROC; supervisor reaps its own children; recycle sandbox to clear |
| Log grows without bound | Payload writes elsewhere, or cap disabled | Keep payload on stdout/stderr; tune `BGDAEMON_MAX_LOG` |
| Stop leaves a process behind | Payload re-daemonizes itself (own `setsid`) | It escaped the group; stop it via its own pidfile/control interface |

## Guardrails (non-negotiable)

- Comply with host Terms of Service and resource limits. Never kill, evade, or
  disable host reapers, monitoring, or sandbox guardrails to keep a process alive.
  If the host forbids long-running daemons, use its sanctioned scheduler or upgrade
  the plan instead.
- Least privilege: run as your own unprivileged user; `umask 077`; state dirs 0700;
  logs/pidfiles 0600. Do not chmod world-writable to "fix" permission errors.
- No secrets in command-line arguments (visible in `/proc/*/cmdline` to the host and
  sometimes other users). Load them from a 0600 env file inside the payload.
- Never interpolate untrusted input into shell strings; pass it as argv or
  environment variables. No `curl | bash` into a detached process.
- Verify the payload runs correctly in the foreground before detaching it; a
  detached crash-loop burns quota silently.

## Out of scope / upgrade paths

This pattern keeps processes alive within one boot/session; it is not a service
manager. When the environment permits, prefer: systemd user unit + linger, user
cron `@reboot`, the hosting panel's cron (e.g., an every-minute `bgdaemon.sh start`
ensure-job), supervisord, or the platform's own scheduler. See
`references/environments.md` for concrete commands and tradeoffs.
````

### `scripts/bgdaemon.sh`

```bash
#!/usr/bin/env bash
# bgdaemon.sh - keep an unprivileged background service alive (setsid + nohup + flock).
# Skill: keeping-background-services-alive. No root, no cron, no systemd required.
# Usage:
#   bgdaemon.sh start NAME COMMAND [ARG...]   # idempotent: ensures exactly one supervisor
#   bgdaemon.sh stop NAME                     # graceful TERM, then group KILL escalation
#   bgdaemon.sh status NAME                   # exit 0=running 1=stopped 2=stale pidfile
#   bgdaemon.sh restart NAME [COMMAND [ARG...]]
#   bgdaemon.sh logs NAME [LINES]             # tail service log (default 50)
#   bgdaemon.sh list
# Tunables (env): BGDAEMON_HOME, BGDAEMON_POLL (5s), BGDAEMON_MAX_LOG (5MiB),
#                 BGDAEMON_STOP_TIMEOUT (10s)
set -u -o pipefail
umask 077

ROOT="${BGDAEMON_HOME:-${XDG_STATE_HOME:-${HOME:-/tmp}/.local/state}/bgdaemon}"
POLL="${BGDAEMON_POLL:-5}"
MAX_LOG="${BGDAEMON_MAX_LOG:-5242880}"
STOP_TIMEOUT="${BGDAEMON_STOP_TIMEOUT:-10}"
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"

die() { printf 'bgdaemon: %s\n' "$*" >&2; exit 1; }
valid_name() { [[ "$1" =~ ^[a-z0-9][a-z0-9._-]{0,63}$ ]]; }
dir_for() { printf '%s/%s' "$ROOT" "$1"; }
proc_state() { ps -o stat= -p "$1" 2>/dev/null | tr -d ' \n'; }
# Zombies are NOT alive: kill -0 and /proc/PID existence both lie for zombies.
alive() { local s; s="$(proc_state "$1")"; [[ -n "$s" && "$s" != Z* ]]; }
# PID-reuse guard: the pid must still be OUR supervisor for THIS service.
is_supervisor() {
  [[ -r "/proc/$1/cmdline" ]] || return 1
  tr '\0' ' ' < "/proc/$1/cmdline" | grep -q -- "__supervise $2 "
}
running_pid() {
  local d pid; d="$(dir_for "$1")"
  [[ -r "$d/pid" ]] || return 1
  pid="$(cat "$d/pid" 2>/dev/null)"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  alive "$pid" && is_supervisor "$pid" "$1" || return 1
  printf '%s' "$pid"
}
# copytruncate rotation: children hold O_APPEND fds, so in-place truncation is safe;
# mv-rotation would leave them writing to the renamed inode forever.
cap_log() {
  local f="$1" sz
  sz="$(stat -c%s "$f" 2>/dev/null || echo 0)"
  if (( sz > MAX_LOG )); then cp -f "$f" "$f.1" && : > "$f"; fi
  return 0
}

supervise() {  # internal: runs detached as session leader; owns lock + pidfile
  local name="$1" d child=0 nap=0 stopping=0 delay=1 started ran rc
  d="$(dir_for "$name")"
  exec 9>"$d/lock"
  flock -n 9 || exit 0                 # single instance: kernel releases lock on death
  printf '%s\n' "$$" > "$d/pid"
  rm -f "$d/stop"
  trap 'stopping=1
        (( child > 0 )) && kill -TERM "$child" 2>/dev/null
        (( nap   > 0 )) && kill -TERM "$nap"   2>/dev/null' TERM INT
  while (( ! stopping )) && [[ ! -f "$d/stop" ]]; do
    cap_log "$d/service.log"; cap_log "$d/supervisor.log"
    started=$SECONDS
    bash "$d/cmd.sh" 9>&- >>"$d/service.log" 2>&1 &   # 9>&-: child must not hold the lock
    child=$!
    while alive "$child" && (( ! stopping )) && [[ ! -f "$d/stop" ]]; do
      date +%s > "$d/heartbeat"
      cap_log "$d/service.log"
      sleep "$POLL" 9>&- & nap=$!; wait "$nap"; nap=0  # interruptible nap -> fast TERM
    done
    wait "$child"; rc=$?
    child=0
    ran=$(( SECONDS - started ))
    printf '%s child exited rc=%s after %ss\n' "$(date -Is)" "$rc" "$ran" >> "$d/supervisor.log"
    (( stopping )) && break
    [[ -f "$d/stop" ]] && break
    (( ran >= 60 )) && delay=1          # stable run resets backoff
    sleep "$delay" 9>&- & nap=$!; wait "$nap"; nap=0
    (( delay = delay * 2 > 60 ? 60 : delay * 2 ))
  done
  rm -f "$d/pid" "$d/heartbeat"
}

spawn() {  # detach a supervisor; wait until it claims the pidfile
  local name="$1" d pid i
  d="$(dir_for "$name")"
  rm -f "$d/stop"
  setsid nohup bash "$SELF" __supervise "$name" >>"$d/supervisor.log" 2>&1 </dev/null &
  for i in $(seq 1 25); do
    if pid="$(running_pid "$name")"; then
      printf 'started pid=%s name=%s log=%s\n' "$pid" "$name" "$d/service.log"
      return 0
    fi
    sleep 0.2
  done
  die "supervisor did not start; check $d/supervisor.log"
}

write_cmd() {  # exec-prefix: signals must reach the real payload, not a wrapper shell
  local d="$1"; shift
  { printf '#!/usr/bin/env bash\nexec '; printf '%q ' "$@"; printf '\n'; } > "$d/cmd.sh"
}

cmd_start() {
  local name="$1"; shift
  valid_name "$name" || die "invalid name '$name' (want [a-z0-9][a-z0-9._-]*)"
  (( $# > 0 )) || die "usage: bgdaemon.sh start NAME COMMAND [ARG...]"
  local d pid; d="$(dir_for "$name")"
  if pid="$(running_pid "$name")"; then
    printf 'already-running pid=%s name=%s\n' "$pid" "$name"; return 0
  fi
  mkdir -p "$d" || die "cannot create $d"
  write_cmd "$d" "$@"
  spawn "$name"
}

cmd_stop() {
  local name="$1" d pid i pgid
  valid_name "$name" || die "invalid name '$name'"
  d="$(dir_for "$name")"
  if ! pid="$(running_pid "$name")"; then
    rm -f "$d/pid" "$d/heartbeat" 2>/dev/null
    printf 'not-running name=%s\n' "$name"; return 0
  fi
  pgid="$(ps -o pgid= -p "$pid" | tr -d ' ')"
  touch "$d/stop"
  kill -TERM "$pid" 2>/dev/null
  for i in $(seq 1 $(( STOP_TIMEOUT * 5 ))); do
    alive "$pid" || break
    sleep 0.2
  done
  if alive "$pid"; then
    if [[ "$pgid" == "$pid" ]]; then kill -KILL -- "-$pid" 2>/dev/null   # whole group
    else kill -KILL "$pid" 2>/dev/null; fi
  fi
  # sweep: orphaned grandchildren still carry the supervisor's PGID
  [[ "$pgid" == "$pid" ]] && kill -KILL -- "-$pid" 2>/dev/null
  rm -f "$d/pid" "$d/heartbeat"
  printf 'stopped name=%s\n' "$name"
}

cmd_status() {
  local name="$1" d pid hb age n
  valid_name "$name" || die "invalid name '$name'"
  d="$(dir_for "$name")"
  if pid="$(running_pid "$name")"; then
    printf 'RUNNING name=%s pid=%s\n' "$name" "$pid"
    ps -o pid,ppid,sid,pgid,tty,stat,etime,args -p "$pid"
    if [[ -r "$d/heartbeat" ]]; then
      hb="$(cat "$d/heartbeat")"; age=$(( $(date +%s) - hb ))
      printf 'heartbeat_age=%ss poll=%ss\n' "$age" "$POLL"
    fi
    n="$(grep -c 'child exited' "$d/supervisor.log" 2>/dev/null)"
    printf 'child_exits=%s\n' "${n:-0}"
    printf 'supervisor_log=%s\n' "$d/supervisor.log"
    printf -- '--- last service log lines ---\n'
    tail -n 5 "$d/service.log" 2>/dev/null
    return 0
  fi
  if [[ -e "$d/pid" ]]; then
    printf 'STALE name=%s (pidfile exists but no live supervisor)\n' "$name"; return 2
  fi
  printf 'STOPPED name=%s\n' "$name"; return 1
}

cmd_restart() {
  local name="$1"; shift
  valid_name "$name" || die "invalid name '$name'"
  cmd_stop "$name"
  local d; d="$(dir_for "$name")"
  (( $# > 0 )) && write_cmd "$d" "$@"
  [[ -r "$d/cmd.sh" ]] || die "no stored command; use: restart NAME COMMAND [ARG...]"
  spawn "$name"
}

cmd_logs() {
  local name="$1" n="${2:-50}"
  valid_name "$name" || die "invalid name '$name'"
  tail -n "$n" "$(dir_for "$name")/service.log" 2>/dev/null
}

cmd_list() {
  local d name pid
  [[ -d "$ROOT" ]] || { printf 'no services\n'; return 0; }
  for d in "$ROOT"/*/; do
    [[ -r "$d/cmd.sh" ]] || continue
    name="$(basename "$d")"
    if pid="$(running_pid "$name")"; then printf '%-24s RUNNING pid=%s\n' "$name" "$pid"
    else printf '%-24s STOPPED\n' "$name"; fi
  done
}

case "${1:-help}" in
  start)       shift; cmd_start "$@" ;;
  stop)        shift; cmd_stop "${1:?usage: stop NAME}" ;;
  status)      shift; cmd_status "${1:?usage: status NAME}" ;;
  restart)     shift; cmd_restart "$@" ;;
  logs)        shift; cmd_logs "${1:?usage: logs NAME [LINES]}" "${2:-50}" ;;
  list)        cmd_list ;;
  __supervise) shift; supervise "${1:?}" ;;
  -V|--version) printf 'bgdaemon 1.0.0\n' ;;
  *) sed -n '2,13p' "$SELF" ;;
esac
```

### `scripts/probe-env.sh`

```bash
#!/usr/bin/env bash
# probe-env.sh - fingerprint this environment and estimate background-process persistence.
# Read-only; safe to run anywhere; no root needed.
set -u
have() { command -v "$1" >/dev/null 2>&1; }
line() { printf '%-26s %s\n' "$1:" "$2"; }

line "kernel" "$(uname -sr)"
line "distro" "$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")"
line "uid" "$(id -u) ($(id -un))"
line "pid1" "$(cat /proc/1/comm 2>/dev/null || echo unknown)"
for t in bash setsid nohup flock python3 crontab systemctl loginctl tmux screen; do
  if have "$t"; then line "tool $t" "$(command -v "$t")"; else line "tool $t" "MISSING"; fi
done
have setsid && line "setsid flavor" "$(setsid --version 2>&1 | head -1)"

c=""
[[ -e /.dockerenv ]] && c="$c docker"
[[ -e /run/.containerenv ]] && c="$c podman"
grep -qaE 'docker|kubepods|containerd|lxc' /proc/1/cgroup 2>/dev/null && c="$c cgroup-container"
line "container hints" "${c:-none}"

if grep -q cagefs /proc/mounts 2>/dev/null; then line "CageFS" "detected"; else line "CageFS" "not detected"; fi
if [[ -e /proc/lve ]]; then line "LVE" "present"; else line "LVE" "not detected"; fi
line "ulimit nproc" "$(ulimit -u)"
line "ulimit vmem(kb)" "$(ulimit -v)"
[[ -r /sys/fs/cgroup/memory.max ]] && line "cgroup memory.max" "$(cat /sys/fs/cgroup/memory.max)"
[[ -r /sys/fs/cgroup/pids.max ]] && line "cgroup pids.max" "$(cat /sys/fs/cgroup/pids.max)"
have loginctl && line "linger" "$(loginctl show-user "${USER:-$(id -un)}" -p Linger --value 2>/dev/null || echo unknown)"
if [[ -r /etc/systemd/logind.conf ]]; then
  k="$(grep -E '^[[:space:]]*KillUserProcesses' /etc/systemd/logind.conf | tail -1)"
  line "logind.conf" "${k:-not set -> distro default (Debian/Ubuntu: no)}"
fi
s="${XDG_STATE_HOME:-${HOME:-/tmp}/.local/state}"
if mkdir -p "$s" 2>/dev/null && [[ -w "$s" ]]; then line "state dir" "$s (writable)"; else line "state dir" "NOT writable: $s"; fi

echo
echo "verdict (heuristic - always confirm empirically with bgdaemon.sh status):"
if grep -q cagefs /proc/mounts 2>/dev/null || [[ -e /proc/lve ]]; then
  echo " * Shared/CloudLinux hosting: LVE caps and host reapers may kill the service."
  echo "   Keep it small and single-instance; panel cron is the sanctioned persistence path."
elif [[ -n "$c" ]] && ! have crontab && ! have systemctl; then
  echo " * Agent sandbox/container: expect session-scoped lifetime and idle reaping."
  echo "   Relaunch idempotently each session; persist durable state outside the sandbox."
else
  echo " * Likely VPS/regular host: setsid+nohup survives logout where KillUserProcesses=no"
  echo "   (Debian/Ubuntu default). It does NOT survive reboots or SIGTERM/KILL reapers."
fi
```

### `references/environments.md`

````markdown
# Environments: evidence, limits, and sanctioned upgrade paths

Companion to SKILL.md. Read the section matching `scripts/probe-env.sh` output before
promising persistence. Labels: Verified = observed during skill development;
Reasoned = derived from cited docs; Assumed = no public documentation found.

## 1. Agent coding sandboxes (Qwen.ai, Z.ai, code interpreters, E2B-like)

Model: a per-session container/microVM executes tool calls; the provider reaps it on
idle/session end; the filesystem is ephemeral. Detachment works *inside* the sandbox
lifetime only.

- Verified (dev sandbox, Debian 10 container): PID 1 was `python3` (non-reaping ->
  zombies accumulate), no crontab/systemctl/loginctl/tmux, and `/tmp` was wiped
  between tool calls. The ensure-pattern (idempotent `start` each session) is the
  only reliable strategy.
- Reasoned (E2B docs, representative of the class): background commands keep running
  after SDK disconnect, but the default command timeout is 60s (0 disables) and the
  sandbox timeout defaults to 5 minutes with `onTimeout: kill`; `pause` preserves
  RAM+FS including running processes; `autoResume` wakes on next call.
  <https://docs.e2b.dev/commands/background>, <https://docs.e2b.dev/faq/sandbox-lifetime>
- Reasoned: OpenAI Code Interpreter containers expire after ~20 minutes of inactivity
  (<https://vercel.com/i/code-interpreter>); Together code-interpreter sessions last
  60 minutes (<https://www.together.ai/blog/code-interpreter>).
- Reasoned: Qwen-Agent's `code_interpreter` runs in an isolated Docker container
  (<https://github.com/QwenLM/Qwen-Agent>). Qwen Code CLI sandboxing is a different,
  local feature (<https://qwenlm.github.io/qwen-code-docs/en/users/features/sandbox/>).
- Assumed: chat.qwen.ai and z.ai agent environments publish no sandbox-lifetime
  guarantees; treat them as session-scoped with idle reaping. Do not promise 24/7.

Strategy: probe -> idempotent `start` -> `status` every session; write durable output
outside the sandbox; extend timeouts only through the harness API if you control it.

## 2. Hostinger Web/Cloud hosting (CloudLinux + CageFS)

- Reasoned (official): on Web/Cloud plans, scheduled tasks are created via the
  dashboard (hPanel cron); direct crontab editing and fine-grained control are
  VPS-only; background processes count against account CPU/RAM; the dashboard has
  "Stop running processes" under Resource Usage.
  <https://www.hostinger.com/support/which-server-capabilities-are-supported-at-hostinger/>
- Reasoned (official): hPanel -> Advanced -> Cron Jobs; standard five-field cron,
  including every-minute schedules; capture output with `>> log 2>&1`.
  <https://docs.hostinger.com/websites/cron-jobs>
- Reasoned: CloudLinux LVE caps per-account CPU, RAM (PMEM/VMEM), IO, NPROC, EP;
  hitting memory caps kills processes inside the LVE (500/503/508 errors); CageFS
  virtualizes the filesystem/process view.
  <https://massivegrid.com/blog/cloudlinux-cpanel-hosting-lve-limits-explained/>
- Reasoned: cPanel/WHM hosts may run a "Background Process Killer" that terminates
  flagged long-running processes.
  <https://docs.cpanel.net/whm/system-health/background-process-killer/>
- Assumed: Hostinger-specific reaper schedules/policies are not public; expect
  long-running SSH daemons to be terminated at the host's discretion.

Strategy: keep the service tiny and single-instance; respect LVE caps (zombies count
against NPROC). Sanctioned persistence hybrid: an every-minute hPanel cron ensure-job:

```text
* * * * * /bin/bash /home/USER/skills/keeping-background-services-alive/scripts/bgdaemon.sh start monitor /usr/bin/python3 -u /home/USER/app/monitor.py >> /home/USER/cron.log 2>&1
```

Cron relaunches the service if the host reaped it; `start` is a no-op while it runs.
Check the plan's Terms of Service: 24/7 bots/daemons are typically a VPS use case
(Hostinger's own Discord-bot guide targets VPS).

## 3. VPS (Hostinger KVM Ubuntu/Debian, Hostinger CloudLinux VPS, any unprivileged account)

- Reasoned: Hostinger VPS is KVM with full root and OS templates (Ubuntu/Debian, also
  a CloudLinux VPS product). <https://www.hostinger.com/vps-hosting>,
  <https://www.hostinger.com/vps/cloudlinux-hosting>
- Reasoned (logind mechanics): upstream `KillUserProcesses=` defaults to **yes**
  (<https://man7.org/linux/man-pages/man5/logind.conf.5.html>), but Debian ships a
  patched default of **no** (<https://manpages.debian.org/logind.conf.5>), and Arch
  builds `--without-kill-user-processes` (<https://wiki.archlinux.org/title/systemd/User>).
  Ubuntu follows Debian (Reasoned). When yes, logind stops the session's scope cgroup
  at logout: `setsid` does not escape cgroup membership and `nohup` does not block
  TERM/KILL.
- Reasoned: escapes without root: `systemd-run --user --scope <cmd>` moves the process
  under `user@.service` (outside the session scope); `loginctl enable-linger "$USER"`
  keeps the user manager alive after logout and starts it at boot. The polkit action
  `org.freedesktop.login1.set-self-linger` defaults to yes for one's own user
  (systemd 230 announcement), but site policy may restrict it - verify.
  <https://lists.freedesktop.org/archives/systemd-devel/2016-May/036707.html>

Sanctioned upgrades (prefer these when available):

```bash
# A) systemd user service + linger (survives logout AND reboot)
loginctl enable-linger "$USER"
mkdir -p ~/.config/systemd/user
# write ~/.config/systemd/user/monitor.service with ExecStart=..., Restart=on-failure
systemctl --user daemon-reload
systemctl --user enable --now monitor.service

# B) user cron (survives reboot; no root)
crontab -e   # add: @reboot /bin/bash /path/bgdaemon.sh start monitor python3 -u /path/monitor.py

# C) move a one-off out of the session scope (needs a running user manager)
systemd-run --user --scope bash -c 'exec python3 -u /path/monitor.py'
```

`tmux`/`screen` keep interactive sessions alive where KillUserProcesses=no, but they
are not supervisors (no restart-on-crash) and die with the same reapers.

## 4. Mechanics appendix

- SIGHUP paths: kernel -> session leader / foreground process group on terminal
  hangup; interactive bash resends SIGHUP to all jobs when it receives SIGHUP
  (`huponexit` covers normal exits; default off). `setsid` removes the controlling
  terminal; `nohup`'s SIG_IGN survives exec and covers the job-table resend; `disown`
  removes the job-table entry. Source: bash(1) and
  <https://dev.to/superfunicular/my-background-job-survived-exit-and-died-when-the-terminal-closed-sighup-nohup-disown-and-1lkg>
- util-linux `setsid` forks only when already a process-group leader (>= 2.32);
  otherwise it execs in place, so `$!` is the daemon PID only in the latter case.
  <https://www.mankier.com/1/setsid>
- GNU `nohup` redirects tty stdin to an unreadable fd and tty stdout to `nohup.out`
  (0600); explicit `</dev/null` and `>>log 2>&1` are the portable form.
  <https://www.gnu.org/software/coreutils/manual/html_node/nohup-invocation.html>
- Zombies: orphaned processes reparent to PID 1 (or a subreaper); non-init PID 1s
  (python/node) often do not reap -> zombie entries persist until container restart.
  <https://blog.phusion.nl/docker-and-the-pid-1-zombie-reaping-problem/>
- `flock` locks bind to the open file description; the kernel releases them when the
  last fd closes (including SIGKILL) -> no stale-lock cleanup needed.
  <https://unix.stackexchange.com/questions/594027/>
````

## 4 · Verification ledger

**Verified (executed & observed in this sandbox — Debian 10, util-linux 2.33.1, PID 1 = python3):**
- Core pattern: daemon got `SID==PID`, `PGID==PID`, `TT=?`, `PPID→1`, `SigIgn` SIGHUP bit set; survived launcher exit and an explicit SIGHUP; SIGTERM killed it (→ zombie, proving `kill -0`/`/proc` liveness lies).
- `setsid` fork behavior under a real PTY job-control shell (`$!` ≠ daemon) vs non-interactive (`$!` correct); `--fork` always forks.
- `flock -n` rejects second holder (rc 9); lock auto-released after SIGKILL.
- Full suite T1–T10 on the final `bgdaemon.sh`: idempotent start, detached status, crash-restart with backoff (`child_exits=2` in 9s), graceful stop with **zero leftovers**, TERM-ignoring child escalated via group KILL in ~3.1s, PID-reuse guard refused to signal PID 1, copytruncate cap (603B live + 4020B backup), restart with new/stored command, stop→start lock release.
- **Two real bugs found by regression and fixed at root cause**: orphan leak without `exec` (wrapper bash died, payload orphaned) → `exec` prefix + PGID sweep; `mv`-rotation left children writing to the renamed inode → copytruncate.
- Spec lint: 11/11 PASS (PyYAML parse; name 33 chars, charset/dir-match; description 762/1024; compatibility 171/500; metadata string map; 185 lines < 500; all referenced files exist, one level deep). `bash -n` clean on both scripts; probe correctly classified this sandbox.
- Sandbox FS recycled twice mid-session — live proof of the ensure-pattern premise.

**Reasoned (primary docs):** logind defaults (upstream yes / Debian-Arch no), Hostinger cron/crontab/stop-processes policy, E2B-class timeouts, LVE kills, bash HUP resend, self-linger polkit default.
**Assumed:** Qwen.ai/Z.ai internal sandbox lifetimes and Hostinger reaper schedules (no public docs found).
**Unverifiable here:** real CageFS/logind logout behavior, reboot survival, provider reapers — no such hosts available in this environment.

**Deferred debt:** `shellcheck` not run (binary absent); BusyBox `setsid`/fractional-`sleep` variants untested; no live Hostinger/Qwen/Z.ai validation; no repo/SSH wrapper here, so delivery is inline files rather than Conventional Commits. Final package hashes: `SKILL.md 8528e47192f0…`, `bgdaemon.sh a756995578d5…`, `probe-env.sh fa3e35429916…`, `environments.md c9201cdaffb3…`.

**Install:** place the folder as `~/.claude/skills/keeping-background-services-alive/` (personal), `.claude/skills/…` (project), or zip and upload via claude.ai Skills settings / the Skills API — the directory name must equal `name`. On the target host, copy `scripts/` anywhere and run `probe-env.sh` → `bgdaemon.sh start …` → `status`.
