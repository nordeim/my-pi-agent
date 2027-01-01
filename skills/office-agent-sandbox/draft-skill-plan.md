# Deep-Dive Research → Spec-Compliant Skill: `office-agent-sandbox`

## 1 · Research plan (executed)

| Phase | Questions investigated | Method |
|---|---|---|
| Analyze | Intent of the draft's final section: a **cost-efficient, relatively isolated runner for already-vetted office agents** (spreadsheets/PDFs, mail/calendar APIs, RAG pipelines) on cheap VPS / home lab / existing Hostinger shared hosting — not adversarial isolation | Decomposed draft into testable claims; scoped threat model to *trusted* code |
| Plan | (a) rootless Podman/Docker prerequisites & cap enforcement; (b) bubblewrap/unshare fallbacks + Ubuntu 24.04 userns gotcha; (c) cgroup v2 delegation; (d) Quadlet/linger persistence; (e) egress allowlisting; (f) draft's pricing/licensing/isolation claims | 2 search rounds (10 queries) + targeted extraction of primary docs (Podman tutorial, Docker rootless tips, Ubuntu discourse, CloudLinux pricing, Hostinger KB) |
| Validate | What actually works in a constrained sandbox? | Live experiments here: userns/netns isolation, PID-ns limits, `uv` install+venv, real user provisioning, full wrapper test suite, live proxy allow/deny tests |
| Implement | 7-file skill package; fixed test-harness bug; honest fallbacks where the host lacks features | Scripts written, executed, iterated |
| Verify | Spec lint (13 checks), `bash -n`, `py_compile`, functional suite | All pass; ledger below |
| Deliver | Files inline + install + ledger + deferred debt | This message (no repo/SSH wrapper here → no commits) |

## 2 · Draft audit (severity-classified) & key findings

**Confirmed:** CageFS/LVE share one network namespace — no port/network isolation [[88]]; Docker's default seccomp blocks ~44 of 300+ syscalls [[67]]; rootless Docker `--cpus/--memory/--pids-limit` work **only** with cgroup v2 + systemd, and by default only `memory pids` are delegated (needs `Delegate=cpu cpuset io memory pids` drop-in) [[22]]; rootless Podman needs `/etc/subuid`+`/etc/subgid`, `newuidmap/newgidmap`, and pasta/slirp4netns [[2]]; Quadlet + `enable-linger` is the boot-persistence path [[12]]; gVisor I/O-heavy overhead ~10–30% [[85]].

**Corrected / added:**

| Draft claim | Verdict | Severity |
|---|---|---|
| CloudLinux "~$14–16/mo" | **Corrected:** official list **$7 / $12 / $18** per server/mo (1 / 5 / unlimited accounts); $14 only at 5–49-server volume; 30-day trial [[50]] | Medium (budget) |
| Track B: bwrap login-shell + sshd `ChrootDirectory` for persistence | **Corrected:** chroot dirs must be root-owned/non-writable; processes still die under `KillUserProcesses=yes`; draft's bwrap example lacked `--unshare-all/--cap-drop/--new-session`. Replaced with systemd user units/Quadlet + linger, or the companion skill | **High** (fragile persistence + weaker sandbox) |
| Silent on Ubuntu 24.04 | **Added:** `kernel.apparmor_restrict_unprivileged_userns=1` blocks unprivileged userns by default (23.10+); use distro `bwrap-userns-restrict` profile — never disable the sysctl [[34]][[31]] | Medium |
| Firecracker on Hostinger VPS | **Confirmed impossible:** Hostinger officially disables nested virtualization [[59]] → gVisor is the VPS escalation path | — |
| "$6.49/mo" promo; gVisor "292/352 syscalls"; per-track MB overheads | **Assumed/Unverifiable** (marketing/secondary sources); labeled as such | Low |

**Verified live here:** `unshare -Ur` works; private netns blocks egress (`OSError`); `--mount-proc` can fail in restricted containers (probe auto-falls back); `uv 0.14.0` via pip + `uv venv` works; `useradd` auto-creates subuid ranges; this host is cgroup **v1** → caps genuinely unenforceable here (wrapper/probe disclose this rather than pretend).

## 3 · The skill package (all files executed & linted; hashes at end)

