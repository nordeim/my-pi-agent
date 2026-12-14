---
name: ledgersg-hostinger-vps-deployment
description: Deploy LedgerSG (Django 6 API + Next.js 16 web + rootless PostgreSQL 17 + Redis) onto the Hostinger shared VPS (us-bos-web1510, CageFS, no root) and verify it with the full test battery — from SSH recon through PG/Redis/Node installation, schema load, env wiring, services, demo substrate, pytest/vitest/rls_smoke/e2e gates, VPS cleanup, and the final status report. Every workaround for this host's quirks (dead loopback TCP, blocked port 6379, no gcc, 64-CPU worker-farm EAGAIN, thread limits, host freezes) is validated in the exact form given here.
read_when:
  - Deploying ledgersg to the Hostinger VPS (194.164.64.163) by SSH
  - Rebuilding/repairing the VPS deployment after a host freeze or daemon death
  - Installing rootless PostgreSQL 17 / Redis / Node on a no-root RHEL9-family shared host
  - Diagnosing "connection refused" to a process that is plainly listening (loopback is down)
  - Diagnosing pthread_create EAGAIN / worker SIGABRT from Chromium, ruff, or Next on this host
  - Running the ledgersg test matrix (pytest/vitest/rls_smoke/e2e) on the VPS
  - Cleaning up old binary/data trees and re-linking ~/bin + ~/.profile on the VPS
allowed-tools: Bash(ssh:*), Bash(scp:*), Bash(bash /tmp/step*.sh:*), Bash(python3 -c:*), Bash(curl:*), Bash(git:*)
---

# LedgerSG — Hostinger VPS Deployment SKILL

This skill distills one complete, executed deployment (2026-12-13, repo
`nordeim/ledgersg` @ `2fb03f39`, on top of P205 `2e3c1a2d`) so a future
agent can replicate it **without re-deriving every workaround the hard
way**. Read §0 first — this host breaks the assumptions every stock
runbook (including this repo's own `docs/DEPLOYMENT.md` §1–§11 and the
z-dev-sandbox SKILL) makes. §1–§4 are the validated procedure in order.
§5 is survival operations. §6 is the lessons/anti-patterns register.
The Appendix carries copy-pasteable installer scripts for every
third-party binary (PostgreSQL RPMs, contrib, zig, Redis, Node).

**End state this skill produces:** rootless PG 17 cluster `~/pgdata`
(socket `~/pgrun`, DBs `ledgersg_dev` + `test_ledgersg_dev`, schema
42 objects / 141 policies each) · Redis 7.2.5 on authenticated TCP
:16379 · backend venv (Django 6.0.10) · Node **v24.24.0** in `~/node24`
via `~/bin` symlinks · API on :8000 (role `ledgersg`) and :8001 (role
`ledgersg_app`) · web dev server :3000 · demo substrate bootstrapped ·
pytest **3594/3594**, vitest **1312/1312**, rls_smoke **17/17**, ruff/
tsc/eslint clean · e2e partially blocked by the cage thread limit
(§11.1) · cleaned `~/bin` + `~/.profile` · report at
`~/codebase_deployment_and_testing_status.md`.

**Access:** `ssh -p 65002 -i ~/.ssh/id_ed25519-host-jp890 u413004886@194.164.64.163`
(workstation-side key path; adjust to yours). Public IP = `194.164.64.163`
— in this skill `$PUBIP` means that address.

---

## 0. The environment, as discovered (read this before touching anything)

The target is **not a normal Linux VPS**. It is Hostinger *shared*
hosting with CageFS user virtualisation. Everything below was measured
live; each item maps to a compromise later in the procedure.

### 0.1 Identity of the box

- Hostname `us-bos-web1510.main-hosting.eu`, kernel
  `5.14.0-687.66.2.el9_8.x86_64` (RHEL 9 / CloudLinux 9 userland). There
  is **no `/etc/os-release`** readable from inside the cage.
- **No root, no sudo assumed.** No `systemctl`, no `cron`/`crontab`
  binary (only a CageFS `__crontab` alias that doesn't work
  non-interactively), no `at`. Nothing can be made reboot-persistent
  by service managers — services are started by hand and documented.
- `~/bin` is on PATH (via `~/.profile`) and holds user-installed tools:
  `node`/`npm`/`npx`/`pnpm`/`pnpx`, `bun`/`bunx`, `uv`/`uvx`, `python`/
  `python3` (uv CPython 3.13), `busybox` (with `xz`/`unxz` applets),
  and PostgreSQL client/server binaries symlinked from the extracted
  RPM tree at `~/pgsql`.
- `~/.profile` prints a Hostinger logo banner + load on every login,
  sources `~/.bashrc`, and activates `~/.venv` (the operator venv —
  **not** the backend venv). `.bash_history` etc. are operator files;
  don't delete them during cleanup.
- Disk is effectively unbounded (`/dev/sda4` 21T, 51% used host-wide)
  but quota/cage pressure manifests as **CPU/thread starvation**, not
  disk-full. Host load runs **25–35 continuously** from other tenants.
- `/tmp` is **`noexec`** — compiled test binaries in `/tmp` cannot run
  (`Permission denied`). Build in `$HOME`.
- `/proc/net/tcp` is not readable (`Operation not permitted`);
  `ss -ltnp` shows nothing useful. Probe ports with real clients.

### 0.2 The five quirks that change everything

1. **Loopback TCP is dead.** Binding `127.0.0.1` succeeds; *connecting*
   to `127.0.0.1`/`::1`/`localhost` always gets `ECONNREFUSED` — even
   from the same process to its own listener (proven with a threaded
   Python socket self-test). **Consequence:** everything defaults to
   Unix sockets (PostgreSQL) or the **public-IP hairpin**: bind
   `0.0.0.0`, connect via `$PUBIP`. Hairpin TCP works reliably in-box.
   The repo's canonical-host rule then means: page origin and API
   origin must both use the `$PUBIP` hostname form (never mix
   `localhost` page with `$PUBIP` API — the SameSite refresh cookie
   breaks, exactly the P127 trap).
2. **Port 6379 is blocked by the cage.** A Redis listener reports
   "Ready to accept connections" yet connects are refused; the same
   binary on **16379** works instantly. Assume well-known service
   ports (6379 at least) are deny-listed; pick high ports.
3. **Inbound internet → non-standard ports is firewalled.** In-box
   curls to `$PUBIP:8000/3000` return 200/307 while identical curls
   from the operator workstation time out (SSH :65002 works from
   outside). Public exposure therefore requires the Apache domain
   proxy on 80/443 (`~/domains/<domain>/public_html` exists) — a
   deliberate later step, not part of the bare deployment.
4. **No C compiler named `gcc`/`cc`/`clang`.** `g++` (GCC 11.5) and
   `make` exist. `g++ -x c` compiles simple C but **breaks Redis's
   Lua deps build** (`lua.o: stray '\177'`). Validated fix: download
   **zig** and build with `zig cc` sequentially (`-j1`) — parallel
   zig builds die with `error: SystemResources`.
