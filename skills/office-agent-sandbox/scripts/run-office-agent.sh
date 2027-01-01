#!/usr/bin/env bash
# run-office-agent.sh - run a VETTED office agent under the strongest isolation this host offers.
# Skill: office-agent-sandbox. Trusted code only; NOT for untrusted LLM-generated code.
# Usage: run-office-agent.sh [options] NAME -- CMD [ARG...]
#   --track auto|podman|docker|bwrap|unshare|plain   --net none|outbound|proxy
#   --mem 512m  --cpus 1  --pids 128                 --proxy http://127.0.0.1:8899
#   --image IMG (default docker.io/library/python:3.12-slim)
#   --workdir DIR (payload, read-only in sandbox)    --data DIR (writable workspace)
#   --env-file FILE (KEY=VALUE lines, must be 0600)  --print-only (show command, no exec)
# Paths inside podman/docker/bwrap: payload at /work (cwd), workspace at /data ($OA_DATA).
# unshare/plain run in --workdir with $OA_DATA pointing at the data dir.
set -u -o pipefail
umask 077
TRACK=auto NET=none MEM=512m CPUS=1 PIDS=128 IMAGE=docker.io/library/python:3.12-slim
PROXY=http://127.0.0.1:8899 WORKDIR="$PWD" DATA="" ENVFILE="" PRINT=0 NAME=""
die() { printf 'run-office-agent: %s\n' "$*" >&2; exit 2; }
while (( $# )); do case "$1" in
  --track) TRACK="${2:?}"; shift 2 ;; --net) NET="${2:?}"; shift 2 ;;
  --mem) MEM="${2:?}"; shift 2 ;; --cpus) CPUS="${2:?}"; shift 2 ;;
  --pids) PIDS="${2:?}"; shift 2 ;; --image) IMAGE="${2:?}"; shift 2 ;;
  --proxy) PROXY="${2:?}"; shift 2 ;; --workdir) WORKDIR="${2:?}"; shift 2 ;;
  --data) DATA="${2:?}"; shift 2 ;; --env-file) ENVFILE="${2:?}"; shift 2 ;;
  --print-only) PRINT=1; shift ;;
  --) shift; break ;;
  -*) die "unknown option $1" ;;
  *) NAME="$1"; shift ;;