```text
office-agent-sandbox/
├── SKILL.md                     # 155 lines, spec-linted
├── scripts/
│   ├── probe-host.sh            # fingerprint → track recommendation
│   ├── setup-runner.sh          # root provisioning, dry-run default
│   ├── run-office-agent.sh      # isolation wrapper: podman|docker|bwrap|unshare|plain
│   └── egress-proxy.py          # default-deny allowlist proxy (stdlib, SSRF-guarded)
└── references/
    ├── host-tracks.md           # evidence, draft audit, pricing, escalation
    └── hardening.md             # flag matrix, delegation, Quadlet, verification
```

### `SKILL.md`

````markdown
---
name: office-agent-sandbox
description: "Set up a cost-efficient, relatively isolated sandbox for running already-tested (trusted) office-productivity agents: spreadsheet/PDF automation, email/calendar API integrations, RAG document pipelines, scheduled data jobs. Use whenever the user wants to run vetted agent workloads safely on a cheap KVM VPS (e.g., Hostinger), a home lab, or an existing shared/CloudLinux/CageFS hosting account: choose and configure rootless Podman/Docker, bubblewrap, unshare, or plain-venv tracks with cgroup v2 resource caps, read-only filesystems, dropped capabilities, network isolation or an egress allowlist proxy, uv-managed Python environments, and systemd/Quadlet persistence. Not for untrusted or unreviewed LLM-generated code (escalate to gVisor/Firecracker instead)."
compatibility: "Linux. Best: cgroup v2 + systemd + rootless Podman>=4 or Docker>=20.10 (uidmap, pasta/slirp4netns). Fallbacks: bubblewrap or util-linux unshare with user namespaces; plain bash+uv. Python 3.8+ for the egress proxy."
metadata:
  version: "1.0.0"
---

# Office Agent Sandbox (trusted workloads, low cost)

Provision and run a **relatively isolated, resource-capped, cost-efficient** runtime
for office-productivity agents that have already been tested and reviewed: document
processing, spreadsheet/PDF jobs, email/calendar API integrations, RAG pipelines,
scheduled reports. Prefer free, native Linux primitives over paid isolation layers.

## Threat model (read first)

- **In scope:** trusted, developer-vetted code. Isolation here contains *accidents*:
  runaway memory/CPU, stray file writes, unintended network egress, dependency
  conflicts, one agent trampling another. "Relative isolation", not a security
  boundary against an adversary.
- **Out of scope:** unreviewed LLM-generated code, hostile multi-tenant workloads.
  A shared-kernel container is not an adversarial boundary. Escalate to gVisor or
  Firecracker microVMs - see `references/host-tracks.md` (Hostinger VPS has **no
  nested virtualization**, so Firecracker needs bare metal; gVisor works on a VPS).
- Never present these tracks as protection against malicious code. Label claims
  Verified / Reasoned / Assumed and verify empirically before reporting success.

## Track selection

Run `bash scripts/probe-host.sh` first; it prints the recommended track.

| Track | Host | Isolation you get | What you do NOT get |
|---|---|---|---|
| A plain (shared) | Hostinger Web/Cloud (CageFS/LVE), any no-root shell | separate UID/account, host LVE caps, uv venv, flock single-instance | no containers, no netns; localhost ports shared with co-tenants |
| B containers (preferred) | cheap KVM VPS / home lab, rootless Podman or Docker | own mount/PID/net/user ns, read-only rootfs, cap-drop ALL, no-new-privileges, mem/cpu/pids caps, default seccomp | shared host kernel (not adversarial-grade) |
| C bubblewrap | VPS/lab without container daemon | read-only OS view, private /tmp, unshare-all, cap-drop ALL | no image packaging; no cgroup caps unless wrapped in a systemd unit |
| D unshare fallback | userns-capable host, minimal tools | UID remap + private netns (net=none) | **no filesystem isolation**; no cgroup caps |
| E plain (VPS) | any Linux, weakest | dedicated user + flock + nice + umask 077 | no ns/cgroup isolation - upgrade the host when possible |

Cost guidance (Reasoned; prices change): on your own VPS skip CloudLinux - official
list is $7/$12/$18 per server/month (1/5/unlimited accounts) on top of the VPS, and
native cgroup v2 + namespaces give equivalent caps for $0. If you already pay for
Hostinger shared/cloud hosting, the bundled CageFS/LVE is fine for Track A.

## Workflow

