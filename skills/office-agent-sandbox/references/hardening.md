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