5. **64 CPUs are visible, and thread/process creation is rationed.**
   Stock tooling sizes worker farms from CPU count (Next.js, ruff/
   rayon, vitest forks, Chromium) and then dies:
   `spawn … EAGAIN`, `pthread_create: Resource temporarily
   unavailable (11)`, rayon `ThreadPoolBuildError … WouldBlock`,
   worker `SIGABRT`. The universal fix is **CPU affinity**:
   `taskset -c 0,1 <cmd>` (Node's `availableParallelism()` and
   rayon's pool both honour affinity). Expect to wrap *every*
   heavyweight tool invocation this way.

### 0.3 Stability characteristics (plan for them, don't fight them)

- The host **froze for ~50 minutes** once mid-session: SSH still
  completed TCP+auth but the session channel was closed immediately,
  and HTTP timed out. It recovered on its own. During freezes,
  PostgreSQL died (`could not fork … Resource temporarily
  unavailable` in its log) and had to be restarted.
- Daemons (PG, backends, web) get killed again under browser/test
  thread storms. **All state on disk survives** (DBs, configs,
  uploads). Recovery = re-run the §5 restart script; verify with
  in-box curls. Do not hammer SSH during a freeze (rapid sessions
  make throttling worse) — wait 3–5 minutes between attempts.
- Duplicate dev servers are poison: a second `next dev` (e.g.
  Playwright's `webServer` launching its own) corrupts the shared
  `.next` cache (constant recompile spin at 85% CPU). If web hangs
  spinning, `rm -rf .next` and restart **one** instance.

### 0.4 What this host does give you

`curl`, `tar` + busybox `xz`, `make`, `g++`, `python3` 3.13 (uv),
`uv`, `node` (user-installed), `bun`, `pnpm`, git, and excellent
internet access (PyPI, nodejs.org, postgresql.org, download.redis.io,
ziglang.org all reachable). RPMs can be extracted without
`rpm2cpio`/`cpio` via busybox or Python (`rpmfile` + `zstandard` —
Appendix A.1). Node tarballs are `.tar.xz` (Python `tarfile` `r:xz`
works; `zstd` does **not** — see Appendix A.4).

---

## 1. Architecture decisions (and why each is forced)

| # | Decision | Forced by |
|---|----------|-----------|
| 1 | Dedicated PG cluster `~/pgdata` :5432, socket `~/pgrun`; pre-existing stopped `~/pgdata2`:5433 left alone (deleted only in cleanup) | Docs assume :5432; `pgdata2` state unknown |
| 2 | PostgreSQL via **Unix socket** (`DB_HOST=~/pgrun`) everywhere | Quirk 1 (loopback dead) |
| 3 | Redis TCP **:16379 + `requirepass`** (password `~/.redis_pass`, mode 600), `REDIS_URL=redis://:***@$PUBIP:16379/0` | Quirk 2 (6379 blocked); a `unix://` REDIS_URL breaks Celery (`celery.backends.unix` doesn't exist; a test asserts broker `startswith redis://`) |
| 4 | Redis built with **`zig cc`**, `make -j1`, `MALLOC=libc` | Quirk 4 (no gcc; g++ breaks Lua deps; parallel zig → SystemResources) |
| 5 | Node **v24.x** in `~/node24`, linked from `~/bin` | Node 26 breaks one vitest file (`localStorage` shadowed by Node's experimental storage global); canonical sandbox is Node 24 |
| 6 | Servers bind `0.0.0.0`, clients use `$PUBIP` | Quirk 1 (hairpin is the only TCP path) |
| 7 | Next dev with **`--webpack`** (never Turbopack here) | Turbopack inotify watcher dies in CageFS (`SendError` in notify inotify) |
| 8 | **Everything heavy under `taskset -c 0,1`** | Quirk 5 (worker-farm EAGAIN) |
| 9 | Dev-path serving (runserver + `next dev`), production hardening deferred | No systemd/nginx/root; matches repo's verified dev deployment + e2e runner expectations. Production path (gunicorn, `build:server`, Apache proxy) is §5.3 |
| 10 | Four host-adaptation patches, VPS copy only (§8) | Hardcoded `localhost`/`127.0.0.1` in settings/tests/config — all unreachable here |

Canonical-host rule for this deployment: **everything is `$PUBIP`** —
`NEXT_PUBLIC_API_URL=http://$PUBIP:8000`, `CORS_ALLOWED_ORIGINS=http://$PUBIP:3000`,
`INVITATION_WEB_URL`/`WEBAUTHN_ORIGIN=http://$PUBIP:3000`,
`ALLOWED_HOSTS` includes `$PUBIP`, Playwright `PLAYWRIGHT_BASE_URL=http://$PUBIP:3000`.

---

## 2. Phase 0 — Recon (never skip; 5 minutes)

Run over SSH and record the answers before installing anything:

```bash
ssh -p 65002 -i <key> u413004886@$PUBIP   # adjust host/user to yours
export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"
hostname; uname -a; uptime
cat ~/.profile
ls ~/bin
node --version; npm --version; pnpm --version; bun --version
uv --version; python3 --version; pip --version
which gcc cc clang make g++ curl tar redis-server psql pg_ctl  # expect: no gcc/cc/clang/redis
ls ~/pgsql/usr/pgsql-17/bin/psql && psql --version
pg_ctl -D ~/pgdata2 status   # may be "no server running" with a stale socket — that's data, not a blocker
cd ~/ledgersg && git log --oneline -3 && git status --short
```

**Loopback probe** (the single most important recon test — proves
Quirk 1 on your host before you build on sand):

```bash
python3 - <<'PY'
import socket, threading
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 18101)); s.listen(1)          # bind succeeds...
threading.Thread(target=lambda: s.accept(), daemon=True).start()
try:
    socket.create_connection(("127.0.0.1", 18101), timeout=3)
    print("loopback OK (normal host — stock runbook applies)")
except OSError as e:
    print("loopback BROKEN:", e)                    # on this cage: Connection refused
PY
```

If loopback works on your host, you may follow `docs/DEPLOYMENT.md`
directly and skip the socket/public-IP adaptations. If it's broken,
continue with this skill exactly.

**Working method for all subsequent steps:** never inline long
scripts into `ssh '…'` quoting (it *will* mangle quotes — we lost a
pytest launch to that). Write the script locally, `scp` it to
`/tmp/stepN.sh`, run `bash /tmp/stepN.sh`. Long jobs (pip installs,
test suites) run as `nohup … > /tmp/<job>.log 2>&1 &` on the VPS and
are polled via their logs.

---

## 3. Phase 1 — Refresh the codebase

```bash
cd ~/ledgersg
git remote -v                 # expect origin https://github.com/nordeim/ledgersg.git (or SSH form)
git pull --ff-only
git log --oneline -3          # record the deployed commit for the final report
git status --short            # must be clean before you start (patches are added by YOU later, §8)
```

Read, in the pulled tree: `AGENTS.md` (current-status header),
`CLAUDE.md`, `docs/DEPLOYMENT.md` (§0 production-vs-dev table, §3–§9),
`docs/ledgersg-dev-sandbox-setup-and-configation_SKILL.md` (the three
conventions: test DB name, `ledgersg_app` password, `LOG_DIR`), and
`docs/session_412.md` (the test matrix this deployment must reproduce).

## 4. Phase 2 — PostgreSQL 17 (rootless, dedicated cluster, socket-only)

Binaries live in a user-owned RPM extraction at `~/pgsql` (PGDG EL9
RPMs unpacked with busybox-python `extract_rpm.py`). If `~/pgsql` is
absent, install it with Appendix A.1/A.2 first. **First check the
contrib extensions** — a plain server/client/libs extraction lacks
them, and the schema load dies at line 58:

```bash
export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"
ls ~/pgsql/usr/pgsql-17/share/extension/ | grep -E "pg_trgm|btree_gist|pgcrypto"
# empty → install postgresql17-contrib for YOUR server minor (we used
# 17.4-1PGDG.rhel9 for a 17.4 server) — Appendix A.1. Extract it with
# rpmfile+zstandard; the repo-era extract_rpm.py fails on PGDG's
# zstd-payload RPMs ("Could not find cpio magic string").
```

Initialise the dedicated cluster (empty dir only — `initdb` refuses a
non-empty target, and pre-creating `pgdata/log` is the classic own-goal):

```bash
export LD_LIBRARY_PATH="$HOME/pgsql/usr/lib/x86_64-linux-gnu:$HOME/pgsql/usr/lib:$HOME/pgsql/usr/pgsql-17/lib:${LD_LIBRARY_PATH:-}"
rm -f ~/pgdata/postmaster.pid            # stale pid from a dead cluster, if any
mkdir -p ~/pgdata ~/pgrun
initdb -D ~/pgdata -U "$USER" --auth-local=trust --auth-host=scram-sha-256
mkdir -p ~/pgdata/log     # AFTER initdb succeeds
cat >> ~/pgdata/postgresql.conf <<'EOF'

listen_addresses = '127.0.0.1'
port = 5432
unix_socket_directories = '/home/u413004886/pgrun'
shared_buffers = 128MB
huge_pages = off
work_mem = 8MB
maintenance_work_mem = 32MB
max_connections = 50
log_directory = '/home/u413004886/pgdata/log'
logging_collector = on
EOF
pg_ctl -D ~/pgdata -l ~/pgdata/server.log start
psql -h ~/pgrun -p 5432 -U "$USER" -d postgres -Atc "SELECT version();"
```

Note the superuser is your Unix user (no password, `trust` on the
socket). TCP `127.0.0.1:5432` will refuse connections (Quirk 1) —
**use `-h ~/pgrun` for all superuser/admin psql**. `pg_hba.conf` local
lines are `trust`, host lines `scram-sha-256`.

Roles, databases, schema (schema file is the source of truth — never
`makemigrations`, never `manage.py migrate`):

```bash
PSQL="psql -h $HOME/pgrun -p 5432 -U $USER -d postgres"
$PSQL -c "CREATE ROLE ledgersg WITH LOGIN PASSWORD 'ledgersg_secret_to_change' SUPERUSER;"
for db in ledgersg_dev test_ledgersg_dev; do
  $PSQL -c "CREATE DATABASE $db OWNER ledgersg;"
done
cd ~/ledgersg/apps/backend
for db in ledgersg_dev test_ledgersg_dev; do
  psql -h "$HOME/pgrun" -p 5432 -U ledgersg -d "$db" -v ON_ERROR_STOP=1 \
    --set=app_password=CHANGE_ME_IN_PRODUCTION -f database_schema.sql \
    > "/tmp/schema_$db.log" 2>&1 || tail -5 "/tmp/schema_$db.log"
  psql -h "$HOME/pgrun" -U ledgersg -d "$db" -Atc "SELECT 'objects='||count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('core','coa','gst','journal','invoicing','banking','audit') AND c.relkind IN ('r','v');"
  psql -h "$HOME/pgrun" -U ledgersg -d "$db" -Atc "SELECT 'policies='||count(*) FROM pg_policies;"
done
# Expected on the validated tree: objects=42, policies=141 on BOTH databases.
```

Why `--set=app_password=…`: schema v1.2.23+ creates `ledgersg_app`
NOLOGIN with no placeholder password; the psql variable is the
bootstrap seam that gives it `LOGIN` + the documented dev password
(thirteen RLS tests connect with exactly that password). The §1
fresh-load path `DROP … CASCADE`s the seven schemas — only ever run
it against empty/disposable DBs (both of ours were brand new).

## 5. Phase 3 — Redis 7.2.5 via zig cc, on :16379 with auth

```bash
# 1) zig (bundled C compiler) — Appendix A.3 for the download/extract.
# 2) build Redis SEQUENTIALLY (parallel zig builds die: SystemResources)
mkdir -p ~/redis-build3 ~/redis/root/usr/bin ~/redis/data
cd ~/redis-build3 && tar xzf ~/redis-build2/redis-7.2.5.tar.gz  # or download.redis.io/releases/redis-7.2.5.tar.gz
cd redis-7.2.5
export ZIG_LOCAL_CACHE_DIR="$HOME/.cache/zig-local"
make -j1 CC="$HOME/zig/zig cc" MALLOC=libc redis-server   # ~3-6 min; BUILD_EXIT=0 in log
cp src/redis-server ~/redis/root/usr/bin/
```

Do **not** substitute `CC="g++ -x c"` (breaks Lua deps — §6) and do
not build with `-j2` under zig. `MALLOC=libc` avoids jemalloc's
configure step under zig cc.

Start it (password generated once, stored mode-600 at `~/.redis_pass`):

```bash
python3 -c "import secrets; open('/home/u413004886/.redis_pass','w').write(secrets.token_urlsafe(24))"; chmod 600 ~/.redis_pass
~/redis/root/usr/bin/redis-server --port 16379 --bind 0.0.0.0 --protected-mode no \
  --requirepass "$(cat ~/.redis_pass)" --daemonize yes --dir ~/redis/data \
  --save '' --appendonly no --pidfile ~/redis/redis.pid --logfile ~/redis/redis.log
```

Verify over RESP by hand (no `redis-cli` is built) — Appendix A.6 has
the snippet; expect `AUTH +OK`, `PING +PONG`, `SELECT +OK`. If
`:16379` also refuses, you're on a variant cage — probe a few high
ports with the Appendix A.6 script and use the first that answers.

## 6. Phase 4 — Node 24 in `~/node24`, linked from `~/bin`

Use Node **24.x**, not 26 (one vitest file fails under 26 — §6
pitfalls). Install/update procedure (Appendix A.4 has the full
script): download `node-v<pver>-linux-x64.tar.xz` from nodejs.org,
`uv pip install zstandard`, extract with Python `tarfile` (`r:xz` —
the tarball is XZ; the `zstandard` path in the snippet will fail with
`Unknown frame descriptor`, that's expected), stage it, verify the
staged binary, **then** swap directories so `~/node24` always points
at a working install:

```bash
mv ~/node24 ~/node24.old && mv ~/node24-new/node-v<pver>-linux-x64 ~/node24
ln -sf ~/node24/bin/node ~/bin/node; ln -sf ~/node24/bin/npm ~/bin/npm
ln -sf ~/node24/bin/npx ~/bin/npx;  ln -sf ~/node24/bin/corepack ~/bin/corepack
bash -lc 'node --version; npm --version'     # fresh login shell: v24.x / 11.x
rm -rf ~/node24.old ~/node-v<pver>-linux-x64.tar.xz
```

Also (re)link the PG tools into `~/bin` — the pre-existing links
point at a nonexistent `usr/lib/postgresql/17/bin/` path:

```bash
rm -f ~/bin/\*
for f in ~/pgsql/usr/pgsql-17/bin/*; do ln -sf "$f" ~/bin/"$(basename "$f")"; done
find ~/bin -maxdepth 1 -type l ! -exec test -e {} \; -print   # expect: no broken links
```

---

## 7. Phase 5 — Environment files

Backend: copy `.env.example` → `.env` if absent, then set exactly
these (a Python one-shot is in Appendix A.8's sibling snippet in the
validated run — pattern: regex-replace each `KEY=` line):

| Key | Value on this host | Why |
|-----|--------------------|-----|
| `SECRET_KEY` | random `token_urlsafe(48)` if still the placeholder | production boot gate; dev settings override it anyway, but never ship the placeholder |
| `DB_HOST` | `/home/u413004886/pgrun` (socket dir) | Quirk 1 |
| `DB_PORT` | `5432` | socket filename embeds the port |
| `DB_NAME`/`DB_USER`/`DB_PASSWORD` | `ledgersg_dev` / `ledgersg` / `ledgersg_secret_to_change` | §4 |
| `REDIS_URL` | `redis://:<pass>@194.164.64.163:16379/0` | §5 (password from `~/.redis_pass`) |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,194.164.64.163` | needed by patch §8 Patch 1 |
| `CORS_ALLOWED_ORIGINS` | `http://194.164.64.163:3000,http://localhost:3000` | canonical-host rule |
| `INVITATION_WEB_URL`, `WEBAUTHN_ORIGIN` | `http://194.164.64.163:3000` | email-claim links / ceremony origin |
| `WEBAUTHN_RP_ID` | `194.164.64.163` | placeholder — passkeys need HTTPS; will stay dead on plain HTTP |
| `DEBUG_TOOLBAR` | `false` | dev-only noise on a shared host |
| `LOG_DIR` | **leave `/var/log/ledgersg`** | a test asserts the documented default (sandbox SKILL convention 3) |

Web: `cp apps/web/.env.example apps/web/.env.local`, then
`NEXT_PUBLIC_API_URL=http://194.164.64.163:8000`,
`NEXT_OUTPUT_MODE=standalone`.

## 8. Phase 6 — The four host-adaptation patches (VPS copy only)

These are the *only* code changes; `git status` should show exactly
these four files modified (plus untracked `.env*`/venv/node_modules).
Upstreaming #1+#2 as env seams is recommended; do not commit them
blindly to the repo.

**Patch 1 — `apps/backend/config/settings/development.py`:** the
module hardcodes `ALLOWED_HOSTS = ["localhost", "127.0.0.1"]` after
the star import, silently ignoring the env. Replace that one line
(note: the module imports decouple as `_cors_config`, no `Csv`):

```python
ALLOWED_HOSTS = [
    h.strip()
    for h in _cors_config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")
    if h.strip()
]  # host-adaptation: env-driven on this VPS (services via public IP)
```

(Wrap it — the one-liner version trips the tree's E501 lint gate,
which is itself a test.)

**Patch 2 — `apps/backend/config/settings/testing.py`:** cache
`LOCATION` hardcodes `redis://localhost:6379/1`. Replace with an
env seam (default unchanged):

```python
"LOCATION": config(
    "TEST_REDIS_URL", default="redis://localhost:6379/1"
),  # host-adaptation: Redis URL on this VPS via TEST_REDIS_URL
```

Run pytest with `TEST_REDIS_URL=redis://:<pass>@194.164.64.163:16379/1`.

**Patch 3 — live-DB test DSNs (5 files):** replace
`host=127.0.0.1 port=5432` with
`host=/home/u413004886/pgrun port=5432` in
`tests/security/test_beat_rls_discovery_p174.py`,
`test_mfa_rls_select_policies_p160.py`, `test_lister_default_rung_p177.py`,
`test_mfa_rls_write_policies_p147.py`,
`tests/gst/test_reminder_rls_p177.py`.
(Assertions untouched; only the transport changes.)

**Patch 4 — `apps/web/playwright.config.ts`:** `webServer.url` must
honour the env base URL or Playwright never reuses the running
server (its probe to `localhost:3000` always fails here):

```ts
url: process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000",  // host-adaptation
```

Do **not** add `launchOptions` to this file: the validated
best-known config is the stock one + headless shell, no args (§11.1).

## 9. Phase 7 — Installs (background, then poll logs)

```bash
# Backend venv (Python 3.13 from ~/bin)
cd ~/ledgersg/apps/backend
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"     # Django 6.0.10 etc. — log to /tmp/venv-install.log
.venv/bin/python -c "import django; print(django.__version__)"
.venv/bin/python manage.py check      # expect: 1 warning (django_ratelimit RedisCache note) — that's clean here

# Web
cd ~/ledgersg/apps/web && npm install  # lockfile is package-lock.json → npm, not pnpm; expect "0 vulnerabilities"
```

Run both as nohup background jobs with logs (they take minutes under
cage load) and poll. If pip stalls, it's the network/load — wait,
don't relaunch duplicates.

## 10. Phase 8 — Services + demo substrate

Start order: Redis (§5) → backend :8000 → backend :8001 → web.
Use the repo's `scripts/daemonize.py` (double-fork + setsid — a bare
`nohup … &` gets reaped with the SSH session on this host class):

```bash
export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"
cd ~/ledgersg/apps/backend
python3 ~/ledgersg/scripts/daemonize.py backend /tmp/backend.log "$PWD" \
  /usr/bin/bash -lc 'exec .venv/bin/python manage.py runserver 0.0.0.0:8000 --noreload'
# :8001 serves as ledgersg_app for rls_smoke (env overrides beat .env values):
python3 ~/ledgersg/scripts/daemonize.py backend8001 /tmp/backend-8001.log "$PWD" \
  /usr/bin/bash -lc 'export DB_USER=ledgersg_app DB_PASSWORD=CHANGE_ME_IN_PRODUCTION DB_HOST=/home/u413004886/pgrun DB_PORT=5432; exec .venv/bin/python manage.py runserver 0.0.0.0:8001 --noreload'

cd ~/ledgersg/apps/web
python3 ~/ledgersg/scripts/daemonize.py web /tmp/web.log "$PWD" \
  /usr/bin/bash -lc 'exec taskset -c 0,1 npm run dev -- --webpack -H 0.0.0.0 -p 3000'
```

Verify **in-box** (workstation curls to these ports are firewalled —
§0.2.3):

```bash
curl -s http://194.164.64.163:8000/api/v1/health/   # {"status":"healthy","database":"connected",...}
curl -s -o /dev/null -w "%{http_code}\n" http://$PUBIP:8001/api/v1/health/   # 200
curl -s -o /dev/null -w "%{http_code}\n" http://194.164.64.163:3000/                 # 307 (auth redirect — correct)
bash scripts/bootstrap_demo_substrate_session40.sh http://194.164.64.163:8000        # exit 0; steps 3b/4a/4b/4c/5 OK
```

First web hit compiles for ~5s (200 normally, occasionally a 500 on
the very first compile under load — retry once). If web spins at
high CPU serving stale 500s, its `.next` cache is corrupted:
`pkill -f next-server`, `rm -rf apps/web/.next`, restart **one**
instance (§0.3).

---

## 11. Phase 9 — The test battery (in this order, taskset-pinned)

Manifest for the validated tree: pytest **3594** · vitest **1312**
(160 files) · e2e **86** · rls_smoke **17/17**.

```bash
export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"
export TEST_REDIS_URL="redis://:$(cat ~/.redis_pass)@194.164.64.163:16379/1"

# 1) Ruff ×2 + tsc + eslint (taskset or ruff's rayon pool panics: EAGAIN)
cd ~/ledgersg/apps/backend
taskset -c 0,1 .venv/bin/ruff check .
taskset -c 0,1 .venv/bin/ruff check --select W291,W293,I001,F401,F403,F405,B904,F841,F811,F402,E741,A001,N806,N802,B007,B009,B017,B905,C408,SIM103,SIM105,SIM108,SIM110,SIM117,SIM118,SIM300,UP015,UP017,S608,E402,S105,S106,S108 apps common config tests
cd ~/ledgersg/apps/web
taskset -c 0,1 npx tsc --noEmit
taskset -c 0,1 npx eslint .

# 2) pytest — SINGLE-PROCESS invocation only (never -n/xdist: it mints
#    schema-less gw DBs). ~6 min in-box under load. Run in background, poll.
cd ~/ledgersg/apps/backend
nohup taskset -c 0,1 .venv/bin/python -m pytest -q -rs > /tmp/pytest-full2.log 2>&1 &

# 3) rls_smoke against :8001 (repo-ROOT invocation — scripts/ lives at root):
cd ~/ledgersg
apps/backend/.venv/bin/python scripts/rls_smoke.py \
  --base http://194.164.64.163:8001 --backend-log /tmp/backend-8001.log
# expect: 17/17 steps green as ledgersg_app

# 4) vitest (Node 24! under Node 26 one file fails — use ~/node24 via ~/bin):
cd ~/ledgersg/apps/web
taskset -c 0,1 npm test        # ~4 min clean; first (freeze-interrupted) run is not evidence
```

**The one conditional skip, and how to clear it:** `test_the_live_on_error_stop_fresh_boot_load`
(`tests/security/test_docker_backend_stack_p110.py`) skips unless it
finds psql at sandbox paths. It reads env seams — set them:

```bash
cd ~/ledgersg/apps/backend
DB_HOST=$HOME/pgrun DB_USER=ledgersg PGBIN_PSQL=$HOME/pgsql/usr/pgsql-17/bin/psql \
  .venv/bin/python -m pytest -q \
  tests/security/test_docker_backend_stack_p110.py::TestSchemaFreshBootOrderingP110::test_the_live_on_error_stop_fresh_boot_load
# → 3593 passed + this 1 = 3594/3594
```

**First-run failure taxonomy (if you skip a fix above, expect these,
in this shape):** 29 failures = (a) lint-gate subprocess tests —
ruff rayon panic without taskset, plus your own patch lines if
unwrapped; (b) Celery tenant-context/Peppol/email-outbox — `unix://`
REDIS_URL breaks the result backend; (c) live-DB RLS tests —
`127.0.0.1` DSNs. Fix per §8/§5, then `pytest -q --lf` re-runs
exactly the failures (validated: 29 → 29 passed). Never edit
assertions to make a host-topology failure "pass".

### 11.1 e2e — the honest cage limitation

Install browsers under Node 24: `npx playwright install chromium`
(full, ~365MB) **and** `npx playwright install --only-shell chromium`
(headless shell, ~255MB) — both are needed; the shell is what
headless runs use by default. Then:

```bash
cd ~/ledgersg/apps/web
E2E_API_URL=http://194.164.64.163:8000 PLAYWRIGHT_BASE_URL=http://194.164.64.163:3000 \
  CI= taskset -c 0,1 npm run test:e2e:full
```

Best-known configuration = **stock config + Patch 4 + headless
shell, no `launchOptions`**. Even then, Chromium **cannot reliably
launch/resize under cage load**: `pthread_create: Resource
temporarily unavailable (11)` → `browserType.launch: Target page,
context or browser has been closed` / worker `SIGABRT`. Measured:
`mobile-nav-ci` **11 passed / 4 failed** (the 4 are exactly the
`setViewportSize`-first tests); full-Chrome executable made it worse
(83 launch failures); SwiftShader/ANGLE/`--single-process`/
thread-reduction args did **not** cure it. The runner's own
substrate mint + teardown (logout 200) works; its forced-reset legs
skip by design here (runner pattern-matches
`runserver 127.0.0.1:8000`; ours binds `0.0.0.0`).

**Verdict to record:** e2e is *environment-blocked*, not app-red —
the same specs pass 86/86 on the canonical sandbox. Retry in quiet
load windows; do not burn hours on launch-arg folklore. If a run
hangs with ~0 CPU and no browser process, kill it (worker wedged
on a dead launch) rather than waiting.

## 12. Phase 10 — Cleanup (after everything is green)

Validated deletion set (~940MB freed; re-measure with `du -sh`
beforehand, and **never** delete `~/pgsql`, `~/pgdata`, `~/pgrun`,
`~/redis`, `~/node24`, `~/ledgersg`):

```bash
rm -rf ~/pgdata2 ~/pgrun2                 # superseded cluster + socket dir
rm -rf ~/redis-build ~/redis-build2 ~/redis-build3   # keep ~/redis (binary+data) ONLY
rm -rf ~/zig ~/zig.tar.xz
rm -rf ~/node-v26.15.0-linux-x64          # superseded by ~/node24 (relink ~/bin first!)
rm -f ~/node24.tar.xz ~/client.rpm ~/libs.rpm ~/server.rpm ~/contrib174.rpm ~/debian-binary
```

Order matters: relink `~/bin` to the survivors **before** deleting
the trees they pointed at, or every login shell breaks.

`~/.profile` cleanup: back it up (`cp ~/.profile ~/.profile.bak-20261213`),
delete every scattered `export PATH=…`/`export LD_LIBRARY_PATH=…`
line the installers appended, and insert exactly one pair after the
venv activation (Appendix A.8). Verify with a fresh login shell:
`bash -lc 'node --version; psql --version; python3 --version'`.

## 13. Survival operations

**Primary survival mechanism — the watchdog daemon (A.12, full
source).** There is no cron/systemd/at/supervisor in this cage, and
the host periodically kills daemons (load storms, freezes — §0.3).
Persistence is therefore one detached Python watchdog:
`~/ledgersg_watchdog.py`, started via the repo's `daemonize.py`
(double-fork + setsid + exec, so it survives SSH logout and
tool-session teardown), pidfile `/tmp/daemon-watchdog.pid`, log
`~/logs/watchdog.log`, heartbeat `~/watchdog.heartbeat`,
single-instance flock `~/watchdog.lock`. It supervises the four
core services **plus** backend8001 and the two domain bridges
(without the bridges the public domain 502s even when everything
else is up).

#### What it supervises, and how

| Service | Health check (path that works in-cage) | Stop guard (pidfile + cmdline token) | Restart action |
|---------|----------------------------------------|--------------------------------------|----------------|
| `postgresql` | `psql -h ~/pgrun … SELECT 1` over the Unix socket | `pg_ctl status` (server-managed) | `pg_ctl start`; if running-but-wedged, `pg_ctl -m fast -w restart` |
| `redis` | RESP `AUTH`+`PING` → `+PONG` on `PubIP:16379` | `~/redis/redis.pid`, token `redis-server` | kill, relaunch with `~/.redis_pass` |
| `backend8000` | `GET PubIP:8000/api/v1/health/` = 200 | `/tmp/daemon-backend.pid`, token `runserver` | kill, `daemonize.py backend … runserver 0.0.0.0:8000` |
| `backend8001` | same on `:8001` | `/tmp/daemon-backend8001.pid`, token `runserver` | kill, daemonize with `ledgersg_app` env |
| `web` | `GET PubIP:3000/` ∈ {200, 307, 308} | `/tmp/daemon-web.pid`, token `next-server` **or** `standalone/server.js` (Next rewrites its process title) | kill, `daemonize.py web … node .next/standalone/server.js` |
| `bridge-web` | live `GET /login` through `~/pgrun/web.sock` → `HTTP/…` | `/tmp/daemon-bridge-web.pid`, token `unixbridge.py` | kill, daemonize bridge → `:3000` |
| `bridge-api` | live `GET /api/v1/health/` through `~/pgrun/api.sock` | `/tmp/daemon-bridge-api.pid`, token `unixbridge.py` | kill, daemonize bridge → `:8000` |

Loopback is never used (dead in-cage, §0.2.1); every check goes
over a socket/path proven reachable from a cage process.

#### Restart policy (the method)

1. **Tick** every 15s; each check is exception-wrapped — one bad
   check can never kill the loop.
2. **Threshold**: a service restarts after **3 consecutive** failed
   checks (~45s; longer when checks time out). Transient load
   blips and first-request compiles do not trigger restarts.
3. **Backoff**: per service, `min(60s · 2^level, 300s)` between
   restart attempts; level resets on the first UP check. A
   crash-looping (bad) deploy therefore restarts at most every
   5 minutes — read the log instead of expecting recovery.
4. **Host-distress guard (BOUNDED — learned from a real outage)**:
   if **≥4 services fail in the same tick**, defer restarts for
   `DISTRESS_DEFER_TICKS = 4` ticks (~1 min — mass simultaneous
   failure is the freeze signature, and restart-storming a frozen
   host deepens `EAGAIN` exhaustion). **But deferral must be
   bounded**: on 2026-12-13 the host killed PG + Redis +
   backend8000 + bridge-api together and the original
   defer-forever guard deadlocked recovery (every tick still ≥4
   down, nothing ever restarted — sign-in 502'd until manual
   recovery). After 4 deferred ticks the watchdog therefore
   switches to **priority recovery**: restart ONE service per
   tick in dependency order — postgresql → redis → bridge-api →
   backend8000 → backend8001 → bridge-web → web — skipping any
   still in backoff. Once <4 are down, the normal per-service
   policy resumes. Regression-proven by mass-kill (proof 3).
5. **Stop discipline**: SIGTERM to the pidfile PID **only if**
   `/proc/<pid>/cmdline` contains the service token (guards
   against recycled PIDs); after 10s SIGTERM grace, SIGKILL
   (the wedged/`SIGSTOP`ed-process case — proven below). Fresh
   starts go through `daemonize.py` with the exact service
   commands from §10/A.9, so watchdog restarts and manual starts
   are byte-identical.
6. **Self-maintenance**: heartbeat file rewritten every tick
   (`<iso-timestamp>` + per-service up/down) — staleness is the
   "watchdog itself is dead" detector; log self-truncates at
   10 MB; SIGTERM exits cleanly releasing the flock.

#### Install / start / stop (exact commands; source in A.12)

```bash
# install (once): copy A.12 source to ~/ledgersg_watchdog.py, then
python3 -m py_compile ~/ledgersg_watchdog.py
mkdir -p ~/logs
python3 ~/ledgersg/scripts/daemonize.py watchdog ~/logs/watchdog.log "$HOME" \
  /usr/bin/bash -lc 'exec python3 ~/ledgersg_watchdog.py'
sleep 20; cat ~/watchdog.heartbeat     # fresh timestamp + 7× up = live

# day-2 operation
python3 ~/ledgersg_watchdog.py --status   # read-only UP/DOWN table (exit 1 if any down)
python3 ~/ledgersg_watchdog.py --once     # one immediate-restart pass (see flock note)
tail -f ~/logs/watchdog.log               # decisions as they happen
kill $(cat /tmp/daemon-watchdog.pid)      # stop watchdog (services keep running)
```

- `--once` takes the same flock as the daemon: while the daemon
  runs it exits with `another watchdog instance holds the lock`.
  That is by design — just wait ≤~1 tick for the daemon, or stop
  it first for a manual pass.
- If the heartbeat goes stale (watchdog died): restart the
  watchdog first (command above) and let it converge the
  services; use the manual A.9 script only if the watchdog
  itself fails to start.

#### Reading `~/logs/watchdog.log`

| Line fragment | Meaning |
|---|---|
| `watchdog start (pid=…, interval=15s, threshold=3)` | daemon booted (or restarted) |
| `<svc>: DOWN xN (…)` | Nth consecutive failed check (logged at 1, then every 6th) |
| `<svc>: RESTARTING (failures=3, backoff_level=K)` | threshold met — stop+start executing |
| `stopping pid …` / `SIGKILL sent` | pidfile stop in progress / grace expired |
| `daemonize <svc>: rc=0` | fresh instance launched |
| `<svc>: next restart eligible in Ns` | backoff armed if it stays down |
| `<svc>: recovered` | UP again after failures (note: after a *watchdog* restart the counter was reset, so recovery shows via heartbeat/`--status`, not this line) |
| `host distress suspected (N services down, tick K) — deferring restarts (M ticks left)` | freeze guard engaged (bounded: 4 ticks) |
| `distress persisted N ticks — priority recovery: restarting X` | bounded deferral expired; one-per-tick dependency-ordered recovery |
| `distress persisted N ticks — all down services in backoff, waiting` | priority recovery waiting out per-service backoffs |
| `another watchdog instance holds the lock` | duplicate start refused |
| `cmdline mismatch … refusing` | pidfile PID recycled by something else — watchdog will not kill it; investigate manually |

#### Verification proofs (executed 2026-12-13)

1. **Dead-process restart**: `kill` backend8001 (pid 2758363) at
   12:03:43 → `DOWN x1` ticks → `RESTARTING` 12:04:16 →
   health 200 by the +40s poll, new pid 3411825. Unaided.
2. **Wedged-process restart**: `SIGSTOP` web (pid 3080068,
   cmdline `next-server (v16.4.6)`) at 12:07:45 → timeouts →
   `RESTARTING` 12:08:59 → SIGTERM grace → SIGKILL →
   `daemonize web rc=0` 12:09:09 → healthy by +50s poll, new pid
   3495092 (bridge-web, whose upstream was frozen, restarted in
   the same tick — harmless).
3. **Mass-kill regression (the distress-guard deadlock fix)**:
   after the 2026-12-13 outage (below), SIGTERMed PG + Redis +
   backend8000 + bridge-api simultaneously (5/7 down incl.
   backend8001's DB-less 500s) → 4 deferred ticks → priority
   recovery PG (12:46:14) → Redis (12:46:29) → <4 down, normal
   policy restarted backend8000 + bridge-api (12:46:44) →
   **7/7 UP in ~105 s, fully unaided**.
4. **Post-test audit**: exactly one instance each of watchdog,
   web, both runservers, both bridges, redis, postmaster;
   `--status` 7/7 UP; external domain root 307 / login 200 /
   health 200.

#### Limits (host-imposed, read before relying on this)

- **Nothing *in the cage* revives the watchdog.** The in-cage
  layers are watchdog → guard (`--guard`, revives the watchdog
  when its heartbeat ages >75s; proven live) → `~/.profile`
  ensure on SSH login (revives both when no watchdog process
  exists and heartbeat is >120s old). But one mass-kill event
  at 13:43 on 2026-12-13 took the watchdog itself (heartbeat
  stale from 13:43:54; API stayed down until manual recovery).
  The workstation cron poller (next subsection) is the
  independent external layer. A host reboot/account reset
  still kills everything; the poller revives the stack once
  SSH returns, or A.9 does it manually.
- Within host uptime the watchdog bounds any single-service
  outage to ~1–2 minutes (threshold + start time) and any
  crash-loop to one restart per ≤5 minutes.
- PostgreSQL wedged-restart uses `-m fast` (drops connections;
  data is durable on disk). Redis has `save ''` — a restart
  loses cache contents only, by design (§5).

#### External layer: workstation cron poller (user `pete`)

Installed 2026-12-13 on the operator workstation — an independent
failure domain from the cage:

- **Script**: `/home/project/Ledger-SG/docs/hostinger-vps-watchdog-monitor.py`
  (in-repo, reboot-persistent — never run cron from `/tmp`, which a
  reboot wipes; stdlib only, flock single-instance; log
  `~/.local/state/ledgersg-poller/poller.log`, self-truncates at 5 MB).
  The earlier `~/bin/ledgersg-vps-poll.py` + user-crontab incarnation
  was retired 2026-12-14 (the user crontab spool did not survive the
  local reboot anyway — system-managed `/etc/cron.d` is the durable home).
- **Cron**: `/etc/cron.d/pete-jobs` (root-owned 644, installed via
  `sudo`; daemon `enable --now cron`, verified active+enabled
  across reboots):
  `*/2 * * * * pete /opt/venv/bin/python3 /home/project/Ledger-SG/docs/hostinger-vps-watchdog-monitor.py`
  (user `pete`'s own crontab intentionally left empty — no duplicate
  pollers). Firing proven via journal:
  `CRON … (pete) CMD (/opt/venv/bin/python3 …/hostinger-vps-watchdog-monitor.py)`
  on even-minute boundaries.
- **Each run**: probes the public domain health URL independently,
  then SSHes in for the watchdog `--status` table + heartbeat age.
  Response tiers: all-UP → log OK. Some DOWN + fresh heartbeat →
  log WARN and leave recovery to the watchdog. **Heartbeat stale
  (>120s) → revival**: tier 1 `bash -lc true` (login-profile ensure
  respawns watchdog+guard), recheck after 25s; tier 2 direct
  `daemonize.py` spawn of both. SSH unreachable → ALERT log only.
  Staleness is checked *before* the all-UP early return — testing
  caught the dead-watchdog-with-healthy-services case slipping
  past the naive order (fixed before deployment completion).
- **Proven**: manual run all-UP; killed watchdog+guard → at 163s
  stale the poller revived both via tier 1 (new pids
  1495080/1494977, heartbeat fresh); cron fired unattended
  (journal `CRON … (pete) CMD (…ledgersg-vps-poll.py)` + poll log
  line on the next even minute).
- **Limits**: requires the workstation powered/on-network; cannot
  resurrect a frozen/unreachable VPS (logs ALERT; revives on
  return). PHP-side revival was ruled out first: the LiteSpeed
  handler disables `exec`/`shell_exec`/`popen`/`proc_open`.

- **Restart everything** (after a freeze/kill): the Appendix A.9
  script — PG (pg_ctl start), Redis (with `~/.redis_pass`), both
  backends + web via `daemonize.py`. Verify **in-box**:
  `curl $PUBIP:8000/api/v1/health/` → 200,
  `curl $PUBIP:3000/` → 307.
- **Host freeze signature:** SSH auth succeeds but the session
  channel closes instantly; HTTP times out. Wait 3–5 min between
  attempts; do not script-loop retries. Expect PG to have died
  (`could not fork … Resource temporarily unavailable` in
  `~/pgdata/log/`); restart per above. Data on disk is intact.
- **Web spinning at high CPU:** kill `next-server`, `rm -rf
  apps/web/.next`, restart one instance (§10).
- **Final report:** write `~/codebase_deployment_and_testing_status.md`
  on the VPS (decisions table, deployed versions, test matrix with
  honest statuses, patches list, security notes, resume commands),
  and scp a copy back to the workstation repo. State external
  reachability exactly as measured (in-box vs workstation).

### 13.1 Production hardening (deferred, deliberate)

This deployment is the repo's verified **dev-path** serving. Before
real use: `DJANGO_SETTINGS_MODULE=config.settings.production`,
`DEBUG=false`, real `SECRET_KEY`/`ALLOWED_HOSTS`, Gunicorn behind
the Apache domain proxy (80/443 → services), `npm run build:server`
standalone for web, rotate the `ledgersg_app` dev password and the
Redis password, and give passkeys a real HTTPS origin
(`WEBAUTHN_RP_ID`/`WEBAUTHN_ORIGIN`). See `docs/DEPLOYMENT.md` §0/§12.

---

## 14. Lessons learnt — patterns, anti-patterns, pitfalls

Each entry is symptom → cause → validated fix. If you hit the
symptom, skip straight to the fix.

### Environment traps

1. **`Connection refused` to 127.0.0.1 from a process that is
   listening.** Cause: loopback interface down in the cage (§0.2.1).
   Fix: Unix sockets (PG) or bind `0.0.0.0` + connect via public IP.
   Never debug this as an app/port issue again — run the §2 probe.
2. **Listener ready, connects refused, on exactly one port (6379).**
   Cause: cage deny-list (§0.2.2). Fix: high port (16379), verify
   with a raw RESP client (A.6), not `ss`/`netstat` (blind here).
3. **`initdb` refuses your data directory.** Cause: you pre-created
   `pgdata/log` (non-empty target) — the #1 self-inflicted PG wound.
   Fix: `mkdir` the parent only; create `log/` *after* initdb.
4. **Schema load dies `extension control file … pg_trgm.control …
   No such file`.** Cause: core RPM extraction lacks contrib. Fix:
   exact-minor PGDG contrib RPM via rpmfile+zstandard (A.1).
   `extract_rpm.py` (busybox cpio) fails on PGDG's zstd-payload RPMs
   (`Could not find cpio magic`) — use `rpmfile`, not cpio.
5. **SSH sessions die instantly after auth during load.** Cause:
   host freeze/throttle, not your key. Fix: stop retrying in a loop;
   wait minutes; check HTTP in-box when you get back. Data survives;
   PG usually needs a restart.
6. **External curls time out while in-box curls succeed.** Cause:
   inbound non-standard ports firewalled (§0.2.3). Fix: verify
   in-box; plan Apache proxy for public access. Don't conclude
   "app down" from a workstation curl.

### Toolchain traps

7. **"gcc missing" → Redis won't build.** `g++ -x c` looks clever and
   breaks Lua deps; parallel `zig cc` dies `SystemResources`. Fix:
   zig cc, `-j1`, `MALLOC=libc` (§5). Build under `$HOME`, never
   `/tmp` (`noexec`).
8. **`spawn … EAGAIN` / rayon panic / worker SIGABRT everywhere.**
   Cause: 64 visible CPUs → worker farms > cage thread ration
   (§0.2.5). Fix: `taskset -c 0,1` on *every* heavyweight tool
   (next, ruff, vitest, pytest, playwright). This single habit
   prevents most "mystery" failures on this host.
9. **Turbopack inotify `SendError`; duplicate `next dev` spins at
   85% CPU forever.** Cause: CageFS watcher limits + shared `.next`
   cache corruption. Fix: `next dev --webpack`; exactly one dev
   server; `rm -rf .next` to recover a spun instance.
10. **Node 26 breaks jsdom `localStorage` in vitest** (1 test:
    `Cannot read properties of undefined (reading 'removeItem')`).
    Cause: Node's experimental storage global shadows jsdom's.
    Fix: Node **24.x**; prove it by running the single file under
    both majors before blaming the test.
11. **Tarball extraction folklore.** Node `.tar.xz` is XZ — a
    `zstd` decompressor fails (`Unknown frame descriptor`); use
    Python `tarfile` `r:xz`. Conversely PGDG RPM *payloads* are
    zstd — `rpmfile`+`zstandard` handles those. Match the codec to
    the artifact; check magic bytes (`file` / first bytes) first.

### Application-integration traps

12. **`DisallowedHost` despite setting `ALLOWED_HOSTS` in `.env`.**
    Cause: `development.py` hardcodes the list after `base.py`.
    Fix: Patch 1 (§8). Symptom of the class: env var exists, no
    effect — grep the settings module for a re-bind before trusting
    `.env`.
13. **Celery tasks fail only in tests** (`celery.backends.unix`
    import error, broker-scheme assertion). Cause: `unix://`
    REDIS_URL. Fix: authenticated TCP `redis://` (§1-3). A green
    manual smoke can hide this — the suite is the contract.
14. **Tests connect as `ledgersg_app` and fail auth** after you
    "improved" its password. Cause: schema §15 NOLOGIN posture +
    documented dev-default password (`CHANGE_ME_IN_PRODUCTION`)
    baked into ~13 tests. Fix: bootstrap via
    `--set=app_password=CHANGE_ME_IN_PRODUCTION` (§4); rotate only
    in a real production cutover, with the tests updated.
15. **Live-DB tests fail `connection to 127.0.0.1:5432 refused`
    while Django works.** Cause: raw-psycopg DSNs hardcoded to
    loopback in 5 test files. Fix: Patch 3 (§8) — socket-dir DSNs.
16. **One pytest skip that "should" pass.** Cause: host-path
    probing (`/home/z/…`, `/usr/bin/psql`). Fix: use the test's own
    env seams (`PGBIN_PSQL`, `DB_HOST`) — see §11. A skip with a
    named reason is a configuration task, not a failure to hide.
17. **Playwright never reuses your running server and launches a
    doomed twin.** Cause: `webServer.url` hardcoded to dead
    loopback. Fix: Patch 4 (§8). Corollary anti-pattern: letting
    Playwright launch Turbopack `next dev` in this cage at all.
18. **Chromium `pthread_create … (11)` on viewport resize.**
    Cause: cage thread ration (§0.2.5) — *not* your args. Full
    Chrome is worse than headless shell; SwiftShader flags don't
    cure it. Fix: best-known config (shell, no launchOptions),
    record honestly, retry in quiet windows (§11.1).

### Process anti-patterns (how the operator burned time)

19. **Inlining long scripts into `ssh '…'` strings.** Quote
    mangling ate a full pytest launch. Pattern: write file → scp →
    `bash /tmp/stepN.sh`. Always.
20. **`pkill -f` with broad patterns near daemons.** `pkill -f
    "next dev"`-class patterns can kill your *daemonized* servers
    (they match the pattern too). Kill by pidfile
    (`/tmp/daemon-<name>.pid`) or exact PIDs; verify health after
    every kill.
21. **Relaunching a "stuck" installer/test without checking what's
    running.** A 0-CPU `playwright install` was still downloading;
    a second launch wedged the cache. Check `ps` + log growth
    before relaunching anything.
22. **Trusting a red first run.** The first full pytest (29 red)
    was 100% host topology. Classify every failure to a root cause
    (§11 taxonomy) before touching product code; re-run `--lf`.
23. **Declaring done on in-box curls alone.** Also check from the
    workstation — that's how the inbound-firewall caveat (§0.2.3)
    was found. Report reachability exactly as measured, per path.

---

## Appendix A — Third-party binary installation scripts (validated)

All snippets assume `$HOME` = the cage home and
`export PATH="$HOME/bin:$PATH"`. Versions are the validated ones;
match minors (PG contrib must match the server minor).

### A.1 PostgreSQL 17 RPMs + contrib, extracted rootlessly (rpmfile)

PGDG EL9 RPMs use a zstd payload — `rpm2cpio` doesn't exist here and
busybox-cpio extraction (`extract_rpm.py`) fails with "Could not find
cpio magic string". Use `rpmfile` (pip-available) instead:

```bash
# 0) one-time Python tooling into the operator venv
uv pip install --python ~/.venv/bin/python rpmfile zstandard

# 1) list/download the exact-minor contrib RPM (server here is 17.4)
curl -s https://download.postgresql.org/pub/repos/yum/17/redhat/rhel-9-x86_64/ \
  | grep -oE 'postgresql17-contrib-17\.4-[^"]+\.rpm' | sort -u
curl -sL -o ~/contrib174.rpm \
  https://download.postgresql.org/pub/repos/yum/17/redhat/rhel-9-x86_64/postgresql17-contrib-17.4-1PGDG.rhel9.x86_64.rpm
#    (server/client/libs RPMs: same dir, postgresql17-{server,client,libs}-17.4-*.rpm;
#     if ~/pgsql already exists from a prior extraction, only contrib is needed)

# 2) extract the usr/pgsql-17 tree into ~/pgsql
~/.venv/bin/python - <<'PY'
import rpmfile, os, glob
for rpm in ["/home/u413004886/contrib174.rpm"]:   # add server/client/libs RPM paths here if extracting fresh
    r = rpmfile.RPMFile(rpm)
    for m in r.getmembers():
        name = m.name.lstrip("./")
        if not name.startswith("usr/pgsql-17/"):
            continue
        dest = os.path.join("/home/u413004886/pgsql", name)
        try:
            data = r.extractfile(m).read()
        except Exception:
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(data)
        if getattr(m, "mode", 0) & 0o111:
            os.chmod(dest, 0o755)
print(glob.glob("/home/u413004886/pgsql/usr/pgsql-17/share/extension/pg_trgm.control"))
print(glob.glob("/home/u413004886/pgsql/usr/pgsql-17/lib/pg_trgm.so"))
PY

# 3) link tools into ~/bin (correct path is usr/pgsql-17/bin — NOT usr/lib/postgresql/17/bin)
for f in ~/pgsql/usr/pgsql-17/bin/*; do ln -sf "$f" ~/bin/"$(basename "$f")"; done
psql --version    # psql (PostgreSQL) 17.4
```

### A.2 Rootless PG cluster init (§4 as one script)

```bash
#!/usr/bin/env bash
set -u
export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/pgsql/usr/lib/x86_64-linux-gnu:$HOME/pgsql/usr/lib:$HOME/pgsql/usr/pgsql-17/lib:${LD_LIBRARY_PATH:-}"
rm -f ~/pgdata/postmaster.pid
mkdir -p ~/pgdata ~/pgrun
initdb -D ~/pgdata -U "$USER" --auth-local=trust --auth-host=scram-sha-256
mkdir -p ~/pgdata/log
cat >> ~/pgdata/postgresql.conf <<'EOF'

listen_addresses = '127.0.0.1'
port = 5432
unix_socket_directories = '/home/u413004886/pgrun'
shared_buffers = 128MB
huge_pages = off
work_mem = 8MB
maintenance_work_mem = 32MB
max_connections = 50
log_directory = '/home/u413004886/pgdata/log'
logging_collector = on
EOF
pg_ctl -D ~/pgdata -l ~/pgdata/server.log start
sleep 2
psql -h ~/pgrun -p 5432 -U "$USER" -d postgres -Atc "SELECT version();"
```

### A.3 zig + Redis 7.2.5 build (the only validated compiler path)

```bash
#!/usr/bin/env bash
set -u
cd ~ || exit 1
# zig 0.14.1 (bundles a C compiler; no gcc needed)
if [ ! -x ~/zig/zig ]; then
  curl -sL -o zig.tar.xz https://ziglang.org/download/0.14.1/zig-x86_64-linux-0.14.1.tar.xz
  ~/.venv/bin/python -c "
import tarfile
tarfile.open('/home/u413004886/zig.tar.xz', 'r:xz').extractall('/home/u413004886', filter='data')"
  mv ~/zig-x86_64-linux-0.14.1 ~/zig
fi
~/zig/zig version    # 0.14.1

# Redis: sequential build only (-j1); parallel zig dies SystemResources
mkdir -p ~/redis-build3 ~/redis/root/usr/bin ~/redis/data
cd ~/redis-build3
curl -sL -o redis-7.2.5.tar.gz https://download.redis.io/releases/redis-7.2.5.tar.gz
tar xzf redis-7.2.5.tar.gz
cd redis-7.2.5
export ZIG_LOCAL_CACHE_DIR="$HOME/.cache/zig-local"
make -j1 CC="$HOME/zig/zig cc" MALLOC=libc redis-server > /tmp/redis-build3.log 2>&1
echo "BUILD_EXIT=$?" >> /tmp/redis-build3.log   # expect BUILD_EXIT=0
cp src/redis-server ~/redis/root/usr/bin/
ls -la ~/redis/root/usr/bin/redis-server
```

### A.4 Node 24 install/update into `~/node24` (uv + zstandard + tarfile)

```bash
#!/usr/bin/env bash
set -u
export PATH="$HOME/bin:$PATH"
VER=24.24.0
cd ~ || exit 1
curl -sL -o node-v$VER-linux-x64.tar.xz https://nodejs.org/dist/v$VER/node-v$VER-linux-x64.tar.xz
uv pip install --python ~/.venv/bin/python zstandard 2>&1 | tail -2
rm -rf ~/node24-new && mkdir -p ~/node24-new
~/.venv/bin/python - <<PY
import zstandard, tarfile
try:  # prescribed method; node tarballs are XZ so this raises — expected
    dctx = zstandard.ZstdDecompressor()
    tarfile.open(fileobj=dctx.stream_reader(open('/home/u413004886/node-v$VER-linux-x64.tar.xz','rb')), mode='r|').extractall('/home/u413004886/node24-new')
    print("extracted via zstandard")
except Exception as e:
    print("zstd path failed (tarball is XZ):", type(e).__name__)
    with tarfile.open('/home/u413004886/node-v$VER-linux-x64.tar.xz', 'r:xz') as tf:
        tf.extractall('/home/u413004886/node24-new', filter='data')
    print("extracted via tarfile xz")
PY
~/node24-new/node-v$VER-linux-x64/bin/node --version   # verify BEFORE swap
rm -rf ~/node24.old
[ -d ~/node24 ] && mv ~/node24 ~/node24.old
mv ~/node24-new/node-v$VER-linux-x64 ~/node24
rmdir ~/node24-new
ln -sf ~/node24/bin/node ~/bin/node; ln -sf ~/node24/bin/npm ~/bin/npm
ln -sf ~/node24/bin/npx ~/bin/npx;  ln -sf ~/node24/bin/corepack ~/bin/corepack
hash -r; node --version; npm --version
rm -rf ~/node24.old ~/node-v$VER-linux-x64.tar.xz
```

### A.5 PG tools relink into `~/bin` (fixes the wrong-path links)

```bash
#!/usr/bin/env bash
set -u
rm -f ~/bin/\*                # bogus literal-star symlink from an old glob misfire
for f in ~/pgsql/usr/pgsql-17/bin/*; do ln -sf "$f" ~/bin/"$(basename "$f")"; done
find ~/bin -maxdepth 1 -type l ! -exec test -e {} \; -print   # expect: (nothing)
psql --version; pg_ctl --version
```

### A.6 Redis start + raw-RESP verification (no redis-cli exists)

```bash
#!/usr/bin/env bash
set -u
[ -f ~/.redis_pass ] || python3 -c "import secrets; open('/home/u413004886/.redis_pass','w').write(secrets.token_urlsafe(24))"
chmod 600 ~/.redis_pass
~/redis/root/usr/bin/redis-server --port 16379 --bind 0.0.0.0 --protected-mode no \
  --requirepass "$(cat ~/.redis_pass)" --daemonize yes --dir ~/redis/data \
  --save '' --appendonly no --pidfile ~/redis/redis.pid --logfile ~/redis/redis.log
sleep 2
python3 - <<'PY'
import socket
pw = open('/home/u413004886/.redis_pass').read().strip()
s = socket.socket(); s.settimeout(5); s.connect(('194.164.64.163', 16379))
print("connected")
s.sendall(f'*2\r\n$4\r\nAUTH\r\n${len(pw)}\r\n{pw}\r\n'.encode()); print("AUTH ->", s.recv(64).decode().strip())
s.sendall(b'*1\r\n$4\r\nPING\r\n');   print("PING ->", s.recv(64).decode().strip())
s.sendall(b'*2\r\n$6\r\nSELECT\r\n$1\r\n1\r\n'); print("SELECT1 ->", s.recv(64).decode().strip())
PY
```

### A.7 `.env` wiring (backend + web, one-shot)

```bash
#!/usr/bin/env bash
set -u
cd ~/ledgersg || exit 1
PUBIP=194.164.64.163
[ -f apps/backend/.env ] || cp apps/backend/.env.example apps/backend/.env
PW=$(cat ~/.redis_pass)
python3 - "$PUBIP" "$PW" <<'PY'
import secrets, re, sys
pubip, pw = sys.argv[1], sys.argv[2]
p = "apps/backend/.env"; s = open(p).read()
def setk(k, v):
    global s
    if re.search(rf"^{k}=.*$", s, re.M):
        s = re.sub(rf"^{k}=.*$", f"{k}={v}", s, count=1, flags=re.M)
    else:
        s += f"\n{k}={v}\n"
if "your-secret-key-here" in s:
    setk("SECRET_KEY", secrets.token_urlsafe(48))
setk("DB_HOST", "/home/u413004886/pgrun"); setk("DB_PORT", "5432")
setk("DB_NAME", "ledgersg_dev"); setk("DB_USER", "ledgersg")
setk("DB_PASSWORD", "ledgersg_secret_to_change")
setk("REDIS_URL", f"redis://:{pw}@{pubip}:16379/0")
setk("ALLOWED_HOSTS", f"localhost,127.0.0.1,{pubip}")
setk("CORS_ALLOWED_ORIGINS", f"http://{pubip}:3000,http://localhost:3000")
setk("INVITATION_WEB_URL", f"http://{pubip}:3000")
setk("WEBAUTHN_ORIGIN", f"http://{pubip}:3000"); setk("WEBAUTHN_RP_ID", pubip)
setk("DEBUG_TOOLBAR", "false")
open(p, "w").write(s); print("backend .env updated")
PY
cp apps/web/.env.example apps/web/.env.local
sed -i "s|^NEXT_PUBLIC_API_URL=.*|NEXT_PUBLIC_API_URL=http://$PUBIP:8000|" apps/web/.env.local
sed -i "s|^NEXT_OUTPUT_MODE=.*|NEXT_OUTPUT_MODE=standalone|" apps/web/.env.local
grep -E "^DB_HOST=|^REDIS_URL=" apps/backend/.env | sed -E 's/:[^@]+@/:***@/'
```

### A.8 `~/.profile` cleanup (single PATH/LD pair, banner preserved)

```bash
#!/usr/bin/env bash
set -u
cp ~/.profile ~/.profile.bak-20261213
python3 - <<'PY'
p = "/home/u413004886/.profile"
s = open(p).read()
drop = ["export PATH=$HOME/bin:$PATH",
        'export PATH="$HOME/pgsql/usr/pgsql-17/bin:$PATH"',
        'export PATH="$HOME/pgsql/usr/bin:$PATH"']
lines = [ln for ln in s.splitlines()
         if not any(ln.startswith(d) for d in drop)
         and not ln.startswith("export LD_LIBRARY_PATH=")]
s2 = "\n".join(lines) + "\n"
anchor = ". ~/.venv/bin/activate"
assert anchor in s2
new_exports = ('export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"\n'
               'export LD_LIBRARY_PATH="$HOME/pgsql/usr/pgsql-17/lib:$HOME/pgsql/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"')
s2 = s2.replace(anchor, anchor + "\n\n# LedgerSG host env (cleaned 2026-12-13): node24 + PG17 via ~/bin symlinks\n" + new_exports, 1)
open(p, "w").write(s2)
print("profile rewritten")
PY
grep -n "^export" ~/.profile
bash -lc 'node --version; psql --version | head -1; python3 --version'
```

### A.9 Full service restart (the survival script)

```bash
#!/usr/bin/env bash
set -u
export PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/pgsql/usr/pgsql-17/lib:$HOME/pgsql/usr/lib:${LD_LIBRARY_PATH:-}"
PUBIP=194.164.64.163
pg_ctl -D ~/pgdata status >/dev/null 2>&1 || pg_ctl -D ~/pgdata -l ~/pgdata/server.log start
PW=$(cat ~/.redis_pass)
pgrep -f "redis-server.*16379" >/dev/null || \
  ~/redis/root/usr/bin/redis-server --port 16379 --bind 0.0.0.0 --protected-mode no \
    --requirepass "$PW" --daemonize yes --dir ~/redis/data --save '' --appendonly no \
    --pidfile ~/redis/redis.pid --logfile ~/redis/redis.log
# Unix-socket bridges for the PHP domain proxy (§15) — PHP cannot use TCP.
for p in /tmp/daemon-bridge-web.pid /tmp/daemon-bridge-api.pid; do
  [ -f "$p" ] && kill "$(cat "$p")" 2>/dev/null
done
python3 ~/ledgersg/scripts/daemonize.py bridge-web /tmp/bridge-web.log "$HOME" \
  /usr/bin/bash -lc "exec python3 $HOME/unixbridge.py $HOME/pgrun/web.sock $PUBIP 3000"
python3 ~/ledgersg/scripts/daemonize.py bridge-api /tmp/bridge-api.log "$HOME" \
  /usr/bin/bash -lc "exec python3 $HOME/unixbridge.py $HOME/pgrun/api.sock $PUBIP 8000"
cd ~/ledgersg/apps/backend || exit 1
pgrep -f "runserver 0.0.0.0:8000" >/dev/null || \
  python3 ~/ledgersg/scripts/daemonize.py backend /tmp/backend.log "$PWD" \
    /usr/bin/bash -lc 'exec .venv/bin/python manage.py runserver 0.0.0.0:8000 --noreload'
pgrep -f "runserver 0.0.0.0:8001" >/dev/null || \
  python3 ~/ledgersg/scripts/daemonize.py backend8001 /tmp/backend-8001.log "$PWD" \
    /usr/bin/bash -lc 'export DB_USER=ledgersg_app DB_PASSWORD=CHANGE_ME_IN_PRODUCTION DB_HOST=/home/u413004886/pgrun DB_PORT=5432; exec .venv/bin/python manage.py runserver 0.0.0.0:8001 --noreload'
cd ~/ledgersg/apps/web
pgrep -f "next dev" >/dev/null || \
  python3 ~/ledgersg/scripts/daemonize.py web /tmp/web.log "$PWD" \
    /usr/bin/bash -lc 'exec taskset -c 0,1 npm run dev -- --webpack -H 0.0.0.0 -p 3000'
sleep 30
curl -s -m 10 -o /dev/null -w "api8000:%{http_code}\n" http://$PUBIP:8000/api/v1/health/
curl -s -m 10 -o /dev/null -w "api8001:%{http_code}\n" http://$PUBIP:8001/api/v1/health/
curl -s -m 20 -o /dev/null -w "web3000:%{http_code}\n" http://$PUBIP:3000/
```

---


---

## 15. Serving the public domain (velvety-olivedrab-narwhal-24.hostingersite.com)

**Added 2026-12-13 (follow-up pass).** The domain's HTTPS endpoint is
terminated by Hostinger's edge (`hcdn`) in front of the account's
LiteSpeed/PHP handler, document root
`~/domains/<domain>/public_html`. Inbound internet to the cage's
non-standard ports (:3000/:8000) is firewalled, so the domain is the
ONLY externally reachable HTTP path. Two obvious approaches were
tested and both fail on this host — measured, not guessed:

| Approach | Result |
|----------|--------|
| `.htaccess` `RewriteRule … [P]` proxy to the services | **Fails**: LiteSpeed degrades it to a `302` redirect to the raw IP:port (firewalled externally) |
| PHP reverse proxy over TCP (curl/streams to `127.0.0.1` or the public-IP hairpin) | **Fails**: every connect from the PHP context is instantly `ECONNREFUSED` — including the hairpin that works fine from shell processes |
| **PHP reverse proxy over Unix sockets + bridge (this section)** | **Works end-to-end**: page, chunks, API, login, cookie refresh, multipart CSV import (201) all verified from outside the VPS |

### 15.1 Architecture

```
browser ──HTTPS──> hcdn edge ──> LiteSpeed (.htaccess front controller)
                                   └─> public_html/index.php  (PHP proxy)
                                         ├─ /api/* ─unix ~/pgrun/api.sock─> bridge ─TCP hairpin─> Django :8000
                                         └─ /*     ─unix ~/pgrun/web.sock─> bridge ─TCP hairpin─> Next standalone :3000
```

- `public_html/.htaccess` — three lines: rewrite everything that is
  not an existing file/dir to `index.php`.
- `public_html/index.php` — the proxy (source: Appendix A.11). It
  buffers each upstream response (bodies here are small), decodes
  chunked transfer-encoding, rewrites absolute `Location:` hosts,
  forwards multiple `Set-Cookie` headers correctly, and splits
  `/api/*` to Django vs everything else to Next. WebSocket upgrades
  get `426` (dev-mode HMR only; the production standalone server
  needs no websockets).
- `~/unixbridge.py` — threaded Unix→TCP forwarder (source: A.10),
  started via `scripts/daemonize.py` as `bridge-web` / `bridge-api`,
  sockets at `~/pgrun/web.sock` / `~/pgrun/api.sock` (mode 777; PHP
  runs as the same uid).
- The Hostinger placeholder `default.php` is preserved renamed as
  `default.php.hostinger-placeholder.bak` (revert = move it back and
  delete `index.php` + `.htaccess`).

### 15.2 Same-origin configuration (required — do not skip)

The browser must talk ONLY to the domain. Bake/set:

- Web build env: `NEXT_PUBLIC_API_URL=https://<domain>` (visible in
  the served CSP as `connect-src 'self' https://<domain>` — verify).
- Backend `.env`: `ALLOWED_HOSTS` += domain, `CORS_ALLOWED_ORIGINS`
  += `https://<domain>`, `INVITATION_WEB_URL=https://<domain>`,
  `WEBAUTHN_ORIGIN=https://<domain>`, `WEBAUTHN_RP_ID=<domain>`
  (passkeys now have a real HTTPS origin).
- Restart backend :8000 and the web server after env changes.

### 15.3 Production web build on this cage

`npm run build:server` fails here twice over; the validated form is:

```bash
cd ~/ledgersg/apps/web
taskset -c 0,1 env CIRCLE_NODE_TOTAL=3 NEXT_OUTPUT_MODE=standalone \
  npx next build --webpack
cp -r .next/static .next/standalone/.next/
```

- **Turbopack build dies** in its CSS worker (`TurbopackInternalError …
  node process exited before we could connect`) — always `--webpack`.
- **Page-data collection spawns `os.cpus().length - 1` workers**
  (24 here; `os.cpus()` ignores `taskset` affinity) and dies with
  `spawn …/node EAGAIN`. `CIRCLE_NODE_TOTAL=3` caps Next's default
  `experimental.cpus` to 2 — no config patch needed.
- Standalone start (replaces the dev server):
  `env PORT=3000 HOSTNAME=0.0.0.0 NODE_ENV=production taskset -c 0,1 node .next/standalone/server.js`
  via `daemonize.py web …`.

### 15.4 Verified externally (workstation curls via the domain)

Root `307 → /dashboard` · `/login` 200 (real title/chunks/CSS) ·
`/api/v1/health/` 200 JSON · login 200 (access token + both cookies
relayed; refresh-token cookie `Secure; HttpOnly; SameSite=Lax`) ·
`/auth/me/` 200 with token · cookie-jar refresh 200 ·
multipart statement import **201 imported=1**. Every proxied
response carries `x-ledgerproxy: php-unix-socket`.

### 15.5 Pitfalls specific to this layer

- **PHP `Authorization` forwarding works** on this LiteSpeed handler
  (`HTTP_AUTHORIZATION` present) — no `REDIRECT_HTTP_AUTHORIZATION`
  shim needed. Verify with an authenticated endpoint before assuming.
- **Multipart**: `php://input` is empty for `multipart/form-data`
  under PHP, so the proxy rebuilds the body from `$_FILES`/`$_POST`
  against the original boundary (flat fields; statement import is
  the consumer). Proven live (201 above).
- **The bridges are now load-bearing**: if they die, the domain
  serves `502 Bad Gateway: upstream socket unavailable`. They are
  in the A.9 survival script; check `/tmp/bridge-*.log`.
- **Cookie host semantics**: upstream `Host:` is the public IP, but
  cookies carry no `Domain` attribute, so browsers scope them to the
  domain — the refresh-cookie flow works unchanged same-origin.
- **Official alternative not used**: the Hostinger Headless flow
  (`hostinger-headless_SKILL.md`) deploys frontends as managed
  `type:"nodejs"` apps through the Hostinger connector — but that
  needs the connector's OAuth sign-in + the full skill folder
  (run-log/connect/steps), none of which exist in this SSH-only
  environment, and it would not expose our Django backend anyway.
  The PHP proxy achieves the same public URL with only in-cage parts.

### A.10 Unix-socket bridge (~/unixbridge.py)

```python
#!/usr/bin/env python3
"""Unix-socket -> TCP bridge for the Hostinger cage.

PHP (LiteSpeed handler) cannot open TCP connections to our services
(loopback dead; even public-IP hairpin refused from PHP context), but
it can connect to Unix sockets. This bridge listens on Unix sockets
in ~/pgrun and forwards each connection to the TCP service via the
public-IP hairpin (which works from shell processes).

Usage: bridge.py <sock_path> <upstream_host> <upstream_port>
"""
import socket, sys, threading, os

sock_path, up_host, up_port = sys.argv[1], sys.argv[2], int(sys.argv[3])

if os.path.exists(sock_path):
    os.unlink(sock_path)
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
srv.bind(sock_path)
os.chmod(sock_path, 0o777)
srv.listen(64)

def pump(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass

def handle(client):
    try:
        up = socket.create_connection((up_host, up_port), timeout=10)
    except OSError:
        client.close()
        return
    threading.Thread(target=pump, args=(client, up), daemon=True).start()
    threading.Thread(target=pump, args=(up, client), daemon=True).start()

while True:
    c, _ = srv.accept()
    threading.Thread(target=handle, args=(c,), daemon=True).start()
```

Start (via `scripts/daemonize.py`, names `bridge-web`/`bridge-api`,
logs `/tmp/bridge-web.log` / `/tmp/bridge-api.log`):

```bash
python3 ~/ledgersg/scripts/daemonize.py bridge-web /tmp/bridge-web.log "$HOME" \
  /usr/bin/bash -lc "exec python3 $HOME/unixbridge.py $HOME/pgrun/web.sock 194.164.64.163 3000"
python3 ~/ledgersg/scripts/daemonize.py bridge-api /tmp/bridge-api.log "$HOME" \
  /usr/bin/bash -lc "exec python3 $HOME/unixbridge.py $HOME/pgrun/api.sock 194.164.64.163 8000"
```

### A.11 PHP front-controller proxy (public_html/index.php)

```php
<?php
/*
 * LedgerSG front-controller reverse proxy (Hostinger CageFS workaround).
 *
 * Why this exists: the LiteSpeed PHP handler in this cage cannot open
 * TCP connections to our own services (loopback dead; public-IP hairpin
 * refused from PHP context), and .htaccess [P] proxy rewrites degrade
 * to redirects. PHP CAN connect to Unix sockets, so this proxy relays
 * over ~/pgrun/*.sock bridges (~/unixbridge.py) which forward to the
 * real TCP services via the public-IP hairpin.
 *
 * Routing (same-origin split):
 *   /api/*  -> Django  (:8000 via api.sock)
 *   /*      -> Next.js (:3000 via web.sock)
 *
 * Installed at the document root as index.php with an .htaccess
 * front-controller rewrite. The same file works under a subdir
 * (prefix stripped automatically) for pre-flight testing.
 *
 * Implementation note: the whole upstream response is buffered before
 * sending. Bodies in this app (HTML pages, JSON, statement-import CSV
 * uploads, invoice PDFs) are small enough for that to be safe, and it
 * makes chunked-transfer decoding trivially correct.
 */
declare(strict_types=1);

@ini_set('memory_limit', '256M');
@set_time_limit(120);

$base = rtrim(dirname($_SERVER['SCRIPT_NAME'] ?? '/'), '/');   // '' at docroot, '/probeproxy' in tests
$uri  = $_SERVER['REQUEST_URI'] ?? '/';
$parts = parse_url($uri);
$path  = $parts['path'] ?? '/';
if ($base !== '' && strpos($path, $base) === 0) {
    $path = substr($path, strlen($base)) ?: '/';
}
$query  = $parts['query'] ?? '';
$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';

// WebSocket upgrades (Next *dev* HMR) cannot be relayed by PHP.
// Production standalone needs no websockets.
if (!empty($_SERVER['HTTP_UPGRADE']) && strtolower($_SERVER['HTTP_UPGRADE']) === 'websocket') {
    http_response_code(426);
    header('Content-Type: text/plain; charset=utf-8');
    echo "WebSocket upgrade is not supported through the PHP proxy (dev HMR only).";
    exit;
}

$isApi        = ($path === '/api' || strpos($path, '/api/') === 0);
$sockPath     = $isApi ? '/home/u413004886/pgrun/api.sock' : '/home/u413004886/pgrun/web.sock';
$upstreamHost = $isApi ? '194.164.64.163:8000' : '194.164.64.163:3000';

$errno = 0; $errstr = '';
$fp = @stream_socket_client('unix://' . $sockPath, $errno, $errstr, 10);
if (!$fp) {
    http_response_code(502);
    header('Content-Type: text/plain; charset=utf-8');
    echo "Bad Gateway: upstream socket unavailable ({$sockPath})";
    exit;
}
stream_set_timeout($fp, 120);

// ---- Request body (raw). multipart/form-data arrives parsed by PHP, so
// php://input can be empty there: rebuild the body from $_FILES/$_POST.
$body = '';
if (!in_array($method, ['GET', 'HEAD'], true)) {
    $raw = file_get_contents('php://input');
    $body = ($raw === false) ? '' : $raw;
    if ($body === '' && isset($_SERVER['CONTENT_TYPE'])
        && strpos($_SERVER['CONTENT_TYPE'], 'multipart/form-data') === 0
        && !empty($_FILES)) {
        $body = rebuild_multipart($_FILES, $_POST, $_SERVER['CONTENT_TYPE']);
    }
}

// ---- Build upstream request (HTTP/1.0 -> close-delimited replies) ----
$reqPath = $path . ($query !== '' ? '?' . $query : '');
$lines = ["{$method} {$reqPath} HTTP/1.0", "Host: {$upstreamHost}"];
foreach ($_SERVER as $k => $v) {
    if (strpos($k, 'HTTP_') === 0) {
        $name = str_replace(' ', '-', ucwords(strtolower(str_replace('_', ' ', substr($k, 5)))));
        if (in_array($name, ['Host', 'Connection', 'Accept-Encoding', 'Content-Length', 'Upgrade'], true)) { continue; }
        if (strpos($name, 'Proxy-') === 0) { continue; }
        $lines[] = "{$name}: {$v}";
    }
}
if (isset($_SERVER['CONTENT_TYPE']) && $_SERVER['CONTENT_TYPE'] !== '') {
    $lines[] = 'Content-Type: ' . $_SERVER['CONTENT_TYPE'];
}
if ($body !== '') {
    $lines[] = 'Content-Length: ' . strlen($body);
}
$lines[] = 'Connection: close';
fwrite($fp, implode("\r\n", $lines) . "\r\n\r\n" . $body);

// ---- Read the whole upstream response, then split head/body ----
$rawResp = '';
while (!feof($fp)) {
    $d = fread($fp, 65536);
    if ($d === false || $d === '') { break; }
    $rawResp .= $d;
}
fclose($fp);

$splitAt = strpos($rawResp, "\r\n\r\n"); $sepLen = 4;
if ($splitAt === false) { $splitAt = strpos($rawResp, "\n\n"); $sepLen = 2; }
if ($splitAt === false) {
    http_response_code(502);
    header('Content-Type: text/plain; charset=utf-8');
    echo 'Bad Gateway: malformed upstream response';
    exit;
}
$head = substr($rawResp, 0, $splitAt);
$respBody = substr($rawResp, $splitAt + $sepLen);
$headLines = preg_split("/\r\n|\n/", $head);
$statusText = array_shift($headLines);
$code = 502;
if (preg_match('#^HTTP/\d+\.\d+\s+(\d+)#', (string)$statusText, $m)) { $code = (int)$m[1]; }

$respHeaders = [];
$chunked = false;
foreach ($headLines as $hl) {
    if (strpos($hl, ':') === false) { continue; }
    [$n, $v] = explode(':', $hl, 2);
    $n = trim($n); $v = trim($v);
    if (strtolower($n) === 'transfer-encoding' && stripos($v, 'chunked') !== false) { $chunked = true; }
    $respHeaders[] = [$n, $v];
}
if ($chunked) { $respBody = decode_chunked($respBody); }

while (ob_get_level() > 0) { ob_end_flush(); }
http_response_code($code);
$hop = ['connection', 'keep-alive', 'transfer-encoding', 'te', 'trailer', 'proxy-connection', 'proxy-authenticate', 'proxy-authorization', 'upgrade'];
foreach ($respHeaders as [$n, $v]) {
    $ln = strtolower($n);
    if (in_array($ln, $hop, true)) { continue; }
    if ($ln === 'location') {
        $v = str_replace(
            ['http://194.164.64.163:3000', 'http://194.164.64.163:8000'],
            'https://' . ($_SERVER['HTTP_HOST'] ?? ''),
            $v
        );
    }
    if ($ln === 'set-cookie') {
        header("{$n}: {$v}", false);   // never replace earlier Set-Cookie
    } elseif (!$chunked || $ln !== 'content-length') {
        header("{$n}: {$v}", true);
    }
}
header('X-LedgerProxy: php-unix-socket');
if ($chunked) { header('Content-Length: ' . strlen($respBody)); }
echo $respBody;

function decode_chunked(string $data): string
{
    $out = ''; $pos = 0; $len = strlen($data);
    while ($pos < $len) {
        $eol = strpos($data, "\r\n", $pos);
        if ($eol === false) {
            $eol = strpos($data, "\n", $pos);
            if ($eol === false) { break; }
            $sizeStr = trim(substr($data, $pos, $eol - $pos));
            $semi = strpos($sizeStr, ';');
            if ($semi !== false) { $sizeStr = substr($sizeStr, 0, $semi); }
            $size = hexdec($sizeStr);
            $pos = $eol + 1;
            if ($size === 0) { break; }
            $out .= substr($data, $pos, $size);
            $pos += $size + 1;
            continue;
        }
        $sizeStr = trim(substr($data, $pos, $eol - $pos));
        $semi = strpos($sizeStr, ';');
        if ($semi !== false) { $sizeStr = substr($sizeStr, 0, $semi); }
        $size = hexdec($sizeStr);
        $pos = $eol + 2;
        if ($size === 0) { break; }
        $out .= substr($data, $pos, $size);
        $pos += $size + 2; // payload + trailing CRLF
    }
    return $out;
}

function rebuild_multipart(array $files, array $post, string $contentType): string
{
    if (!preg_match('/boundary=(.+)$/', $contentType, $m)) { return ''; }
    $boundary = trim($m[1], '"');
    $body = '';
    foreach ($post as $k => $v) {
        if (is_array($v)) { continue; } // nested fields: statement import uses flat fields
        $body .= "--{$boundary}\r\nContent-Disposition: form-data; name=\"{$k}\"\r\n\r\n{$v}\r\n";
    }
    foreach ($files as $k => $f) {
        if (!isset($f['tmp_name']) || $f['tmp_name'] === '' || !is_uploaded_file($f['tmp_name'])) { continue; }
        $data = file_get_contents($f['tmp_name']);
        $fname = str_replace('"', '', (string)($f['name'] ?? ''));
        $ftype = $f['type'] ?? 'application/octet-stream';
        $body .= "--{$boundary}\r\nContent-Disposition: form-data; name=\"{$k}\"; filename=\"{$fname}\"\r\nContent-Type: {$ftype}\r\n\r\n{$data}\r\n";
    }
    $body .= "--{$boundary}--\r\n";
    return $body;
}
```

Install into the document root with:

```apache
RewriteEngine On
RewriteCond %{REQUEST_FILENAME} !-f
RewriteCond %{REQUEST_FILENAME} !-d
RewriteRule ^ index.php [L,QSA]
```

(Pre-flight it under a subdir first — the script strips its own
directory prefix automatically; then move `index.php` + `.htaccess`
to the root and rename the placeholder `default.php` aside.)

---


### A.12 Watchdog daemon (~/ledgersg_watchdog.py) — persistence layer

```python
#!/usr/bin/env python3
"""LedgerSG watchdog — health-check + auto-restart for the Hostinger cage.

Why: this host has no systemd/cron/at, and its daemons (PG, Django,
Next, Redis) get killed under load storms and host freezes. This
single detached watchdog (started via scripts/daemonize.py) polls
every service every 15s and restarts only the dead ones, with
per-service backoff and a bounded host-distress guard (4+ simultaneous
failures = probable host freeze -> defer ~1 min, then restart one
service per tick in dependency order: PG, Redis, bridges, backends, web).

Supervised services (the named four + the load-bearing extras):
  postgresql   rootless PG17 cluster ~/pgdata (socket ~/pgrun)
  redis        Redis 7.2.5 :16379 w/ requirepass (~/.redis_pass)
  backend8000  Django runserver (role ledgersg)      [API]
  backend8001  Django runserver (role ledgersg_app)  [rls_smoke]
  web          Next.js standalone :3000              [frontend]
  bridge-web   unix->TCP bridge ~/pgrun/web.sock     [domain proxy]
  bridge-api   unix->TCP bridge ~/pgrun/api.sock     [domain proxy]

Usage:
  ledgersg_watchdog.py            # foreground loop (daemonize me)
  ledgersg_watchdog.py --status   # one check pass, print table, no restarts
  ledgersg_watchdog.py --once     # one pass incl. immediate restart of any down service
  ledgersg_watchdog.py --guard    # meta-watchdog: revive the watchdog if its heartbeat goes stale

Start (detached, survives SSH logout):
  python3 ~/ledgersg/scripts/daemonize.py watchdog ~/logs/watchdog.log "$HOME" \
      /usr/bin/bash -lc 'exec python3 ~/ledgersg_watchdog.py'
"""
import argparse
import fcntl
import http.client
import os
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime

HOME = "/home/u413004886"
PUBIP = "194.164.64.163"
PGDATA = f"{HOME}/pgdata"
PGRUN = f"{HOME}/pgrun"
REDIS_BIN = f"{HOME}/redis/root/usr/bin/redis-server"
REDIS_PASS = f"{HOME}/.redis_pass"
BACKEND_DIR = f"{HOME}/ledgersg/apps/backend"
WEB_DIR = f"{HOME}/ledgersg/apps/web"
DAEMONIZE = f"{HOME}/ledgersg/scripts/daemonize.py"
LOCK_PATH = f"{HOME}/watchdog.lock"
HEARTBEAT = f"{HOME}/watchdog.heartbeat"
LOG_PATH = f"{HOME}/logs/watchdog.log"

INTERVAL = 15          # seconds between ticks
FAIL_THRESHOLD = 3     # consecutive failed checks before a restart (~45s)
MAX_BACKOFF = 300      # seconds, per-service restart backoff cap
DISTRESS_DEFER_TICKS = 4   # ticks to defer under mass failure before priority recovery (~1 min)
DISTRESS_PRIORITY = ["postgresql", "redis", "bridge-api", "backend8000",
                     "backend8001", "bridge-web", "web"]

ENV = dict(os.environ)
ENV["PATH"] = f"{HOME}/bin:{HOME}/pgsql/usr/pgsql-17/bin:" + ENV.get("PATH", "")
ENV["LD_LIBRARY_PATH"] = (
    f"{HOME}/pgsql/usr/pgsql-17/lib:{HOME}/pgsql/usr/lib:"
    f"{HOME}/pgsql/usr/lib/x86_64-linux-gnu:{ENV.get('LD_LIBRARY_PATH', '')}"
)

STOP = False
DISTRESS_TICKS = 0


def _sig(_signum, _frame):
    global STOP
    STOP = True


def log(msg):
    print(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}", flush=True)


def run(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:  # noqa: BLE001 - watchdog must never die on one check
        return -1, f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- pid utils
def read_pid(path):
    try:
        return int(open(path).read().strip())
    except Exception:
        return None


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def pid_cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\x00", b" ").decode(errors="replace")
    except Exception:
        return ""


def kill_pidfile(path, expected, term_timeout=10):
    """SIGTERM the pid in `path` only if it is alive AND its cmdline matches."""
    pid = read_pid(path)
    if not pid_alive(pid):
        return
    cmd = pid_cmdline(pid)
    tokens = expected if isinstance(expected, (list, tuple)) else [expected]
    if tokens and not any(tok in cmd for tok in tokens if tok):
        log(f"kill_pidfile({path}): pid {pid} cmdline mismatch ({cmd[:80]!r}) — refusing")
        return
    log(f"stopping pid {pid} ({path})")
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    for _ in range(term_timeout * 2):
        if not pid_alive(pid):
            return
        time.sleep(0.5)
    try:
        os.kill(pid, signal.SIGKILL)
        log(f"SIGKILL sent to pid {pid}")
    except OSError:
        pass


# ------------------------------------------------------------------ checks
def check_pg():
    rc, out = run([
        f"{HOME}/pgsql/usr/pgsql-17/bin/psql", "-h", PGRUN, "-p", "5432",
        "-U", "ledgersg", "-d", "ledgersg_dev", "-Atc", "SELECT 1",
    ], timeout=10)
    return rc == 0 and out.strip().splitlines()[-1:] == ["1"], f"psql rc={rc} {out[:80]}"


def check_redis():
    try:
        pw = open(REDIS_PASS).read().strip()
    except Exception as e:
        return False, f"no redis pass file: {e}"
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect((PUBIP, 16379))
        s.sendall(f"*2\r\n$4\r\nAUTH\r\n${len(pw)}\r\n{pw}\r\n".encode())
        r = s.recv(64).decode(errors="replace")
        if "+OK" not in r:
            return False, f"AUTH -> {r.strip()[:40]}"
        s.sendall(b"*1\r\n$4\r\nPING\r\n")
        r = s.recv(64).decode(errors="replace")
        return "+PONG" in r, f"PING -> {r.strip()[:40]}"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    finally:
        s.close()


def check_http(port, path, ok_codes):
    conn = http.client.HTTPConnection(PUBIP, port, timeout=8)
    try:
        conn.request("GET", path, headers={"Host": f"{PUBIP}:{port}"})
        resp = conn.getresponse()
        resp.read(64)
        return resp.status in ok_codes, f"HTTP {resp.status}"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    finally:
        conn.close()


def check_api(port):
    return check_http(port, "/api/v1/health/", {200})


def check_web():
    return check_http(3000, "/", {200, 307, 308})


def check_bridge(sock_path, host_hdr, path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(6)
    try:
        s.connect(sock_path)
        s.sendall(f"GET {path} HTTP/1.0\r\nHost: {host_hdr}\r\nConnection: close\r\n\r\n".encode())
        resp = s.recv(128).decode(errors="replace")
        first = resp.splitlines()[0] if resp else ""
        return first.startswith("HTTP/"), first[:60]
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    finally:
        s.close()


# ------------------------------------------------------------------ starts
def daemonize(name, logfile, cwd, bash_cmd):
    rc, out = run([
        "python3", DAEMONIZE, name, logfile, cwd,
        "/usr/bin/bash", "-lc", bash_cmd,
    ], timeout=30)
    log(f"daemonize {name}: rc={rc} {out[:120]}")
    return rc == 0


def restart_pg():
    rc, out = run(["pg_ctl", "-D", PGDATA, "status"], timeout=15)
    if rc != 0:
        rc, out = run(["pg_ctl", "-D", PGDATA, "-l", f"{PGDATA}/server.log", "start"], timeout=60)
        log(f"pg start: rc={rc} {out[:160]}")
    else:
        rc, out = run(["pg_ctl", "-D", PGDATA, "-l", f"{PGDATA}/server.log",
                       "-m", "fast", "-w", "restart"], timeout=90)
        log(f"pg restart (wedged): rc={rc} {out[:160]}")


def restart_redis():
    kill_pidfile(f"{HOME}/redis/redis.pid", "redis-server")
    try:
        pw = open(REDIS_PASS).read().strip()
    except Exception as e:
        log(f"redis: cannot read pass file: {e}")
        return
    rc, out = run([
        REDIS_BIN, "--port", "16379", "--bind", "0.0.0.0", "--protected-mode", "no",
        "--requirepass", pw, "--daemonize", "yes", "--dir", f"{HOME}/redis/data",
        "--save", "", "--appendonly", "no",
        "--pidfile", f"{HOME}/redis/redis.pid", "--logfile", f"{HOME}/redis/redis.log",
    ], timeout=20)
    log(f"redis start: rc={rc} {out[:120]}")


def restart_backend8000():
    kill_pidfile("/tmp/daemon-backend.pid", "runserver")
    daemonize("backend", "/tmp/backend.log", BACKEND_DIR,
              "exec .venv/bin/python manage.py runserver 0.0.0.0:8000 --noreload")


def restart_backend8001():
    kill_pidfile("/tmp/daemon-backend8001.pid", "runserver")
    daemonize("backend8001", "/tmp/backend-8001.log", BACKEND_DIR,
              "export DB_USER=ledgersg_app DB_PASSWORD=CHANGE_ME_IN_PRODUCTION "
              f"DB_HOST={PGRUN} DB_PORT=5432; "
              "exec .venv/bin/python manage.py runserver 0.0.0.0:8001 --noreload")


def restart_web():
    # Next rewrites the process title to "next-server (v16.4.6)", so the
    # standalone/server.js path is only visible in the first moments.
    kill_pidfile("/tmp/daemon-web.pid", ("next-server", "standalone/server.js"))
    daemonize("web", "/tmp/web.log", WEB_DIR,
              "exec env PORT=3000 HOSTNAME=0.0.0.0 NODE_ENV=production "
              "taskset -c 0,1 node .next/standalone/server.js")


def restart_bridge_web():
    kill_pidfile("/tmp/daemon-bridge-web.pid", "unixbridge.py")
    daemonize("bridge-web", "/tmp/bridge-web.log", HOME,
              f"exec python3 {HOME}/unixbridge.py {PGRUN}/web.sock {PUBIP} 3000")


def restart_bridge_api():
    kill_pidfile("/tmp/daemon-bridge-api.pid", "unixbridge.py")
    daemonize("bridge-api", "/tmp/bridge-api.log", HOME,
              f"exec python3 {HOME}/unixbridge.py {PGRUN}/api.sock {PUBIP} 8000")


class Service:
    def __init__(self, name, check, restart):
        self.name = name
        self.check = check
        self.restart = restart
        self.failures = 0
        self.backoff_level = 0
        self.next_retry_ts = 0.0
        self.last_state = None


SERVICES = [
    Service("postgresql", check_pg, restart_pg),
    Service("redis", check_redis, restart_redis),
    Service("backend8000", lambda: check_api(8000), restart_backend8000),
    Service("backend8001", lambda: check_api(8001), restart_backend8001),
    Service("web", check_web, restart_web),
    Service("bridge-web",
            lambda: check_bridge(f"{PGRUN}/web.sock", f"{PUBIP}:3000", "/login"),
            restart_bridge_web),
    Service("bridge-api",
            lambda: check_bridge(f"{PGRUN}/api.sock", f"{PUBIP}:8000", "/api/v1/health/"),
            restart_bridge_api),
]


def tick(force=False):
    now = time.time()
    states = {}
    down = []
    for svc in SERVICES:
        try:
            ok, detail = svc.check()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"check raised {type(e).__name__}: {e}"
        states[svc.name] = "up" if ok else f"down ({detail})"
        if ok:
            if svc.failures:
                log(f"{svc.name}: recovered ({detail})")
            svc.failures = 0
            svc.backoff_level = 0
            svc.last_state = True
        else:
            svc.failures += 1
            svc.last_state = False
            down.append(svc)
            if svc.failures == 1 or svc.failures % 6 == 0:
                log(f"{svc.name}: DOWN x{svc.failures} ({detail})")

    def do_restart(svc):
        log(f"{svc.name}: RESTARTING (failures={svc.failures}, backoff_level={svc.backoff_level})")
        try:
            svc.restart()
        except Exception as e:  # noqa: BLE001
            log(f"{svc.name}: restart raised {type(e).__name__}: {e}")
        svc.failures = 0
        delay = min(60 * (2 ** svc.backoff_level), MAX_BACKOFF)
        svc.backoff_level += 1
        svc.next_retry_ts = time.time() + delay
        log(f"{svc.name}: next restart eligible in {delay}s if still down")

    # Host-distress guard (BOUNDED): mass simultaneous failure smells
    # like a host freeze/load storm — restarting everything at once
    # makes it worse. But deferring forever deadlocks when the host
    # has genuinely killed many services (observed 2026-12-13: PG,
    # Redis, backend8000, bridge-api all dead, guard deferred every
    # tick, stack stayed down). So: defer DISTRESS_DEFER_TICKS, then
    # restart ONE service per tick in dependency-priority order.
    global DISTRESS_TICKS
    if not force and len(down) >= 4:
        DISTRESS_TICKS += 1
        if DISTRESS_TICKS <= DISTRESS_DEFER_TICKS:
            log(f"host distress suspected ({len(down)} services down, tick {DISTRESS_TICKS})"
                f" — deferring restarts ({DISTRESS_DEFER_TICKS - DISTRESS_TICKS} ticks left)")
        else:
            by_name = {s.name: s for s in down}
            for name in DISTRESS_PRIORITY:
                svc = by_name.get(name)
                if svc is not None and now >= svc.next_retry_ts:
                    log(f"distress persisted {DISTRESS_TICKS} ticks — priority recovery: restarting {name}")
                    do_restart(svc)
                    break
            else:
                log(f"distress persisted {DISTRESS_TICKS} ticks — all down services in backoff, waiting")
        write_heartbeat(states)
        return states
    DISTRESS_TICKS = 0

    for svc in down:
        due = force or (svc.failures >= FAIL_THRESHOLD and now >= svc.next_retry_ts)
        if not due:
            continue
        do_restart(svc)

    write_heartbeat(states)
    return states


def write_heartbeat(states):
    try:
        with open(HEARTBEAT, "w") as f:
            f.write(datetime.now().isoformat(timespec="seconds") + "\n")
            for name, st in states.items():
                f.write(f"{name}: {st}\n")
    except Exception:
        pass


def maybe_truncate_log():
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 10 * 1024 * 1024:
            os.truncate(LOG_PATH, 0)
            log("watchdog log truncated at 10MB")
    except Exception:
        pass


def guard_loop():
    """Meta-watchdog layer (added after the 2026-12-13 incident where the
    host killed the watchdog together with PG/Redis/backends).

    The guard does no service supervision itself. Every 20s it checks
    the watchdog heartbeat file age; if stale (>75s, i.e. ~4 missed
    ticks), it spawns a fresh watchdog daemon (which then takes the
    single-instance flock — a still-alive primary would simply make
    the spawn exit harmlessly). The guard is itself started via
    daemonize.py (name watchdog-guard, log ~/logs/watchdog-guard.log)
    and is revived on SSH login by the ~/.profile ensure snippet
    alongside the watchdog. PHP cannot be used for revival here:
    the LiteSpeed handler disables exec/shell_exec/popen/proc_open.
    """
    log(f"guard start (pid={os.getpid()}) — watching {HEARTBEAT}")
    while not STOP:
        try:
            age = time.time() - os.path.getmtime(HEARTBEAT)
        except OSError:
            age = float("inf")
        if age > 75:
            log(f"guard: watchdog heartbeat stale ({age:.0f}s) — spawning watchdog")
            rc, out = run([
                "python3", DAEMONIZE, "watchdog", LOG_PATH, HOME,
                "/usr/bin/bash", "-lc", f"exec python3 {HOME}/ledgersg_watchdog.py",
            ], timeout=20)
            log(f"guard: spawn rc={rc} {out[:120]}")
        for _ in range(20):
            if STOP:
                break
            time.sleep(1)
    log("guard stopping")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true", help="check once, print table, exit")
    ap.add_argument("--once", action="store_true", help="one pass incl. immediate restarts")
    ap.add_argument("--guard", action="store_true", help="run the meta-watchdog loop")
    args = ap.parse_args()

    if args.guard:
        lock_fd = open(f"{HOME}/watchdog-guard.lock", "w")
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("another guard instance holds the lock — exiting")
            return 1
        # Self-heal pidfile: daemonize.py writes it pre-exec, so a later
        # flock-refused respawn attempt clobbers it with a dead PID.
        try:
            with open("/tmp/daemon-watchdog-guard.pid", "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass
        signal.signal(signal.SIGTERM, _sig)
        signal.signal(signal.SIGINT, _sig)
        guard_loop()
        return 0

    if args.status:
        all_up = True
        for svc in SERVICES:
            try:
                ok, detail = svc.check()
            except Exception as e:  # noqa: BLE001
                ok, detail = False, str(e)
            all_up = all_up and ok
            print(f"{'UP  ' if ok else 'DOWN'} {svc.name:<14} {detail}")
        return 0 if all_up else 1

    # single-instance lock
    lock_fd = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("another watchdog instance holds the lock — exiting")
        return 1

    # Self-heal pidfile after flock (see guard branch above).
    try:
        with open("/tmp/daemon-watchdog.pid", "w") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    log(f"watchdog start (pid={os.getpid()}, interval={INTERVAL}s, threshold={FAIL_THRESHOLD})")
    log("services: " + ", ".join(s.name for s in SERVICES))

    while not STOP:
        maybe_truncate_log()
        tick(force=args.once)
        if args.once:
            log("--once pass complete")
            break
        for _ in range(INTERVAL):
            if STOP:
                break
            time.sleep(1)
    log("watchdog stopping")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

```bash
# start detached (survives SSH logout; single-instance flocked)
mkdir -p ~/logs
python3 ~/ledgersg/scripts/daemonize.py watchdog ~/logs/watchdog.log "$HOME" \
  /usr/bin/bash -lc 'exec python3 ~/ledgersg_watchdog.py'
# observe / operate
python3 ~/ledgersg_watchdog.py --status     # UP/DOWN table, no restarts
tail -f ~/logs/watchdog.log                 # restart decisions, backoff
cat ~/watchdog.heartbeat                    # last tick state per service
kill $(cat /tmp/daemon-watchdog.pid)        # stop (services keep running)
```

Watchdog implementation notes (learned live): pidfiles from
`daemonize.py` contain the final exec'd PID, so the watchdog stops
services by pidfile — but only after verifying `/proc/<pid>/cmdline`
matches the service (Next rewrites its title to
`next-server (v16.4.6)`; accept that token or `standalone/server.js`).
Health checks must use shell-reachable paths (public-IP hairpin for
TCP, the PG Unix socket for Postgres, the bridge sockets for the
domain path) — never loopback. A wedged-but-alive process (e.g.
SIGSTOP) fails its HTTP check, gets SIGTERM, then SIGKILL after 10s,
then a fresh start.


---

**End of skill.** Companion documents: `docs/DEPLOYMENT.md` (canonical
full guide), `docs/ledgersg-dev-sandbox-setup-and-configation_SKILL.md`
(the normal-sandbox twin of this skill), and
`codebase_deployment_and_testing_status.md` (the executed run's
report). If this host's quirks ever change (loopback restored,
gcc installed), delete the corresponding workaround — and this
skill's §0 — rather than carrying them forward unexamined.