1. **Probe**: `bash scripts/probe-host.sh` (read-only fingerprint + recommendation).
2. **Provision** (VPS/lab, as root): `bash scripts/setup-runner.sh --user officeagent`
   prints the plan (dry-run default); add `--apply` to execute: dedicated user,
   subuid/subgid ranges, linger, podman+uidmap+pasta packages, cgroup-v2 delegation
   drop-in. On shared hosting skip this - you already are the unprivileged user.
3. **Package the payload**: pin dependencies. Preferred: `uv venv ~/venv &&
   uv pip install -r requirements.txt` (Track A/C/D/E), or a pinned container image
   (Track B). Payload dir is mounted **read-only**; writable state goes to `$OA_DATA`.
4. **Run** through the wrapper (auto-picks the strongest available track):

```bash
bash scripts/run-office-agent.sh --workdir ~/agents/invoices invoices -- python3 agent.py
# container tracks: payload at /work (cwd), workspace at /data ($OA_DATA)
# explicit track + caps + networking:
bash scripts/run-office-agent.sh --track podman --mem 512m --cpus 1 --pids 128 \
  --net proxy --workdir ~/agents/invoices invoices -- python3 agent.py
bash scripts/run-office-agent.sh --print-only --track bwrap --net none \
  --workdir ~/agents/invoices invoices -- python3 agent.py   # audit exact argv
```

5. **Verify** (mandatory; see checklist below) before claiming isolation works.
6. **Persist + report**: systemd user service/Quadlet + linger, or the companion
   skill `keeping-background-services-alive` (ensure-pattern) where systemd/cron are
   absent. Report what was Verified vs Assumed and which protections are inactive.

## Networking modes (default: none)

| Mode | Meaning | Use for |
|---|---|---|
| `--net none` | no network at all (container netns none / bwrap unshare-net / unshare --net) | pure file processing: spreadsheets, PDFs, local RAG indexing |
| `--net outbound` | distro rootless networking: outbound only, no inbound publishing | agents calling APIs directly |
| `--net proxy` | outbound forced through the allowlist proxy below | API integrations with a fixed set of vendors |

Egress allowlist (default-deny, SSRF-guarded, stdlib-only):

```bash
printf 'api.vendor.com\n*.office.com\n' > ~/egress-allow.txt
python3 scripts/egress-proxy.py --allow ~/egress-allow.txt --port 8899 &
bash scripts/run-office-agent.sh --net proxy --workdir ~/agents/mail mail -- python3 agent.py
```

The proxy binds 127.0.0.1; containers reach it via `host.containers.internal` /
`host.docker.internal`. It denies non-allowlisted hosts (403) and private/loopback
targets unless `--allow-private` (lab only). Tradeoff: a proxy is a policy layer,
not a kernel boundary - a malicious payload could bypass it; acceptable for vetted
code, unacceptable for untrusted code (use netns + firewall in that case).

## Verification checklist (run before reporting)

```bash
# Track B: caps dropped, read-only rootfs, no network (net=none)
podman run --rm --read-only --cap-drop=ALL --security-opt no-new-privileges \
  --network none IMAGE sh -c 'grep CapEff /proc/self/status; touch /x 2>&1; \
  python3 -c "import socket;socket.create_connection((\"1.1.1.1\",80),3)" 2>&1'
# expect: CapEff 0000000000000000; touch: Read-only file system; connect: OSError
# caps actually enforced (cgroup v2 + delegation):
podman run --rm --memory 64m IMAGE python3 -c "bytearray(128*1024*1024)"  # expect OOM kill
# Track C/D: run the same probes through run-office-agent.sh; Track D has NO fs
# isolation - verify net only. Track A/E: verify UID, flock duplicate rejection,
# and that the payload writes only under $OA_DATA.
```

Also verify: `--print-only` argv contains the promised flags; duplicate `start`
prints `already-running`; logs land under the state dir; `docker info` shows
`Cgroup Driver: systemd` (else caps are silently ignored - fix delegation first).

## Persistence

- VPS/lab: Quadlet `~/.config/containers/systemd/NAME.container` + `loginctl
  enable-linger` (boot + logout survival). Template in `references/hardening.md`.
