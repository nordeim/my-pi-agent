#!/usr/bin/env bash
# probe-host.sh - fingerprint host and recommend an office-agent isolation track.
# Read-only. Skill: office-agent-sandbox.
set -u
have() { command -v "$1" >/dev/null 2>&1; }
line() { printf '%-28s %s\n' "$1:" "$2"; }

line "distro" "$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")"
line "kernel" "$(uname -r)"
line "uid" "$(id -u) ($(id -un))"
line "pid1" "$(cat /proc/1/comm 2>/dev/null || echo unknown)"
CG=$(stat -fc %T /sys/fs/cgroup 2>/dev/null)
line "cgroup fs" "$CG ($( [[ "$CG" == cgroup2fs ]] && echo v2 || echo 'v1/legacy - no systemd caps' ))"
for t in podman docker bwrap unshare systemd-run loginctl crontab uv python3 flock; do
  have "$t" && line "tool $t" "$(command -v "$t")" || line "tool $t" "MISSING"
done
if unshare -Ur true 2>/dev/null; then UN=1; else UN=0; fi
line "userns (unshare -Ur)" "$([[ $UN == 1 ]] && echo OK || echo BLOCKED)"
if unshare -Ur --pid --fork --mount-proc true 2>/dev/null; then PIDNS=1; else PIDNS=0; fi
line "pidns + fresh /proc" "$([[ $PIDNS == 1 ]] && echo OK || echo 'unavailable (fallback: no pidns)')"
AR=$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo n/a)
line "apparmor userns restrict" "$AR"
[[ "$AR" == 1 ]] && echo "  NOTE: Ubuntu 23.10+/24.04 restricts unprivileged userns; use distro AppArmor profiles (bwrap-userns-restrict) - do NOT disable the sysctl."
line "subuid entry" "$(grep "^$(id -un):" /etc/subuid 2>/dev/null || echo none)"
line "/dev/fuse" "$([[ -e /dev/fuse ]] && echo present || echo absent)"
line "/dev/kvm" "$([[ -e /dev/kvm ]] && echo present || echo 'absent (no Firecracker/nested virt)')"
if grep -q cagefs /proc/mounts 2>/dev/null || [[ -e /proc/lve ]]; then CAGE=1; else CAGE=0; fi
line "CageFS/LVE" "$([[ $CAGE == 1 ]] && echo detected || echo 'not detected')"
have loginctl && line "linger" "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null || echo unknown)"
[[ -d /run/systemd/system ]] && line "systemd system" "running" || line "systemd system" "absent"
[[ -n "${XDG_RUNTIME_DIR:-}" && -d "${XDG_RUNTIME_DIR:-/nonexistent}/systemd" ]] && line "systemd user mgr" "running" || line "systemd user mgr" "absent"

echo
echo "recommended track (trusted office agents only):"
if [[ $CAGE == 1 ]]; then
  echo " A) Shared/CageFS hosting: uv venv + plain track; persist via panel cron ensure-job"
  echo "    or companion skill keeping-background-services-alive. No containers here."
elif have podman && [[ $UN == 1 ]]; then
  echo " B) Rootless Podman containers (preferred): full flags via run-office-agent.sh."
elif have docker && [[ $UN == 1 ]]; then
  echo " B) Rootless Docker containers: verify 'docker info' Cgroup Driver=systemd for caps."
elif have bwrap && [[ $UN == 1 ]]; then
  echo " C) bubblewrap: read-only OS view + private tmp + unshare-all."
elif [[ $UN == 1 ]]; then
  echo " D) unshare fallback: userns UID-remap + netns isolation; NO filesystem isolation."
else
  echo " E) plain: dedicated user + uv venv + flock + nice only. Weakest; upgrade host."
fi