esac; done
[[ -n "$NAME" && "$NAME" =~ ^[a-z0-9][a-z0-9._-]{0,63}$ ]] || die "NAME required (a-z0-9._-)"
(( $# > 0 )) || die "CMD required after --"
[[ "$NET" =~ ^(none|outbound|proxy)$ ]] || die "bad --net"
WORKDIR="$(cd "$WORKDIR" && pwd)" || die "bad --workdir"
STATE="${OFFICE_AGENT_HOME:-${XDG_STATE_HOME:-${HOME:-/tmp}/.local/state}/office-agents}/$NAME"
[[ -n "$DATA" ]] || DATA="$STATE/work"
mkdir -p "$STATE" "$DATA" || die "cannot create state/data dirs"
if [[ -n "$ENVFILE" ]]; then
  [[ -r "$ENVFILE" ]] || die "env-file unreadable"
  P=$(stat -c %a "$ENVFILE"); [[ "$P" == 600 || "$P" == 400 ]] || die "env-file must be 0600/0400 (got $P)"
fi
userns_ok() { unshare -Ur true 2>/dev/null; }
have() { command -v "$1" >/dev/null 2>&1; }
if [[ "$TRACK" == auto ]]; then
  if have podman && userns_ok; then TRACK=podman
  elif have docker && userns_ok; then TRACK=docker
  elif have bwrap && userns_ok; then TRACK=bwrap
  elif have unshare && userns_ok; then TRACK=unshare
  else TRACK=plain; fi
fi
PORT="${PROXY##*:}"; [[ "$PORT" =~ ^[0-9]+$ ]] || PORT=8899
load_envfile() { local l; while IFS= read -r l; do
  [[ "$l" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] && export "$l"; done < "$ENVFILE"; }
ARGV=()
case "$TRACK" in
  podman|docker)
    CN="oa-$NAME"
    if (( ! PRINT )) && "$TRACK" ps --format '{{.Names}}' 2>/dev/null | grep -qx "$CN"; then
      printf 'already-running name=%s container=%s\n' "$NAME" "$CN"; exit 0; fi
    ARGV=("$TRACK" run --rm --name "$CN" --read-only
      --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop=ALL
      --pids-limit "$PIDS" --memory "$MEM" --cpus "$CPUS"
      --workdir /work -v "$WORKDIR:/work:ro" -v "$DATA:/data"
      -e OA_DATA=/data -e OA_WORK=/work -e HOME=/data)
    [[ "$TRACK" == podman ]] && ARGV+=(--security-opt no-new-privileges) || ARGV+=(--security-opt no-new-privileges:true)
    [[ -n "$ENVFILE" ]] && ARGV+=(--env-file "$ENVFILE")
    case "$NET" in
      none) ARGV+=(--network none) ;;
      outbound) : ;;  # distro default rootless net (pasta/slirp4netns/bridge): outbound only
      proxy)
        if [[ "$TRACK" == podman ]]; then H=host.containers.internal
        else H=host.docker.internal; ARGV+=(--add-host host.docker.internal:host-gateway); fi
        ARGV+=(-e "HTTP_PROXY=http://$H:$PORT" -e "HTTPS_PROXY=http://$H:$PORT"
               -e "http_proxy=http://$H:$PORT" -e "https_proxy=http://$H:$PORT" -e NO_PROXY=) ;;
    esac
    ARGV+=("$IMAGE" "$@") ;;
  bwrap)
    userns_ok || die "user namespaces blocked; cannot use bwrap"
    ARGV=(bwrap --ro-bind /usr /usr --ro-bind-try /bin /bin --ro-bind-try /lib /lib
      --ro-bind-try /lib64 /lib64 --ro-bind-try /etc/ssl /etc/ssl --ro-bind-try /etc/pki /etc/pki
      --ro-bind-try /etc/alternatives /etc/alternatives
      --proc /proc --dev /dev --tmpfs /tmp
      --ro-bind "$WORKDIR" /work --bind "$DATA" /data --chdir /work
      --setenv OA_DATA /data --setenv OA_WORK /work --setenv HOME /data
      --unshare-all --die-with-parent --new-session --cap-drop ALL)
    [[ "$NET" != none ]] && { ARGV+=(--share-net --ro-bind-try /etc/resolv.conf /etc/resolv.conf); }
    if [[ "$NET" == proxy ]]; then ARGV+=(--setenv HTTP_PROXY "http://127.0.0.1:$PORT"
      --setenv HTTPS_PROXY "http://127.0.0.1:$PORT" --setenv NO_PROXY ""); fi
    if [[ -n "$ENVFILE" ]]; then while IFS= read -r l; do
      [[ "$l" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] && ARGV+=(--setenv "${l%%=*}" "${l#*=}"); done < "$ENVFILE"; fi
    ARGV+=(-- "$@") ;;
  unshare)
    userns_ok || die "user namespaces blocked; cannot use unshare"
    ARGV=(unshare --user --map-root-user)
    if unshare -Ur --pid --fork --mount-proc true 2>/dev/null; then ARGV+=(--pid --fork --mount-proc); fi
    [[ "$NET" == none ]] && ARGV+=(--net)
    ARGV+=(-- bash -c 'cd "$1"; shift; exec "$@"' _ "$WORKDIR" "$@")
    printf '[NOTE] unshare track: UID-remap%s; NO filesystem isolation. Prefer podman/bwrap when available.\n' \
      "$([[ "$NET" == none ]] && echo ' + private netns' || echo ' only; host network shared')" >&2 ;;
  plain)
    printf '[NOTE] plain track: weakest isolation (dedicated user + flock + nice only). Resource caps NOT enforced.\n' >&2 ;;
  *) die "unknown track $TRACK" ;;
esac
if (( PRINT )); then printf '%q ' "${ARGV[@]}"; printf '\n'; exit 0; fi
export OA_DATA="$DATA" OA_WORK="$WORKDIR"
if [[ "$NET" == proxy && ( "$TRACK" == unshare || "$TRACK" == plain ) ]]; then
  export HTTP_PROXY="http://127.0.0.1:$PORT" HTTPS_PROXY="http://127.0.0.1:$PORT" NO_PROXY=""
  export http_proxy="$HTTP_PROXY" https_proxy="$HTTPS_PROXY"
fi
[[ -n "$ENVFILE" && ( "$TRACK" == unshare || "$TRACK" == plain ) ]] && load_envfile
if [[ "$TRACK" != podman && "$TRACK" != docker ]]; then
  exec 9>"$STATE/lock"; flock -n 9 || { printf 'already-running name=%s\n' "$NAME"; exit 0; }
fi
if [[ "$TRACK" == plain ]]; then cd "$WORKDIR" && exec nice -n 10 "$@"; fi
exec "${ARGV[@]}"