- No systemd (Track A sandboxes): companion skill `keeping-background-services-alive`
  (`bgdaemon.sh start ... run-office-agent.sh ...`), plus panel cron ensure-job where
  available (Hostinger hPanel cron; direct crontab is VPS-only).

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| bwrap/podman: "setting up uid map: Permission denied" on Ubuntu 24.04 | `kernel.apparmor_restrict_unprivileged_userns=1` | install distro AppArmor profiles (e.g. `bwrap-userns-restrict`); do NOT disable the sysctl |
| rootless podman: "cannot find newuidmap" | uidmap package missing | install `uidmap` (apt) / `shadow-utils` (dnf) |
| rootless podman: "no subuid ranges" | /etc/subuid entry missing | `setup-runner.sh --apply` (usermod --add-subuids/--add-subgids) |
| `--memory/--cpus/--pids-limit` silently ignored | cgroup v1, or no systemd delegation (docker rootless) | cgroup-v2 host + `Delegate=cpu cpuset io memory pids` drop-in; check `docker info` |
| pasta/slirp4netns errors | rootless net tool missing | install `passt` or `slirp4netns` |
| overlay storage errors in nested containers | /dev/fuse missing | `podman --storage-driver=vfs` or enable fuse on host |
| SELinux denies volume access (EL hosts) | missing label | add `:Z` to `-v` mounts |
| DNS fails with `--net none` | by design | use `--net outbound`/`proxy` for API agents |
| bind: permission denied on port 80/443 | unprivileged ports start at 1024 | use high ports + reverse proxy, or root-owned front end |
| `loginctl enable-linger` access denied | polkit/site policy | ask admin; fall back to companion-skill ensure-pattern |
| agent killed under load on shared hosting | LVE PMEM/NPROC/EP caps | shrink footprint; single instance; caps are host policy |

## Guardrails (non-negotiable)

- Only run payloads that were reviewed and tested in the foreground first. This
  skill never upgrades untrusted code into "trusted" - re-review after any change.
- Agents run as the dedicated unprivileged user; never sudo; never mount host
  sockets (docker.sock), /proc, or writable host OS paths into sandboxes.
- Secrets: `--env-file` with 0600 perms (wrapper refuses looser); never in argv.
- Do not weaken host protections to make a track work (no disabling AppArmor/
  SELinux/seccomp, no `--privileged`, no `--cap-add` without a written reason).
- Pin dependencies (uv lock / image digest); default-deny egress; logs 0600.
- Respect host ToS and resource limits; on shared hosting use sanctioned schedulers.

## References

- `references/host-tracks.md` - per-track evidence, draft-claim audit, pricing,
  when/how to escalate to gVisor or Firecracker.
- `references/hardening.md` - exact flag matrix, delegation drop-in, Quadlet
  template, systemd service sandboxing, verification commands.
````

### `scripts/probe-host.sh`

```bash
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
```

### `scripts/setup-runner.sh`

```bash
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
```

### `scripts/run-office-agent.sh`

```bash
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
```

### `scripts/egress-proxy.py`

