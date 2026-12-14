A Hostinger website environment running CageFS on EL9 is neither a standalone VM nor a full Docker/OCI container—it is a chroot-like virtualized filesystem and kernel-level namespace (CloudLinux LVE) running on a multi-tenant Linux server. [1] (https://bobcares.com/blog/cloudlinux-os-shared-hosting/), [2] (https://massivegrid.com/blog/cloudlinux-cagefs-hosting-security/)

How the Architecture Works

• The Underlying Server (Host): Your account sits on a large enterprise Linux 9 (CloudLinux 9) server—which itself is typically a bare-metal machine or a large cloud VM managed by Hostinger. [1] (https://www.hostinger.com/tutorials/what-is-cloud-hosting/), [2] (https://bobcares.com/blog/cloudlinux-os-shared-hosting/)
• CageFS (Filesystem Isolation): CageFS encapsulates each user into their own virtualized filesystem view. You only see your own home directory and a safe, whitelisted subset of system binaries (/usr/bin, /lib64, etc.), hiding other tenants on the same OS. [1] (https://www.hostinger.com/vps/cloudlinux-hosting), [2] (https://massivegrid.com/blog/cloudlinux-cagefs-hosting-security/)
• LVE (Resource Isolation): CloudLinux Lightweight Virtual Environment (LVE) uses kernel-level cgroups/namespaces to cap your CPU, RAM, I/O, and entry processes so one site cannot crash neighbors—similar in spirit to container resource limits, but without giving you an isolated OS image, root privileges, or custom init/systemd services. [1] (https://blog.technoa5bar.com/2026/10/what-is-cloudlinux-os.html), [2] (https://bobcares.com/blog/cloudlinux-os-shared-hosting/)

Quick Comparison


Feature	Hostinger CageFS (Web/Cloud Hosting)	Container (Docker / Podman)	Virtual Machine (Hostinger VPS)
Isolation Mechanism	Filesystem virtualization (CageFS) + kernel resource caps (LVE)	OS-level namespaces & cgroups with dedicated rootfs	Full hardware virtualization (KVM) with its own kernel
Root / sudo Access	No (non-root user only)	Yes (inside the container)	Yes (full OS root)
Custom System Packages	No (yum/dnf/rpm locked; must compile/extract to ~/)	Yes (via image build)	Yes (full package manager)
Background Daemons	Restricted (no systemd; cron/SSH available)	Yes (container entrypoint/supervisor)	Yes (full systemd)

# https://share.google/aimode/KxeoqtDJYLoWjqewV

Yes—every unlocked binary, shared library, and system utility you see inside CageFS is bind-mounted directly from the underlying host OS. There is no separate OS image, virtual disk, or secondary kernel running for your account.

How CageFS Maps the Host OS

• Read-Only Bind Mounts (/usr, /bin, /lib64): CageFS creates a virtual directory skeleton on the host (typically under /usr/share/cagefs-skeleton) and uses Linux bind mounts to expose selected read-only directories from the host's base CloudLinux 9 OS into your session. When you run /usr/bin/python3 or /usr/bin/ls, you are executing the exact same ELF binary on the host's disk as every other user on that server.
• Per-User Private Mounts (/home, /tmp, /var/tmp): Your home directory (~/) and /tmp are bind-mounted specifically to your user's private directories on the host, so other tenants cannot see your files and vice versa.
• Filtered Virtual Filesystems (/proc, /etc): CageFS mounts a restricted /proc (via hidepid) so ps aux only shows processes belonging to your Linux UID, and exposes a sanitized /etc/passwd containing only your user and essential system accounts.
• Shared Host Daemons: Background services like LiteSpeed/Apache, MariaDB/MySQL, Cron, and SSHD run directly on the host OS and drop privileges to your UID (via suEXEC / lsphp / PAM LVE) when serving your site or handling your SSH session.

Practical Takeaway

Because those directories are read-only bind mounts from the host, you cannot write to /usr, /lib64, or /etc, nor can you register system services. Any custom binary or shared library you unpack into ~/bin or ~/lib runs directly on the host's Linux kernel—which is why binaries compiled for RHEL 9 / EL9 (x86_64) work natively as long as you point PATH and LD_LIBRARY_PATH to your home directory.

# https://share.google/aimode/iOa6of3B2iFAaQPlR

Yes—Hostinger manages all base OS security, kernel patching, and system-level software updates, while you are solely responsible for patching and securing anything inside your home directory (~/).

Responsibility Breakdown


Layer	Managed By	What This Covers
Base OS & Kernel	Hostinger	CloudLinux 9 kernel updates (often live-patched via KernelCare), glibc, OpenSSL, SSHD, LiteSpeed/Apache, and shared MariaDB servers.
User Binaries (~/bin, ~/lib)	You	Any standalone binaries, extracted RPM/DEB libraries, or compiled tools you placed in your home directory—Hostinger's dnf/yum updates never touch ~/.
App Runtimes & Packages	You	Python virtual environments (venv), pip packages, node_modules, Composer dependencies, and PHP/WordPress plugins or themes.
File Permissions & Secrets	You	Securing .env files, API keys, database credentials, and ensuring sensitive scripts/configs in ~/ are chmod 600 or 700 (especially against world-readable access or web-root exposure).


Two Important Caveats for ~/bin & ~/lib

• ABI Compatibility Across Host Updates: When Hostinger updates base libraries like glibc on the host OS, forward compatibility is usually preserved, though major OS upgrades (e.g., an eventual move from EL9 to EL10) could require rebuilding or re-extracting your custom binaries.
• No Automatic CVE Alerts: Because your custom binaries in ~/bin and ~/lib sit outside the host's package manager (rpm database), standard security scanners won't track them—you'll need to manually monitor releases for critical tools (like custom database engines or network utilities) and replace them when security patches drop.

# https://share.google/aimode/tsKLLwp97eZshNwIv

On Hostinger’s CageFS/EL9 hosting, you can bind an application to any unprivileged high port (1024–65535) locally (127.0.0.1), because CageFS does not isolate the network stack—you share the host OS’s network namespace and firewall.

How Hostinger Controls Port Binding & Traffic

• Privileged Ports (1–1023) Are Blocked by the Linux Kernel: Because you run as a standard non-root UID without CAP_NET_BIND_SERVICE, the Linux kernel immediately rejects any attempt to bind to ports below 1024 (like 80 or 443) with EACCES (Permission denied).
• Shared Local Loopback (127.0.0.1) & Port Collisions: Since all CageFS users on that physical/virtual host share the same network namespace, binding to a port above 1023 (e.g., 8080, 5432, 3000) works on a first-come, first-served basis. If another tenant or host daemon is already listening on port 8080, your bind() call fails with EADDRINUSE (Address already in use), and any process on the host can technically reach 127.0.0.1:<port> unless your app enforces authentication or uses a Unix domain socket inside ~/.
• External Firewall Blocks Inbound High Ports: Even if your app binds to 0.0.0.0:8080, Hostinger’s host-level firewall (nftables/iptables and edge network ACLs) drops all unsolicited external inbound traffic except standard managed ports (such as 80, 443, 21, 22/65002, and mail/MySQL ports where applicable). You cannot open custom inbound TCP/UDP ports in shared/cloud hPanel plans.
• LVE Process & Memory Limits Still Apply: Any long-running process listening on a high port runs inside your CloudLinux LVE container, meaning it counts toward your Entry Processes (EP), Number of Processes (NPROC), CPU, and RAM quotas—and may be killed by Hostinger’s process reaper if it exceeds idle or resource thresholds.

Best Practices for Services in CageFS

• Prefer Unix Domain Sockets (~/app.sock) over TCP Ports: Where supported (such as PostgreSQL, Gunicorn, Uvicorn, or PHP-FPM), binding to a socket file inside ~/tmp/ with chmod 600 avoids port collisions with other tenants and prevents local users on 127.0.0.1 from connecting to your service.
• Expose Externally via Reverse Proxy or Outbound Tunnel: To serve external HTTP traffic, proxy requests from LiteSpeed/Apache (via .htaccess RewriteRule ... [P] or hPanel’s Node.js/Python app manager) to your local port, or initiate an outbound tunnel (like Cloudflare Tunnel) since outbound connections are permitted.

# https://share.google/aimode/qz4FiWXgVG9sLds3J

To keep rootless PostgreSQL and Redis running inside CageFS without systemd or root access, use a cron-based watchdog script (crontab -e) that runs every 1–2 minutes to check process health and restart them if they exit or get reaped.
Because Hostinger's shared/cloud hosting lacks systemd --user persistence across SSH logouts and periodically terminates idle or resource-heavy user processes, a scheduled health-check script is the most reliable mechanism available.

1. Create a Watchdog Script (~/bin/watchdog.sh)

Write an idempotent shell script that checks whether PostgreSQL and Redis are actively accepting connections (not just checking PID files, which go stale after an OOM or host kill) and restarts them cleanly in the background.
bash
#!/usr/bin/env bash
export PATH="$HOME/bin:$HOME/pgsql/bin:/usr/local/bin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$HOME/lib:$HOME/pgsql/lib:$LD_LIBRARY_PATH"

LOG_FILE="$HOME/logs/watchdog.log"
mkdir -p "$HOME/logs" "$HOME/tmp"

# --- 1. Check & Restart PostgreSQL (via Unix Socket) ---
PGDATA="$HOME/pgdata"
PGSOCK="$HOME/tmp"

if ! pg_isready -h "$PGSOCK" -q; then
    echo "[$(date -Is)] Postgres down. Starting..." >> "$LOG_FILE"
    rm -f "$PGDATA/postmaster.pid"
    pg_ctl -D "$PGDATA" -l "$HOME/logs/postgres.log" -o "-k $PGSOCK -h ''" start >> "$LOG_FILE" 2>&1
fi

# --- 2. Check & Restart Redis (via Unix Socket) ---
REDIS_CONF="$HOME/redis/redis.conf"
REDIS_SOCK="$HOME/tmp/redis.sock"

if ! redis-cli -s "$REDIS_SOCK" ping >/dev/null 2>&1; then
    echo "[$(date -Is)] Redis down. Starting..." >> "$LOG_FILE"
    nohup redis-server "$REDIS_CONF" --daemonize yes --unixsocket "$REDIS_SOCK" --unixsocketperm 700 --port 0 --logfile "$HOME/logs/redis.log" >> "$LOG_FILE" 2>&1
fi
Use code with caution.
Make the script executable:
bash
chmod 700 ~/bin/watchdog.sh
Use code with caution.

2. Schedule It via User Crontab

In CageFS, you do not have access to /etc/cron.d/; instead, configure your user crontab via SSH (crontab -e) or hPanel's Cron Jobs menu:
cron
* * * * * /usr/bin/flock -n /tmp/watchdog.lock $HOME/bin/watchdog.sh
Use code with caution.
• Why flock -n matters: Using flock prevents overlapping watchdog runs if PostgreSQL takes longer than 60 seconds to perform crash recovery after an abrupt host kill.
• Why -h '' / --port 0 matters: Binding strictly to Unix domain sockets inside ~/tmp (chmod 700) avoids port conflicts with other tenants on 127.0.0.1 and prevents local neighbors from probing your database ports.

3. Caveats on CageFS Process Survival

• LVE Memory & NPROC Caps: Each PostgreSQL worker connection and Redis background save (BGSAVE fork) consumes LVE RAM and process slots (NPROC). Set conservative memory limits (shared_buffers = 64MB in postgresql.conf, maxmemory 64mb in redis.conf) so the host OOM killer doesn't repeatedly reap them.
• Crash Recovery on Unclean Kills: If the host kills postgres with SIGKILL, PostgreSQL will automatically replay its WAL (Write-Ahead Log) on the next startup—avoid deleting pg_wal files during recovery, and only remove stale postmaster.pid files if pg_isready confirms no postgres process is alive.
• Host Reboots: Standard crontab entries persist across Hostinger server reboots and will automatically bring both services back up within 60 seconds of the host coming online.

# https://share.google/aimode/tqatUg34ApvjigO8l
