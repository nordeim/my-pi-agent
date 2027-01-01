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