```python
#!/usr/bin/env python3
"""egress-proxy.py - default-deny allowlist forward proxy for office agents.
Skill: office-agent-sandbox. Stdlib only. HTTP forwarding + CONNECT tunneling.
Usage: egress-proxy.py --allow allow.txt [--listen 127.0.0.1] [--port 8899] [--allow-private]
allow.txt: one host per line; 'api.example.com' exact or '*.example.com' suffix.
Default-deny; SSRF guard rejects private/loopback targets unless --allow-private.
"""
import argparse, http.client, ipaddress, select, socket, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ALLOW_EXACT, ALLOW_SUFFIX, ALLOW_PRIVATE = set(), set(), False

def load(path):
    for line in open(path):
        line = line.strip().lower()
        if not line or line.startswith("#"):
            continue
        if line.startswith("*."):
            ALLOW_SUFFIX.add(line[2:])
        else:
            ALLOW_EXACT.add(line)

def host_allowed(host):
    h = host.lower().rstrip(".")
    if h in ALLOW_EXACT:
        return True
    return any(h == b or h.endswith("." + b) for b in ALLOW_SUFFIX)

def target_ok(host, port):
    if not host_allowed(host):
        return False, "not in allowlist"
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        return False, "dns failure"
    if not ALLOW_PRIVATE:
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False, "private/loopback target (use --allow-private for lab tests)"
    return True, "ok"

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
       "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade"}

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.command, fmt % args))
    def deny(self, why):
        sys.stderr.write("DENY %s (%s)\n" % (self.path, why))
        self.send_error(403, "egress denied: " + why)
    def do_CONNECT(self):
        host, _, port = self.path.rpartition(":")
        ok, why = target_ok(host, int(port or 443))
        if not ok:
            return self.deny(why)
        try:
            up = socket.create_connection((host, int(port or 443)), timeout=15)
        except OSError as e:
            return self.send_error(502, str(e))
        self.send_response(200, "Connection established")
        self.end_headers()
        sys.stderr.write("ALLOW CONNECT %s\n" % self.path)
        down = self.connection
        def pump(a, b):
            try:
                while True:
                    r, _, _ = select.select([a, b], [], [], 120)
                    if not r:
                        break
                    for s in r:
                        data = s.recv(65536)
                        if not data:
                            return
                        (b if s is a else a).sendall(data)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try: s.shutdown(socket.SHUT_RDWR)
                    except OSError: pass
        t = threading.Thread(target=pump, args=(down, up), daemon=True)
        t.start(); t.join()
        up.close(); self.close_connection = True
    def _forward(self):
        u = urlsplit(self.path)
        if u.scheme != "http" or not u.hostname:
            return self.send_error(400, "absolute http URI required")
        port = u.port or 80
        ok, why = target_ok(u.hostname, port)
        if not ok:
            return self.deny(why)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        hdrs = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        try:
            c = http.client.HTTPConnection(u.hostname, port, timeout=15)
            c.request(self.command, u.path or "/", body=body, headers=hdrs)
            r = c.getresponse()
            data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in HOP and k.lower() != "content-length":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            sys.stderr.write("ALLOW %s %s\n" % (self.command, self.path))
            c.close()
        except OSError as e:
            self.send_error(502, str(e))
    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _forward

def main():
    global ALLOW_PRIVATE
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow", required=True)
    ap.add_argument("--listen", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--allow-private", action="store_true")
    a = ap.parse_args()
    load(a.allow); ALLOW_PRIVATE = a.allow_private
    srv = ThreadingHTTPServer((a.listen, a.port), Handler)
    srv.daemon_threads = True
    sys.stderr.write("egress-proxy listening %s:%d allow=%d exact %d suffix\n"
                     % (a.listen, a.port, len(ALLOW_EXACT), len(ALLOW_SUFFIX)))
    srv.serve_forever()

if __name__ == "__main__":
    main()
```

### `references/host-tracks.md`

````markdown
# Host tracks: evidence, draft audit, pricing, escalation

Companion to SKILL.md. Labels: Verified = observed during skill development;
Reasoned = derived from cited sources; Assumed = not publicly documented.

## Track A - existing Hostinger Web/Cloud (CageFS/LVE) account

- Reasoned (official): scheduled tasks via hPanel cron; direct crontab editing is
  VPS-only; background processes count against CPU/RAM; dashboard can stop all
  running processes.
  <https://www.hostinger.com/support/which-server-capabilities-are-supported-at-hostinger/>,
  <https://docs.hostinger.com/websites/cron-jobs>
- Reasoned: CageFS virtualizes the filesystem/process view; LVE caps CPU, PMEM/VMEM,
  IO, NPROC, EP; memory-cap breaches kill processes inside the LVE. CageFS/LVE do
  **not** isolate the network: all tenants share one network namespace, localhost
  ports, and outbound IP. <https://cloudlinux.com/cloudlinux-components>,
  <https://panelica.com/blog/cagefs-vs-linux-namespaces-cgroup-v2-hosting-isolation>
- Consequence for office agents: fine for vetted, low-footprint workers; bind only
  high ports on 127.0.0.1; coordinate ports between your own agents; keep durable
  state in $HOME; persist via hPanel cron ensure-job + companion skill
  `keeping-background-services-alive`. Do not buy CloudLinux for a VPS just to get
  this - native primitives below are free.

## Track B - cheap KVM VPS / home lab: rootless containers (preferred)

- Reasoned (Podman docs): rootless requires /etc/subuid + /etc/subgid ranges,
  newuidmap/newgidmap (uidmap pkg), and pasta (passt) or slirp4netns for networking.
  <https://github.com/containers/podman/blob/main/docs/tutorials/rootless_tutorial.md>
- Reasoned (Docker docs): rootless setup via `dockerd-rootless-setuptool.sh install`;
  `--cpus/--memory/--pids-limit` work **only** with cgroup v2 + systemd; check
  `docker info` Cgroup Driver; by default only memory+pids are delegated - add
  `Delegate=cpu cpuset io memory pids` drop-in for user@.service.
  <https://docs.docker.com/engine/security/rootless/tips/>
- Reasoned: default seccomp profile blocks ~44 of 300+ syscalls; keep it on.
  <https://docs.docker.com/engine/security/seccomp/>
