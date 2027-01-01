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
# Binary presence is not a running manager: agent sandboxes often ship systemctl
# without systemd (PID 1 is tini/python), which must still classify as a sandbox.
if [[ -d /run/systemd/system ]]; then line "systemd running" "yes"; else line "systemd running" "no"; fi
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
elif [[ -n "$c" ]] && [[ ! -d /run/systemd/system ]] && ! have crontab; then
  echo " * Agent sandbox/container: expect session-scoped lifetime and idle reaping."
  echo "   Relaunch idempotently each session; persist durable state outside the sandbox."
else
  echo " * Likely VPS/regular host: setsid+nohup survives logout where KillUserProcesses=no"
  echo "   (Debian/Ubuntu default). It does NOT survive reboots or SIGTERM/KILL reapers."
fi
