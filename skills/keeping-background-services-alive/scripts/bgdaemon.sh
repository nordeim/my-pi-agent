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