- Reasoned: Quadlet (.container files under ~/.config/containers/systemd) + linger
  turns containers into boot-persistent user services.
  <https://docs.oracle.com/en/operating-systems/oracle-linux/podman/quadlets.html>
- Verified (dev sandbox): user namespaces usable (`unshare -Ur` rc=0); private
  netns blocks egress (connect -> OSError); cgroup v1 hosts cannot enforce caps.
- Assumed: per-container idle overhead ~5-10 MB (conmon + net tool) - order of
  magnitude from the draft, not benchmarked here.

## Tracks C/D/E - bubblewrap, unshare, plain

- Verified: `unshare --user --map-root-user --net` gives UID remap + empty netns;
  `--pid --fork --mount-proc` may fail inside restricted containers (probe detects
  and falls back). No filesystem isolation on this track - disclosed in wrapper.
- Reasoned: bwrap `--unshare-all --cap-drop ALL --die-with-parent --new-session`
  with read-only binds is the standard minimal sandbox; on Ubuntu 23.10+/24.04
  `kernel.apparmor_restrict_unprivileged_userns=1` blocks unprivileged userns by
  default - use the distro `bwrap-userns-restrict` AppArmor profile (25.04+ ships
  one); do not disable the sysctl.
  <https://discourse.ubuntu.com/t/ubuntu-24-04-lts-apparmor-and-bubblewrap-compatibility/93390>
- Plain track is a convenience floor, not isolation; always disclose.

## Draft-claim audit (severity-classified)

| Draft claim | Verdict | Severity if wrong |
|---|---|---|
| CageFS/LVE share network namespace; no port isolation | Confirmed (sources above) | - |
| Docker default seccomp blocks ~44 syscalls | Confirmed (Docker docs) | - |
| Rootless container caps need cgroup v2 + systemd | Confirmed (Docker docs) | - |
| Hostinger VPS: no nested virtualization -> no Firecracker | Confirmed (official KB) | - |
| CloudLinux license "~$14-16/mo" | Corrected: official list $7 (1 acct) / $12 (5 accts) / $18 (unlimited) per server/mo; $14 only at 5-49-server volume; 30-day trial | Medium (budget decisions) |
| Track B bwrap wrapper as login shell + sshd ChrootDirectory for persistence | Corrected: chroot dirs must be root-owned/non-writable; processes still die under logind KillUserProcesses=yes; use systemd user services + linger (or companion skill) instead; draft bwrap example also lacked --unshare-all/--cap-drop/--new-session | High (fragile persistence + weaker sandbox) |
| Draft silent on Ubuntu 24.04 AppArmor userns restriction | Corrected: added probe + troubleshooting + guardrail | Medium (breaks bwrap/rootless on current LTS) |
| gVisor "292/352 syscalls (~83%)" | Unverifiable from primary docs; gVisor docs give perf guidance, not that count | Low (context only) |
| "$6.49/mo Hostinger CloudLinux VPS" promo | Assumed/time-limited marketing; re-check at purchase | Low |
| Overhead figures (<1 MB bwrap, 5-10 MB containers, 1-3 MB Wasm) | Reasoned order-of-magnitude; not benchmarked here | Low |

## Escalation: when workloads stop being "trusted"

If agents will execute unreviewed LLM-generated code or hostile input drives code
paths, this skill's tracks are insufficient (shared kernel). Then:
- gVisor (runsc) on any VPS (no /dev/kvm needed): syscall interception in userspace;
  expect ~10-30% overhead on syscall/IO-heavy work; avoid for heavy compile farms.
  <https://gvisor.dev/docs/architecture_guide/performance/>
- Firecracker/Kata on bare metal or nested-virt hosts: hardware boundary, snapshot
  fast-start; Hostinger VPS explicitly does NOT support nested virtualization.
  <https://www.hostinger.com/support/10429687-is-nested-virtualization-supported-in-hostinger/>
- Wasm (Wasmtime/Extism): ultra-dense capability-based execution for pure transforms;
  poor fit for pandas/native-extension office stacks - niche only.

## Pricing facts (Reasoned; re-check at purchase)

- CloudLinux official: $7/$12/$18 per server/month (1/5/unlimited accounts), volume
  discounts, 30-day free trial. <https://cloudlinux.com/pricing>
- Native alternative on the same VPS: $0 (cgroup v2 + namespaces + rootless Podman).
- Hostinger shared/cloud plans bundle CloudLinux isolation into the plan price -
  use Track A there rather than paying for a separate license on a VPS.
