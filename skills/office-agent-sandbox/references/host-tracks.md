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
