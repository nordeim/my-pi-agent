# Environments: evidence, limits, and sanctioned upgrade paths

Companion to SKILL.md. Read the section matching `scripts/probe-env.sh` output before
promising persistence. Labels: Verified = observed during skill development;
Reasoned = derived from cited docs; Assumed = no public documentation found.

## 1. Agent coding sandboxes (Qwen.ai, Z.ai, code interpreters, E2B-like)

Model: a per-session container/microVM executes tool calls; the provider reaps it on
idle/session end; the filesystem is ephemeral. Detachment works *inside* the sandbox
lifetime only.

- Verified (dev sandbox, Debian 10 container): PID 1 was `python3` (non-reaping ->
  zombies accumulate), no crontab/systemctl/loginctl/tmux, and `/tmp` was wiped
  between tool calls. The ensure-pattern (idempotent `start` each session) is the
  only reliable strategy.
- Reasoned (E2B docs, representative of the class): background commands keep running
  after SDK disconnect, but the default command timeout is 60s (0 disables) and the
  sandbox timeout defaults to 5 minutes with `onTimeout: kill`; `pause` preserves
  RAM+FS including running processes; `autoResume` wakes on next call.
  <https://docs.e2b.dev/commands/background>, <https://docs.e2b.dev/faq/sandbox-lifetime>