````

### `references/hardening.md`

````markdown
# Hardening: flag matrix, delegation, persistence templates, verification

Companion to SKILL.md. All container flags below are emitted by
`scripts/run-office-agent.sh` (audit with `--print-only`).

## Flag matrix (Track B/C defaults)

| Protection | podman | docker (rootless) | bwrap |
|---|---|---|---|
| read-only rootfs | --read-only | --read-only | --ro-bind /usr /usr (+tries) |
| writable scratch | --tmpfs /tmp:rw,noexec,nosuid,size=64m | same | --tmpfs /tmp |
| payload ro / data rw | -v PAYLOAD:/work:ro -v DATA:/data | same | --ro-bind PAYLOAD /work --bind DATA /data |
| drop capabilities | --cap-drop=ALL | --cap-drop=ALL | --cap-drop ALL |
| no privilege gain | --security-opt no-new-privileges | --security-opt no-new-privileges:true | --new-session + userns |
| PID cap | --pids-limit N | --pids-limit N | (wrap in systemd scope) |
| memory / cpu caps | --memory M --cpus C | same (needs cgroup v2+systemd) | (systemd scope) |
| network off | --network none | --network none | --unshare-all (no --share-net) |
| outbound only | default rootless net (pasta/slirp) | default bridge (rootless) | --share-net |
| egress allowlist | proxy env -> host.containers.internal | proxy env + --add-host host.docker.internal:host-gateway | proxy env -> 127.0.0.1 |
| seccomp | default profile ON | default profile ON (~44 syscalls blocked) | n/a (use systemd SystemCallFilter) |
| SELinux volumes | add :Z on EL hosts | add :Z on EL hosts | n/a |

Never add: --privileged, --cap-add (without written justification), -v /var/run/docker.sock,
--security-opt seccomp=unconfined / label=disable, writable host OS mounts.

## cgroup v2 delegation (root, once per host)

```bash
mkdir -p /etc/systemd/system/user@.service.d
printf '[Service]\nDelegate=cpu cpuset io memory pids\n' \
  > /etc/systemd/system/user@.service.d/delegate.conf
systemctl daemon-reload
# verify as the agent user:
cat /sys/fs/cgroup/user.slice/user-$(id -u).slice/user@$(id -u).service/cgroup.controllers
# expect: cpu cpuset io memory pids   (docker info -> Cgroup Driver: systemd)
```

## Persistence: Quadlet template (Track B, boot + logout survival)

```bash
# as root once: loginctl enable-linger officeagent
# as officeagent:
mkdir -p ~/.config/containers/systemd
cat > ~/.config/containers/systemd/invoices.container <<'EOF'
[Unit]
Description=Office agent: invoices
[Container]
Image=docker.io/library/python:3.12-slim
Volume=%h/agents/invoices:/work:ro
Volume=%h/.local/state/office-agents/invoices/work:/data
WorkingDir=/work
Exec=python3 agent.py
ReadOnly=true
DropCapability=ALL
NoNewPrivileges=true
Network=none
PodmanArgs=--pids-limit 128 --memory 512m --cpus 1
[Service]
Restart=on-failure
[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user start invoices.service
```

Quadlet generates the unit from the .container file; linger starts it at boot.
For non-container tracks use a user service wrapping run-office-agent.sh, with
sandboxing directives (service units only, NOT scopes):

```ini
[Service]
ExecStart=/bin/bash %h/skills/office-agent-sandbox/scripts/run-office-agent.sh --track bwrap --net none --workdir %h/agents/invoices invoices -- python3 agent.py
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=%h/.local/state/office-agents
PrivateTmp=true
MemoryMax=512M
CPUQuota=100%
TasksMax=128
```

No systemd/logind (shared hosting, agent sandboxes): use companion skill
`keeping-background-services-alive`: `bgdaemon.sh start invoices bash
run-office-agent.sh ...` and an every-minute panel-cron ensure-job.

## Packaging payloads (uv preferred)

```bash
uv venv ~/venv
uv pip install --python ~/venv/bin/python -r requirements.txt   # pin versions/lock
# Track A/C/D/E: run '~/venv/bin/python agent.py' as the CMD (absolute interpreter)
# Track B: bake deps into a pinned image (digest), payload mounted read-only
```

## Verification commands (expected results)

