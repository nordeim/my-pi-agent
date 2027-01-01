#!/usr/bin/env bash
# setup-runner.sh - root-side provisioning of a dedicated rootless office-agent user.
# Skill: office-agent-sandbox. SAFE DEFAULT: dry-run; pass --apply to execute.
# Usage: setup-runner.sh [--user NAME] [--apply] [--no-packages]
set -u -o pipefail
USER_NAME="officeagent"; APPLY=0; PKGS=1
while (( $# )); do case "$1" in
  --user) USER_NAME="${2:?}"; shift 2 ;;
  --apply) APPLY=1; shift ;;
  --no-packages) PKGS=0; shift ;;
  *) printf 'unknown option: %s\n' "$1" >&2; exit 2 ;;
esac; done
[[ "$USER_NAME" =~ ^[a-z_][a-z0-9_-]{0,30}$ ]] || { echo "invalid user name" >&2; exit 2; }
plan() { printf '[PLAN] %s\n' "$*"; }
run()  { if (( APPLY )); then printf '[DO]   %s\n' "$*"; "$@"; else plan "$*"; fi; }
note() { printf '[NOTE] %s\n' "$*"; }
if (( APPLY )) && (( $(id -u) != 0 )); then echo "--apply requires root (dry-run works unprivileged)" >&2; exit 1; fi

# 1) dedicated unprivileged user
if id "$USER_NAME" >/dev/null 2>&1; then note "user $USER_NAME exists"; else
  run useradd -m -s /bin/bash "$USER_NAME"
fi
# 2) subuid/subgid ranges (rootless containers need them)
UIDN=$(id -u "$USER_NAME" 2>/dev/null || echo 1001)
if grep -q "^$USER_NAME:" /etc/subuid 2>/dev/null; then note "subuid entry present"; else
  START=$(( 100000 + UIDN * 65536 )); END=$(( START + 65535 ))
  run usermod --add-subuids "$START-$END" --add-subgids "$START-$END" "$USER_NAME"
fi
# 3) linger: user services + detached workers survive logout and start at boot
if command -v loginctl >/dev/null 2>&1; then run loginctl enable-linger "$USER_NAME"
else note "no loginctl (no systemd/logind): use companion skill keeping-background-services-alive for persistence"; fi
# 4) packages
if (( PKGS )); then
  if command -v apt-get >/dev/null 2>&1; then
    run apt-get update
    run apt-get install -y podman uidmap slirp4netns passt
  elif command -v dnf >/dev/null 2>&1; then
    run dnf install -y podman shadow-utils
  else note "unknown package manager; install podman + uidmap + pasta/slirp4netns manually"; fi
else note "--no-packages: skipping package installation"; fi
# 5) cgroup v2 delegation so --memory/--cpus/--pids-limit work rootless
CG=$(stat -fc %T /sys/fs/cgroup 2>/dev/null || echo unknown)
if [[ "$CG" == cgroup2fs ]] && command -v systemctl >/dev/null 2>&1; then
  D=/etc/systemd/system/user@.service.d
  if (( APPLY )); then
    mkdir -p "$D"
    printf '[Service]\nDelegate=cpu cpuset io memory pids\n' > "$D/delegate.conf"
    systemctl daemon-reload
    printf '[DO]   wrote %s/delegate.conf + daemon-reload\n' "$D"
  else plan "write $D/delegate.conf: [Service] Delegate=cpu cpuset io memory pids; systemctl daemon-reload"; fi
else note "cgroup v1 or no systemd: container resource caps will NOT apply; prefer a cgroup-v2 host"; fi
# 6) Ubuntu userns restriction: warn, never auto-disable
AR=$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)
if [[ "$AR" == 1 ]]; then
  note "AppArmor restricts unprivileged userns (Ubuntu 23.10+). Install the distro-provided"
  note "profiles (e.g. bwrap-userns-restrict / podman profile). Do NOT set the sysctl to 0."
fi
note "next: as $USER_NAME run scripts/run-office-agent.sh; for boot persistence see references/hardening.md (Quadlet)"