- Reasoned: OpenAI Code Interpreter containers expire after ~20 minutes of inactivity
  (<https://vercel.com/i/code-interpreter>); Together code-interpreter sessions last
  60 minutes (<https://www.together.ai/blog/code-interpreter>).
- Reasoned: Qwen-Agent's `code_interpreter` runs in an isolated Docker container
  (<https://github.com/QwenLM/Qwen-Agent>). Qwen Code CLI sandboxing is a different,
  local feature (<https://qwenlm.github.io/qwen-code-docs/en/users/features/sandbox/>).
- Assumed: chat.qwen.ai and z.ai agent environments publish no sandbox-lifetime
  guarantees; treat them as session-scoped with idle reaping. Do not promise 24/7.

Strategy: probe -> idempotent `start` -> `status` every session; write durable output
outside the sandbox; extend timeouts only through the harness API if you control it.

## 2. Hostinger Web/Cloud hosting (CloudLinux + CageFS)

- Reasoned (official): on Web/Cloud plans, scheduled tasks are created via the
  dashboard (hPanel cron); direct crontab editing and fine-grained control are
  VPS-only; background processes count against account CPU/RAM; the dashboard has
  "Stop running processes" under Resource Usage.
  <https://www.hostinger.com/support/which-server-capabilities-are-supported-at-hostinger/>
- Reasoned (official): hPanel -> Advanced -> Cron Jobs; standard five-field cron,
  including every-minute schedules; capture output with `>> log 2>&1`.
  <https://docs.hostinger.com/websites/cron-jobs>
- Reasoned: CloudLinux LVE caps per-account CPU, RAM (PMEM/VMEM), IO, NPROC, EP;
  hitting memory caps kills processes inside the LVE (500/503/508 errors); CageFS
  virtualizes the filesystem/process view.
  <https://massivegrid.com/blog/cloudlinux-cpanel-hosting-lve-limits-explained/>
- Reasoned: cPanel/WHM hosts may run a "Background Process Killer" that terminates
  flagged long-running processes.
  <https://docs.cpanel.net/whm/system-health/background-process-killer/>
- Assumed: Hostinger-specific reaper schedules/policies are not public; expect
  long-running SSH daemons to be terminated at the host's discretion.

Strategy: keep the service tiny and single-instance; respect LVE caps (zombies count
against NPROC). Sanctioned persistence hybrid: an every-minute hPanel cron ensure-job:

```text
* * * * * /bin/bash /home/USER/skills/keeping-background-services-alive/scripts/bgdaemon.sh start monitor /usr/bin/python3 -u /home/USER/app/monitor.py >> /home/USER/cron.log 2>&1
```

Cron relaunches the service if the host reaped it; `start` is a no-op while it runs.
Check the plan's Terms of Service: 24/7 bots/daemons are typically a VPS use case
(Hostinger's own Discord-bot guide targets VPS).

## 3. VPS (Hostinger KVM Ubuntu/Debian, Hostinger CloudLinux VPS, any unprivileged account)

- Reasoned: Hostinger VPS is KVM with full root and OS templates (Ubuntu/Debian, also
  a CloudLinux VPS product). <https://www.hostinger.com/vps-hosting>,
  <https://www.hostinger.com/vps/cloudlinux-hosting>
- Reasoned (logind mechanics): upstream `KillUserProcesses=` defaults to **yes**
  (<https://man7.org/linux/man-pages/man5/logind.conf.5.html>), but Debian ships a
  patched default of **no** (<https://manpages.debian.org/logind.conf.5>), and Arch
  builds `--without-kill-user-processes` (<https://wiki.archlinux.org/title/systemd/User>).
  Ubuntu follows Debian (Reasoned). When yes, logind stops the session's scope cgroup
  at logout: `setsid` does not escape cgroup membership and `nohup` does not block
  TERM/KILL.
- Reasoned: escapes without root: `systemd-run --user --scope <cmd>` moves the process
  under `user@.service` (outside the session scope); `loginctl enable-linger "$USER"`
  keeps the user manager alive after logout and starts it at boot. The polkit action
  `org.freedesktop.login1.set-self-linger` defaults to yes for one's own user
  (systemd 230 announcement), but site policy may restrict it - verify.
  <https://lists.freedesktop.org/archives/systemd-devel/2016-May/036707.html>

Sanctioned upgrades (prefer these when available):

```bash
# A) systemd user service + linger (survives logout AND reboot)
loginctl enable-linger "$USER"
mkdir -p ~/.config/systemd/user
# write ~/.config/systemd/user/monitor.service with ExecStart=..., Restart=on-failure
systemctl --user daemon-reload
systemctl --user enable --now monitor.service

# B) user cron (survives reboot; no root)
crontab -e   # add: @reboot /bin/bash /path/bgdaemon.sh start monitor python3 -u /path/monitor.py

# C) move a one-off out of the session scope (needs a running user manager)
systemd-run --user --scope bash -c 'exec python3 -u /path/monitor.py'
```

`tmux`/`screen` keep interactive sessions alive where KillUserProcesses=no, but they
are not supervisors (no restart-on-crash) and die with the same reapers.

## 4. Mechanics appendix

- SIGHUP paths: kernel -> session leader / foreground process group on terminal
  hangup; interactive bash resends SIGHUP to all jobs when it receives SIGHUP
  (`huponexit` covers normal exits; default off). `setsid` removes the controlling
  terminal; `nohup`'s SIG_IGN survives exec and covers the job-table resend; `disown`
  removes the job-table entry. Source: bash(1) and
  <https://dev.to/superfunicular/my-background-job-survived-exit-and-died-when-the-terminal-closed-sighup-nohup-disown-and-1lkg>
- util-linux `setsid` forks only when already a process-group leader (>= 2.32);
  otherwise it execs in place, so `$!` is the daemon PID only in the latter case.
  <https://www.mankier.com/1/setsid>
- GNU `nohup` redirects tty stdin to an unreadable fd and tty stdout to `nohup.out`
  (0600); explicit `</dev/null` and `>>log 2>&1` are the portable form.
  <https://www.gnu.org/software/coreutils/manual/html_node/nohup-invocation.html>
- Zombies: orphaned processes reparent to PID 1 (or a subreaper); non-init PID 1s
  (python/node) often do not reap -> zombie entries persist until container restart.
  <https://blog.phusion.nl/docker-and-the-pid-1-zombie-reaping-problem/>
- `flock` locks bind to the open file description; the kernel releases them when the
  last fd closes (including SIGKILL) -> no stale-lock cleanup needed.
  <https://unix.stackexchange.com/questions/594027/>