```bash
# caps dropped (inside sandbox): CapEff = 0000000000000000
grep CapEff /proc/self/status
# read-only rootfs: "Read-only file system"
touch /should-fail
# net=none: OSError / Network unreachable
python3 -c 'import socket; socket.create_connection(("1.1.1.1",80),3)'
# memory cap enforced: process OOM-killed (exit 137), host unaffected
python3 -c 'bytearray(128*1024*1024)'   # under --memory 64m
# pids cap enforced: fork fails (Resource temporarily unavailable)
# duplicate instance: second wrapper start prints already-running, exit 0
# egress allowlist: allowed host 200; other host 403; private target 403 (SSRF guard)
curl -x http://127.0.0.1:8899 https://api.vendor.com/   # allowed
curl -x http://127.0.0.1:8899 https://evil.example.net/ # 403
```

Track D (unshare): verify UID remap + net only; filesystem isolation is NOT
provided - say so in the report. Track A/E: verify dedicated UID, flock, umask 077,
and that writes stay under $OA_DATA.
````

## 4 · Verification ledger

**Verified (executed & observed here — Debian 10 container, cgroup v1, no systemd/podman/docker/bwrap):**
- `unshare -Ur` rc=0; `unshare -Urn` → egress connect fails (`NET-ISOLATED`); `--mount-proc` fails in this container → probe/wrapper auto-fall back (root-caused, not papered over).
- `uv 0.14.0` installed via pip; `uv venv` created working env; stdlib CSV→JSON office payload runs.
- `setup-runner.sh`: dry-run prints plan; `--apply --no-packages` created user `oatest` (uid 11000) with auto subuid/subgid `100000:65536`; re-apply idempotent.
- `run-office-agent.sh`: `--print-only` argv assertions pass for podman (read-only, cap-drop ALL, no-new-privileges, pids/mem/cpu caps, `--network none`, `:/work:ro`), docker proxy (`host-gateway` + proxy env), bwrap (`--unshare-all --share-net --cap-drop ALL --die-with-parent --new-session`); **live** unshare track wrote `summary.json` and blocked network; **live** plain track ran; duplicate instance → `already-running` rc=0; env-file 0644 rejected rc=2, 0600 accepted and injected.
- `egress-proxy.py`: allowlist unit tests 6/6 (incl. `evil-example.com` suffix-confusion negatives); live HTTP allow→`BACKEND-OK`, deny→403; live HTTPS CONNECT allow→`BACKEND-OK`, deny→403 (logged); SSRF guard blocks loopback target without `--allow-private`.
- Spec lint **13/13 PASS**: name 18 chars/dir-match; description 763/1024; compatibility 214/500; metadata string map; 155 lines < 500; all referenced files exist, one level deep; `bash -n` ×3 and `py_compile` clean.

**Reasoned (primary docs):** rootless prerequisites [[2]], Docker cap delegation [[22]], Quadlet+linger [[12]], Ubuntu 24.04 AppArmor restriction [[31]], seccomp ~44 [[67]], CloudLinux $7/$12/$18 + 30-day trial [[50]], Hostinger no nested virt [[59]], CageFS/LVE no netns [[88]], gVisor overhead [[85]].
**Assumed:** Hostinger promo pricing; exact per-track MB overheads; gVisor syscall count.
**Unverifiable here:** live podman/docker/bwrap execution, cgroup cap enforcement (v1 host), Quadlet boot behavior, real CageFS account — no such hosts available.

**Deferred debt:** `shellcheck` absent (not run); container tracks validated by argv assertions + docs, not live runs; proxy is HTTP/1.1-only (no upstream TLS/HTTP2 forwarding beyond CONNECT); no repo/SSH wrapper in this environment → inline delivery, no Conventional Commits. Final hashes: `SKILL.md 68253c22fe65…`, `probe-host.sh e8ec6a7bebbc…`, `setup-runner.sh 8d1d6b60371d…`, `run-office-agent.sh ef8acd4370fa…`, `egress-proxy.py da1e47cf25c4…`, `host-tracks.md bd8511acbbd5…`, `hardening.md a9f8997576ee…`.

**Install:** place the folder as `~/.claude/skills/office-agent-sandbox/` (personal), `.claude/skills/…` (project), or zip → claude.ai Skills settings / Skills API; directory name must equal `name`. It composes with your earlier `keeping-background-services-alive` skill: this one builds the sandbox, that one keeps it running where systemd/cron don't exist.
