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
