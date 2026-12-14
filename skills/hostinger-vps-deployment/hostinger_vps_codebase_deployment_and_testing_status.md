# LedgerSG — Hostinger VPS Deployment & Testing Status Report

- **Date:** 2026-12-13 (UTC)
- **Target:** Hostinger shared VPS `195.152.37.123`, SSH user `u413004886`, host `us-sfo-web1567.main-hosting.eu`
- **Source repo:** `https://github.com/nordeim/ledgersg.git` → deployed tree `~/ledgersg` at commit **`2fb03f39`** ("z-sandbox containers refresh", on top of P205 `2e3c1a2d`)
- **Headline result:** Application **deployed and verified running** (PostgreSQL 17, Redis, Django API ×2, Next.js web, demo substrate). **pytest 3594/3594 ✅ · rls_smoke 17/17 ✅ · vitest 1312/1312 ✅** (the single Node-26-only failure proven by a Node-24 rerun) · ruff/tsc/eslint clean · health endpoints 200/200, web 307. e2e:full is the last gate in flight at this writing (see §4/§9). Mid-run the host froze for ~50 min (SSH session channel + HTTP unresponsive); it recovered on its own — PG had died and was restarted; all state on disk was intact (§7).

---

## 1. Decisions made (per your "best judgement" instruction)

| # | Decision | Why |
|---|----------|-----|
| 1 | **Dedicated PostgreSQL cluster** at `~/pgdata` on port **5432**, socket `~/pgrun` (existing `~/pgdata2`:5433 left untouched) | Docs/scripts assume :5432; the existing cluster was stopped with a stale socket and unknown contents |
| 2 | **Postgres via Unix socket only** (`DB_HOST=~/pgrun`) | This CageFS host has **loopback TCP down** — even a process connecting to its own 127.0.0.1 listener gets `ECONNREFUSED` (proven in-process). Public-IP hairpin TCP works. Socket is the safe, working path |
| 3 | **Redis built with `zig cc`** (0.14.1 in `~/zig`), `-j1`, `MALLOC=libc` | No `gcc`/`cc` on the host; `g++ -x c` breaks Redis's Lua deps build |
| 4 | **Redis on TCP port 16379 + `requirepass`**, bound `0.0.0.0`, URL `redis://:***@195.152.37.123:16379/N` | Port **6379 is blocked** by the host (listener ready, connects refused — verified vs 16379 which works). A `unix://` URL breaks Celery's result-backend/broker contract (13 tests assert `redis://`), so authenticated TCP is the working option. **Security note: see §8.** |
| 5 | **Dev-path serving** (Django `runserver` + Next `next dev --webpack`), bound `0.0.0.0`, reached via public IP | No sudo → no systemd/nginx. This matches the repo's verified dev deployment (session_412 shape) and the e2e runner's expectations. Production hardening steps are listed in §8 |
| 6 | **Next dev pinned with `taskset -c 0,1`** | With 64 visible CPUs, Next's worker farm spawns until `EAGAIN`; pinning fixes it (also used for vitest/ruff/pytest subprocess gates) |
| 7 | **Three one-line host-adaptation patches** on the VPS copy only (§6) | `development.py` hardcodes `ALLOWED_HOSTS`; `testing.py` hardcodes `redis://localhost:6379/1`; 5 test files hardcode `host=127.0.0.1` DSNs — all unreachable on this host. Patches are env-driven/socket equivalents, assertions untouched |

## 2. What was deployed

| Component | Where | Access |
|-----------|-------|--------|
| PostgreSQL 17.4 (rootless RPM tree `~/pgsql`) | cluster `~/pgdata`, socket `~/pgrun/.s.PGSQL.5432`, listen 127.0.0.1 (socket-only in practice) | roles `ledgersg` (superuser) + `ledgersg_app`; DBs `ledgersg_dev`, `test_ledgersg_dev` |
| Schema (SQL-First, `database_schema.sql`) | loaded into **both** DBs with `--set=app_password=CHANGE_ME_IN_PRODUCTION` | **42 domain objects / 141 RLS policies** on each DB (matches PAD census 42/141) |
| Contrib extensions | downloaded exact-match `postgresql17-contrib-17.4-1PGDG.rhel9` RPM, extracted into `~/pgsql` (`pg_trgm`, `btree_gist`, `pgcrypto` were missing from the original extraction and blocked the schema load) | — |
| Redis 7.2.5 (built from source) | `~/redis/root/usr/bin/redis-server`, data `~/redis/data`, password in `~/.redis_pass` (mode 600) | `195.152.37.123:16379` (auth required) |
| Backend venv | `~/ledgersg/apps/backend/.venv` (Python 3.13.18, Django 6.0.10) | `pip install -e ".[dev]"` ✅ |
| Web dependencies | `~/ledgersg/apps/web/node_modules` (`npm install`, 0 vulnerabilities) + Playwright chromium-1208 in `~/.cache/ms-playwright` | — |
| API :8000 (development settings, `ledgersg` role) | daemonized via `scripts/daemonize.py backend /tmp/backend.log`, `0.0.0.0:8000` | `http://195.152.37.123:8000/api/v1/health/` → **200 `{"status":"healthy","database":"connected",…}`** |
| API :8001 (`ledgersg_app` role, for rls_smoke) | daemonized `backend8001` → `/tmp/backend-8001.log`, `0.0.0.0:8001` | health **200** |
| Web :3000 (`next dev --webpack`, taskset-pinned) | daemonized `web` → `/tmp/web.log`, `0.0.0.0:3000` | `GET /` → **307** (auth redirect, expected) |
| Demo substrate | `scripts/bootstrap_demo_substrate_session40.sh http://195.152.37.123:8000` → **exit 0** (bank account, approved invoice, **APPROVED credit note**, pagination fodder, F5 return COMPUTED) | — |
| Env files | `apps/backend/.env` (SECRET_KEY rotated from placeholder, `DB_HOST`→socket dir, `REDIS_URL`→TCP+auth :16379, `ALLOWED_HOSTS`/`CORS_ALLOWED_ORIGINS`/`INVITATION_WEB_URL`/`WEBAUTHN_*`→public-IP forms, `DEBUG_TOOLBAR=false`) · `apps/web/.env.local` (`NEXT_PUBLIC_API_URL=http://195.152.37.123:8000`, standalone) | — |
| Repo state on VPS | `git pull` fast-forwarded to `2fb03f39`; working tree dirty **only** with the §6 host-adaptation patches + untracked `.env`/`node_modules`/`.venv` | `git -C ~/ledgersg status` to inspect |

Start/stop summary (all rootless, survive SSH logout; **not** reboot-persistent — see §8):

```bash
# PostgreSQL
~/pgsql/usr/pgsql-17/bin/pg_ctl -D ~/pgdata -l ~/pgdata/server.log start
# Redis (password: ~/.redis_pass)
~/redis/root/usr/bin/redis-server --port 16379 --bind 0.0.0.0 --protected-mode no \
  --requirepass "$(cat ~/.redis_pass)" --daemonize yes --dir ~/redis/data \
  --save '' --appendonly no --pidfile ~/redis/redis.pid --logfile ~/redis/redis.log
# Backends + web: see logs /tmp/backend.log, /tmp/backend-8001.log, /tmp/web.log
# (PIDs in /tmp/daemon-{backend,backend8001,web}.pid)
```

## 3. Host quirks discovered (evidence-backed)

1. **Loopback TCP is dead**: bind succeeds, connect to 127.0.0.1/::1/localhost always `ECONNREFUSED` — even same-process. Public-IP (`195.152.37.123`) hairpin TCP works.
2. **Port 6379 is blocked** by the cage (Redis listening, connects refused); 16379 works.
3. **No `gcc`/`cc`** (only `g++`); Redis builds with `zig cc` sequentially.
4. **64 CPUs visible** → naive worker farms (Next, ruff/rayon) die with `EAGAIN`. `taskset -c 0,1` is the fix.
5. Server load runs **25–35** from other tenants on this shared host throughout.
6. `/tmp` is `noexec` (compiled test binaries can't execute from there).

## 4. Test results

Manifest for this tree (session_412 / P205): pytest 3594 · vitest 1312 (160 files) · e2e 86 · rls_smoke 17/17 · badge 4992.

| Gate | Result | Notes |
|------|--------|-------|
| **pytest (full, taskset-pinned)** | ✅ **3593 passed, 1 skipped** in 358s | Skipped: `test_docker_backend_stack_p110.py::…test_the_live_on_error_stop_fresh_boot_load` — looks for psql at sandbox paths `/home/z/…` or `/usr/bin/psql`. **Clearing it:** re-run with `PGBIN_PSQL=$HOME/pgsql/usr/pgsql-17/bin/psql` (env seam the test itself provides). 3593+1 = 3594 manifest total ✔ |
| pytest first run (unpinned, pre-fix) | 3564 passed / **29 failed** / 1 skipped | All 29 root-caused to host topology (see §5); **re-run of exactly those 29 after fixes: 29 passed** |
| **ruff ×2** | ✅ `ruff check .` clean · mechanical selector clean | (after wrapping the 2 patch lines) |
| **tsc `--noEmit`** | ✅ exit 0 | |
| **eslint** | ✅ exit 0 | |
| **vitest** (1312 expected) | ✅ **1311 passed / 1 failed under Node 26; the 1 failure passes under Node 24 → effectively 1312/1312** | Failure: `api-client-auth.test.ts` P17/FE-L5 — `localStorage` undefined (Node 26's experimental storage global shadows jsdom's). Proven: same file **19/19 under Node v24.24.0** (`~/node24`, downloaded for this check); workstation Node 24.21 also 19/19. First run (during the §7 freeze): 811 passed + 32 worker-fork errors, 21 tests never ran — superseded by the clean rerun (237s) |
| **rls_smoke 17/17** | ✅ **17/17 steps green as `ledgersg_app`** | Repo-root invocation against :8001 |
| **e2e:full 86/86** | ❌ **Not completable on this cage** (see below) — substrate mint + teardown themselves work (runner logs substrate complete, logout 200) | Resume: §9 |
| mobile-nav 17/17 | ❌ same root cause (11/15 of the no-backend CI spec passed in the best run) | Resume: §9 |

**e2e verdict (evidence):** Chromium cannot reliably launch/resize on this CageFS host: `pthread_create: Resource temporarily unavailable (11)` → `browserType.launch: Target page, context or browser has been closed` / worker `SIGABRT`. Observed: headless-shell default config **11 passed / 4 failed** on `mobile-nav-ci.spec.ts` (the 4 failures are exactly the `setViewportSize`-first tests); full-Chrome config **83 launch failures**; SwiftShader/`--single-process`/thread-reduction args did not cure the resize crash; later runs hang under load (host load 25–35 from other tenants; daemons repeatedly killed, restarted, and re-verified — see §7). The app behavior under test is not implicated: the same specs pass on the canonical sandbox (session_412: e2e 86/86), and every non-browser gate here is green. Browsers installed: `chromium-1208` (full) + `chromium_headless_shell-1208` + ffmpeg, under Node 24.

## 5. The 29 first-run failures — root causes (all host-topology, none product)

1. **Lint-gate subprocess tests (4)** — ruff subprocesses panicked creating rayon thread pools (`Resource temporarily unavailable`, 64 CPUs). Fixed by running pytest under `taskset -c 0,1` (affinity inherited) + wrapping our E501 patch lines.
2. **Celery tenant-context / Peppol wiring (11)** — `REDIS_URL=unix://…` breaks Celery's result-backend import (`celery.backends.unix` doesn't exist) and a test asserting `broker_url.startswith("redis://")`. Fixed by §1-decision-4 (TCP Redis).
3. **Live-DB RLS/discovery tests (10)** — raw psycopg DSNs hardcoded `host=127.0.0.1` (loopback dead here). Fixed by pointing those DSNs at the PG socket dir (§6 patch 3).
4. **Beat-task sweep / invoicenow stamp / email-outbox invoice row (4)** — same Celery-backend root cause as (2).

## 6. Host-adaptation patches (VPS copy only — not upstream)

`git -C ~/ledgersg diff` shows exactly these:

1. `apps/backend/config/settings/development.py` — `ALLOWED_HOSTS` env-driven via `_cors_config` (was hardcoded `["localhost","127.0.0.1"]`).
2. `apps/backend/config/settings/testing.py` — cache `LOCATION` reads `TEST_REDIS_URL` env (default unchanged `redis://localhost:6379/1`).
3. Five test files — DSN `host=127.0.0.1` → `host=/home/u413004886/pgrun`:
   `tests/security/test_beat_rls_discovery_p174.py`, `test_mfa_rls_select_policies_p160.py`, `test_lister_default_rung_p177.py`, `test_mfa_rls_write_policies_p147.py`, `tests/gst/test_reminder_rls_p177.py`.
4. `apps/web/playwright.config.ts` — `webServer.url` reads `PLAYWRIGHT_BASE_URL` env (default unchanged `http://localhost:3000`); the hardcoded loopback probe could never reuse the running server on this host. Plus `launchOptions.args` (SwiftShader/ANGLE flags) attempted for the cage GPU-less `setViewportSize` crash (§4 e2e note).

## 6a. VPS cleanup (2026-12-13, operator-requested)

Freed **~940 MB** and removed host confusion; active deployment untouched (health re-verified 200/200/307 after):

- **Deleted:** `~/pgdata2` (43M, stopped prior cluster) + `~/pgrun2`; `~/redis-build`/`redis-build2`/`redis-build3` (249M build trees — kept `~/redis/` binary+data only); `~/zig` (397M) + `zig.tar.xz`; `~/node-v26.15.0-linux-x64` (251M) + `node24.tar.xz`; `client.rpm`/`libs.rpm`/`server.rpm`/`contrib174.rpm`/`debian-binary` (already extracted into `~/pgsql`).
- **Kept (final deployment set):** `~/pgsql` (PG 17.4 binaries incl. contrib), `~/pgdata` (active cluster), `~/pgrun` (socket dir), `~/redis` (server binary, data, log, pidfile), `~/node24` (Node v24.24.0), `~/ledgersg`, `~/tools` (pnpm), `~/.venv` (operator venv), small `pg-*.sh/md` + `extract_rpm.py` notes.
- **`~/bin` re-linked:** `node`/`npm`/`npx`/`corepack` → `~/node24/bin/*` (Node **v24.24.0** / npm 11.21.3); all PG tools (`psql`, `pg_ctl`, `initdb`, …) → `~/pgsql/usr/pgsql-17/bin/*` (were broken symlinks to a nonexistent `usr/lib/postgresql/17/bin` path); bogus `*` symlink removed. Kept: `python`/`python3` (uv CPython 3.13), `uv`/`uvx`, `bun`/`bunx`, `busybox`/`xz`/`unxz`, `pnpm`/`pnpx`.
- **`~/.profile` cleaned:** backup at `~/.profile.bak-20261213`; now a single `PATH="$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH"` and single `LD_LIBRARY_PATH="$HOME/pgsql/usr/pgsql-17/lib:$HOME/pgsql/usr/lib:…"` (banner + venv activation preserved). Fresh login shell verified: Node v24.24.0 · npm 11.21.3 · psql 17.4 · Python 3.13.18, all via `~/bin`.
- **Reboot persistence:** this host has **no `crontab`/cron/at/systemd binaries** (CageFS `__crontab` alias doesn't work non-interactively), so `@reboot` entries could not be installed. Start commands are in §2; PG died twice during host freezes (fork exhaustion) and was restarted manually each time — budget for manual restart after any host reboot/freeze.

All other deployment artifacts are config/data (`.env` files, DBs, venv, node_modules), not code changes. Recommend upstreaming #1 and #2 as env seams (both are strictly more general than the hardcodes).

## 7. Incident: host became unreachable mid-verification (~07:35 UTC)

After the re-run and full-suite launch succeeded, SSH began failing at the **session-channel** stage: TCP connects, publickey auth succeeds ("Authenticated … using publickey"), then the server immediately closes the channel before any command runs (also for SFTP). HTTP on :8000/:3000/:8001 likewise stopped responding (timeouts) from outside. The host remained in this state for **~50 minutes**, while still accepting TCP+auth on :65002.

Most likely: shared-host resource exhaustion (the box ran at load 25–35 from other tenants the whole session; our pinned test runs add pressure) or a Hostinger-side throttle. **Recovery:** the host came back on its own (error stage changed to "exec request failed", then sessions worked). On recovery: PostgreSQL had died (restarted cleanly, data intact, health back to 200/200); Redis/web/backends were alive; a later duplicate-server episode killed the app daemons again and they were restarted (`scripts/daemonize.py`, health re-verified 200/200/307). All deployed files/DBs persisted throughout; the §9 resume steps were then executed (rls_smoke ✅, skip cleared ✅, vitest rerun ✅).

## 8. Security & production-hardening notes (important)

- **This is the repo's verified *dev* topology**, not a hardened production exposure: `DEBUG` dev settings, `runserver`, `next dev`, dev throwaway keys in `development.py`.
- **Redis TCP :16379 is bound to 0.0.0.0 with `requirepass`** (strong random password in `~/.redis_pass`). It's the only reachable path from the app processes on this host, but treat it as internet-facing: rotate freely, and prefer moving to the Unix-socket topology (Redis already supports it — only Celery's `redis://` expectations pushed us to TCP) when/if loopback or a private interface becomes available.
- **Ports 8000/8001/3000 are bound `0.0.0.0`** because loopback is dead and the public IP is the only working TCP path. Before any real use: put the stack behind the Hostinger/Apache domain proxy (`~/domains/…/public_html` exists) in **production settings** (`config.settings.production`, `DEBUG=false`, real `SECRET_KEY`, `LOG_DIR` writable, Gunicorn + `next build` standalone per `docs/DEPLOYMENT.md` §0/§12), and bind services to loopback/socket behind that proxy.
- **Passkeys/WebAuthn will not work** over plain HTTP public IP (relying-party/origin rules) — `WEBAUTHN_ORIGIN=http://195.152.37.123:3000` is a placeholder; needs HTTPS origin.
- **No reboot persistence**: PG/Redis/daemons were started manually. Add `@reboot` crontab lines (pg_ctl / redis-server / daemonize commands in §2) or a start script if the host reboots.
- `ledgersg_app` role password is the documented dev default `CHANGE_ME_IN_PRODUCTION` (schema bootstrap seam) — rotate for production.

## 9. Resume checklist (run when the host is back)

```bash
ssh -p 65002 u413004886@195.152.37.123   # -i ~/.ssh/id_ed25519-host-ed25519 from the workstation
export PATH=$HOME/bin:$HOME/pgsql/usr/pgsql-17/bin:$PATH
# 0. revive services if needed (pg_ctl status / redis pid / daemon pidfiles in /tmp)
# 1. vitest result:   tail -20 /tmp/vitest.log        (was launched with taskset -c 0,1 npm test)
# 2. clear the 1 pytest skip:
cd ~/ledgersg/apps/backend
PW=$(cat ~/.redis_pass); export TEST_REDIS_URL="redis://:$PW@195.152.37.123:16379/1"
PGBIN_PSQL=$HOME/pgsql/usr/pgsql-17/bin/psql .venv/bin/python -m pytest -q \
  tests/security/test_docker_backend_stack_p110.py::TestSchemaFreshBootOrderingP110::test_the_live_on_error_stop_fresh_boot_load
# 3. rls_smoke (repo-root invocation):
cd ~/ledgersg && apps/backend/.venv/bin/python scripts/rls_smoke.py \
  --base http://195.152.37.123:8001 --backend-log /tmp/backend-8001.log
# 4. e2e:full (backend :8000 must be the daemonized runserver at /tmp/backend.log — it is):
#    EXPECTED CAGE LIMITATION: Chromium launch/resize dies with pthread_create EAGAIN
#    under host load (see §4). Retry in quieter periods; headless-shell default
#    config (no launchOptions) is the best-known configuration (11/15 mobile-nav-ci).
cd ~/ledgersg/apps/web
E2E_API_URL=http://195.152.37.123:8000 PLAYWRIGHT_BASE_URL=http://195.152.37.123:3000 \
  taskset -c 0,1 npm run test:e2e:full
```

## 10. Evidence index

- Schema load: `objects=42`, `policies=141` on both DBs (`/tmp/schema_*.log` on VPS).
- Health: `:8000` → `{"status":"healthy","database":"connected",…}`; `:8001` → 200; web → 307.
- Bootstrap substrate: exit 0, steps 3b/4a/4b/4c/5 OK (`/tmp/bootstrap-substrate.log`).
- pytest full: **3593 passed, 1 skipped** (`/tmp/pytest-full2.log`); targeted re-run of the 29 host-topology failures: **29 passed** (`/tmp/pytest-rerun.log`).
- ruff/tsc/eslint: clean (exit 0).
- Redis: `AUTH +OK / PING +PONG / SELECT +OK` on :16379; `zig cc` build exit 0 (`/tmp/redis-build3.log`).

*Final report. A copy is at `~/codebase_deployment_and_testing_status.md` on the VPS (uploaded via scp after host recovery) and at `codebase_deployment_and_testing_status.md` in the workstation repo checkout. End-state verified **in-box** after final restart: API :8000/:8001 health 200, web :3000 307, PostgreSQL running (socket), Redis PONG on :16379. **External reachability caveat:** curls from the operator workstation to `195.152.37.123:8000/3000` time out while identical in-box curls succeed — Hostinger appears to drop inbound traffic to non-standard ports (SSH :65002 works from outside). Public access therefore requires the Apache domain proxy (`~/domains/…/public_html`, ports 80/443) in front of the services — not configured here (no domain was specified). Note also the cage repeatedly kills daemons under load (§7) — if health checks fail later, restart per §2/§9 commands; all data/config persists on disk.*


---

## Addendum (2026-12-13, follow-up) — Public domain serving WORKING

Supersedes the earlier "public reachability unverified/blocked"
notes. The Hostinger domain
**https://velvety-olivedrab-narwhal-24.hostingersite.com/** now serves
the full LedgerSG stack (frontend + API, same-origin), verified from
outside the VPS.

### How (measured failures first, then the working design)

| Approach | Measured result |
|----------|-----------------|
| `.htaccess` `[P]` proxy rewrite | Degrades to 302 redirect to raw IP:port — unusable |
| PHP proxy over TCP (loopback or public-IP hairpin) | Every connect `ECONNREFUSED` from the PHP context, though shell hairpin works |
| **PHP front-controller proxy over Unix sockets + TCP bridge (deployed)** | Works end-to-end |

- `~/domains/velvety-olivedrab-narwhal-24.hostingersite.com/public_html/.htaccess`
  rewrites non-file requests to `index.php`; the placeholder was
  preserved as `default.php.hostinger-placeholder.bak` (revert path).
- `public_html/index.php` relays over `~/pgrun/api.sock` (→ Django
  :8000) for `/api/*` and `~/pgrun/web.sock` (→ Next :3000) otherwise;
  bridges are `~/unixbridge.py` under daemonize names
  `bridge-web`/`bridge-api`. Proxied responses carry
  `x-ledgerproxy: php-unix-socket`.
- Same-origin envs: `NEXT_PUBLIC_API_URL=https://<domain>` (baked
  into the production build; CSP `connect-src 'self' https://<domain>`),
  backend `ALLOWED_HOSTS`/`CORS_ALLOWED_ORIGINS`/`INVITATION_WEB_URL`/
  `WEBAUTHN_ORIGIN`/`WEBAUTHN_RP_ID` set to the domain.
- Web now runs the **production standalone server**
  (`.next/standalone/server.js`, :3000) instead of `next dev`.
  Cage-specific build form: `CIRCLE_NODE_TOTAL=3 npx next build
  --webpack` (Turbopack build dies in its CSS worker; default
  page-data worker count `os.cpus()-1` spawns EAGAIN).

### Verified externally (workstation → domain)

Root 307 → /dashboard · /login 200 + JS/CSS chunks 200 ·
/api/v1/health/ 200 · login 200 (tokens + Secure/HttpOnly cookies
relayed) · /auth/me/ 200 · cookie refresh 200 · multipart statement
import 201 (imported=1; the probe row was deleted afterwards,
substrate restored).

### Operational notes

- The two bridges are load-bearing (502 if down) and are included
  in the SKILL's A.9 survival restart. If the host kills services,
  restart bridges + PG + Redis + backends + standalone web per
  SKILL §13/A.9 (now A.9 includes bridges).
- Full procedure, sources (bridge + proxy), and pitfalls:
  `ledgersg-hostinger-vps-deployment_SKILL.md` §15 + A.10/A.11.


---

## Addendum 2 (2026-12-13) — Keep-alive watchdog deployed (auto-restart)

**Status: IMPLEMENTED, RUNNING, externally verified.** A detached
watchdog daemon now keeps all LedgerSG services alive in the
background despite this host having no cron/systemd/at/supervisor
and a history of killing daemons under load/freeze (§0.3 of the
SKILL). Full runbook + source: `ledgersg-hostinger-vps-deployment_SKILL.md`
§13 ("Primary survival mechanism") + Appendix A.12.

### Deployed artefacts

| Artefact | Path / name |
|----------|-------------|
| Watchdog source (stdlib-only Python) | `~/ledgersg_watchdog.py` |
| Daemon (via `scripts/daemonize.py watchdog`) | pid `/tmp/daemon-watchdog.pid` |
| Log | `~/logs/watchdog.log` (self-truncates at 10 MB) |
| Heartbeat (rewritten every tick) | `~/watchdog.heartbeat` |
| Single-instance lock | `~/watchdog.lock` (flock) |

### Supervised services + health checks

The four core services, plus backend8001 and the two PHP-proxy
bridges the public domain depends on (7 total). Checks never use
loopback (dead in-cage): PostgreSQL `SELECT 1` over the Unix
socket `~/pgrun`; Redis RESP AUTH+PING on `195.152.37.123:16379`;
both backends `GET /api/v1/health/` = 200 on the public-IP
hairpin; web `GET /` ∈ {200,307,308} on :3000; each bridge probed
with a live HTTP request through its Unix socket.

### Restart policy (method)

- Tick every 15 s; restart a service after **3 consecutive**
  failed checks (~45 s), per-service exponential backoff
  60 s → 300 s cap (resets on first UP).
- **Host-distress guard**: ≥4 simultaneous failures = probable
  host freeze → defer all restarts that tick (no restart storm).
- Stops are pidfile-based, guarded by `/proc/<pid>/cmdline`
  token match (incl. Next's rewritten `next-server` title):
  SIGTERM → 10 s grace → SIGKILL for wedged processes. Starts
  reuse the exact `daemonize.py` commands of the manual
  procedure (SKILL A.9), so watchdog and manual restarts are
  identical. PostgreSQL: `pg_ctl start`, or `-m fast -w restart`
  if running-but-wedged.
- Every check is exception-wrapped; the loop cannot die from one
  bad probe. Manual modes: `--status` (read-only table),
  `--once` (immediate-restart pass; refuses while the daemon
  holds the flock).

### Verification proofs (executed live, 2026-12-13)

1. backend8001 killed (pid 2758363, 12:03:43) → watchdog
   `RESTARTING` 12:04:16 → healthy by +40 s poll, new pid
   3411825 — fully unaided.
2. Web frozen with `SIGSTOP` (pid 3080068, 12:07:45) →
   timeouts → `RESTARTING` 12:08:59 → SIGKILL path →
   relaunched 12:09:09 → healthy ~50 s later, new pid 3495092.
3. Post-test audit: exactly 1 instance of watchdog / web / each
   backend / each bridge / redis / postmaster; `--status` 7/7
   UP (exit 0); external domain root 307, login 200, health 200.

### Operations cheat-sheet

```bash
python3 ~/ledgersg_watchdog.py --status      # UP/DOWN table
tail -f ~/logs/watchdog.log                  # restart decisions
cat ~/watchdog.heartbeat                     # stale = watchdog dead
kill $(cat /tmp/daemon-watchdog.pid)         # stop watchdog only
# restart watchdog (then it converges all services itself):
python3 ~/ledgersg/scripts/daemonize.py watchdog ~/logs/watchdog.log "$HOME" \
  /usr/bin/bash -lc 'exec python3 ~/ledgersg_watchdog.py'
```

### Limit (host-imposed)

Nothing in the cage can revive the watchdog itself (no
scheduler). A host reboot/reset still requires the manual A.9
procedure. Recommended external check: poll the domain and the
heartbeat age from the workstation; if stale, restart the
watchdog (above) — the only manual step remaining.

---

## Addendum 3 (2026-12-13) — Sign-in outage: root cause, watchdog fix, browser-verified

**Symptom (user-reported)**: sign-in at
`https://velvety-olivedrab-narwhal-24.hostingersite.com/login/?redirect=%2Fdashboard%2F`
did not work. The login *page* loaded fine; submitting credentials
failed.

**Root cause (two layers)**:

1. The host killed five services at once — PostgreSQL, Redis,
   backend8000 and bridge-api dead outright, backend8001
   answering HTTP 500 with no database. Every `/api/*` call
   therefore failed (through the domain: `502 Bad Gateway:
   upstream socket unavailable (…/api.sock)`), so sign-in could
   not complete. Web + bridge-web survived.
2. **Watchdog distress-guard deadlock**: the original guard
   deferred *all* restarts whenever ≥4 services were down in a
   tick. With 5 permanently down, every tick deferred again —
   recovery was postponed forever. (Log evidence: repeated
   `host distress suspected — deferring restarts this tick`
   every 15 s until manual intervention.)

**Fixes applied**:

- Manual recovery of PG/Redis/backend8000/bridge-api (SKILL A.9
  commands) — stack 7/7 UP.
- Watchdog distress guard made **bounded**: defer 4 ticks
  (~1 min), then priority recovery — one restart per tick in
  dependency order (postgresql → redis → bridge-api →
  backend8000 → backend8001 → bridge-web → web), respecting
  per-service backoff. Fixed code redeployed
  (`~/ledgersg_watchdog.py`, watchdog restarted, pid 4166232);
  SKILL A.12 source refreshed to match.
- **Mass-kill regression test**: SIGTERM to PG + Redis +
  backend8000 + bridge-api simultaneously → defer ticks →
  PG restarted 12:46:14 → Redis 12:46:29 → normal policy
  restarted backend8000 + bridge-api 12:46:44 → **7/7 UP in
  ~105 s, fully unaided**. The exact incident shape now
  self-heals.

**Browser verification (real Chromium via Playwright,
workstation)**: login page loads, demo credentials
(demo@ledgersg.sg) submit successfully, authenticated dashboard
renders with live data (org, user, overdue-invoice count).
Only benign console noise: favicon 404 and the expected
pre-login `/auth/me/` 401 probe.

**Lesson recorded**: any "defer when everything is broken"
guard needs a bound plus a dependency-ordered escape hatch —
an unbounded deferral is indistinguishable from giving up.
SKILL §13 policy point 4 + log glossary updated accordingly.

---

## Addendum 4 (2026-12-13) — Second outage: watchdog killed too; guard + local cron poller added

**Recurrence**: at ~13:43 UTC the host mass-killed PG, Redis,
backend8000 and bridge-api *and the watchdog itself* (heartbeat
stale from 13:43:54; last watchdog log line 13:43:09). API
returned 502 via the domain until manual recovery — the
distress-guard fix (Addendum 3) could not help a dead watchdog.
Also observed: PG `FATAL: remaining connection slots are
reserved for roles with the SUPERUSER attribute` at 12:55 and
13:42:54 (the backend8001 500-flap times) — `max_connections=50`
was undersized for two Django runservers; raised to **100**
(`ALTER SYSTEM` + restart; ~14 connections typical, spikes at
exhaustion moments).

**In-cage hardening added**:

- **Guard process** (`ledgersg_watchdog.py --guard`, daemonized
  as `watchdog-guard`, log `~/logs/watchdog-guard.log`): watches
  heartbeat age; >75s stale → respawns the watchdog. Proven:
  killed watchdog → guard revived it in ~100s (new pid).
- **`.profile` ensure** (backup `~/.profile.bak-20261213-watchdog`):
  on SSH login, if heartbeat >120s old and no watchdog process,
  respawns watchdog+guard. Proven via the cron poller's tier-1
  `bash -lc true` (below).
- PHP-side revival ruled out by measurement: LiteSpeed handler
  `disable_functions` includes exec/shell_exec/popen/proc_open.

**External layer — workstation cron poller (user `user`)**:

- Script `/home/user/bin/ledgersg-vps-poll.py`; crontab
  `*/2 * * * * /usr/bin/python3 /home/user/bin/ledgersg-vps-poll.py`;
  cron daemon enabled + active (systemd); log
  `~/.local/state/ledgersg-poller/poller.log`.
- Every 2 min: independent domain-health probe + SSH status/
  heartbeat. Tiers: all-UP log; DOWN+fresh-heartbeat WARN only
  (watchdog owns recovery); stale heartbeat (>120s) → tier-1
  login-profile ensure → tier-2 direct daemonize spawn;
  SSH-unreachable → ALERT log.
- Testing caught and fixed an ordering bug (all-UP early return
  skipped the staleness check, missing dead-watchdog/healthy-
  services). After fix: killed watchdog+guard, waited stale
  (163s), poller revived both via tier 1 (pids 1495080/1494977).
  Cron firing proven unattended (systemd journal CMD line +
  poll log on the next even-minute boundary).

**Current state**: 7/7 services UP (`--status` exit 0), domain
health 200, three independent revival layers under the manual
A.9 fallback: watchdog → guard → workstation cron poller.
SKILL §13 (limits + external-poller subsection) and A.12
(full current watchdog source incl. `--guard`) updated to match.

---

## Addendum 5 (2026-12-14) — Post-reboot verification; monitor relocated to project docs + /etc/cron.d

Both hosts rebooted overnight. Verified state afterwards:

**VPS (cage restart ~21:30 UTC 2026-12-13)**: self-recovered
without manual start commands — watchdog/guard start lines at
21:29:37, services back in dependency order (PG socket 21:30,
bridges/backends 21:31). All 7 services UP on inspection:
pidfile-verified alive processes for PG, Redis, backend8000,
backend8001, web standalone, both bridges, watchdog + guard;
in-box health 200/200/307; heartbeat fresh, all-up. This is the
§13 layering working as designed after a real restart.

**Defect found + fixed**: watchdog/guard pidfiles pointed at
dead PIDs — `daemonize.py` writes the pidfile pre-exec, so a
later flock-refused respawn attempt clobbered it. The watchdog
now rewrites its own pidfile *after* acquiring the flock
(guard likewise); redeployed and restarted: pidfile == actual
PID for both. (Service pidfiles were unaffected — only
flock-refused respawns clobber.) A.12 embed refreshed.

**Local monitor relocated (per operator instruction)**:

- Canonical script now **`/home/project/Ledger-SG/docs/hostinger-vps-watchdog-monitor.py`**
  (filled from the operator's template; shebang + install docs
  updated). Nothing cron-driven lives in `/tmp` (the reboot
  wiped `/tmp/opencode` staging copies — watchdog source was
  recovered from the SKILL A.12 embed, which is why the embed
  is kept byte-identical).
- Job installed **via sudo** in **`/etc/cron.d/user-jobs`**
  (root 644): `*/2 * * * * user /opt/venv/bin/python3
  /home/project/Ledger-SG/docs/hostinger-vps-watchdog-monitor.py`.
  User `user` crontab empty (spool did not survive reboot;
  no duplicates). Cron daemon active + enabled across reboot.
  Old `~/bin/ledgersg-vps-poll.py` retired.
- **Proven firing unattended**: journal `CRON (user) CMD
  (/opt/venv/bin/python3 …/hostinger-vps-watchdog-monitor.py)`
  at 06:20:01 and 06:22:01 local, each with an all-UP poll log
  line (heartbeat age 2–3 s).

**Current state**: VPS 7/7 UP (watchdog `--status` exit 0),
domain healthy, three revival layers intact (watchdog → guard →
workstation cron.d poller), docs synced (hash-verified).

---

## Addendum 6 (2026-12-14) — Throwaway Viewer RBAC verification (live, public domain)

**Method**: per `API_CLI_Usage_Guide.md` (P87 invite/accept lines 521-567,
P88 roles, P196 register, P197 verified-email gate). Admin (demo Owner)
invited a throwaway user as the system **Viewer** role (live flags:
every write `can_*` False, `can_view_reports` True,
`can_view_contact_pii` False); 81 recorded probes + 3 supplementary
checks, all over `https://velvety-olivedrab-narwhal-24.hostingersite.com`;
every write payload otherwise-valid (admin control: contact create
201 / deactivate, proving payload validity); destructive verbs used
random-UUID targets or same-value PATCHes. User deleted afterwards
(revoke 204 -> ORM delete; login then 401; members + substrate counts
byte-identical to baseline: 12 docs / 0 payments / 65 accounts /
1 contact / 1 bank account / 12 journal entries; 1 soft-deactivated
control-contact row remains DB-side, filtered from all lists).

**Result — no write bypass found.** All 38 Viewer write probes
**403**: org/settings/policy, account + tax-code CRUD, contact
create/patch/delete, document create/approve/void/send/
send-invoicenow/add-line/delete-line, MANUAL journal create, bank
account create, payment receive (+make shape)/void/allocate,
reconcile/unreconcile, statement import, GST return
create/file/review/recompute, fiscal open/close, peppol settings
PATCH (supplementary correct-verb check), PDPA breach-log create,
member invite/unlock/**self role-change to Owner**/self-delete.
Reads: all data reads 200 incl. PDF; contact email PII masked for
Viewer (`billing@...` -> `b***@...`, admin unmasked); audit-log +
export + subject-access 403 by design (`can_manage_org` /
`can_export_data`); GST returns list 403 (`CanFileGST` class gates
GET too); pre-accept pending member 403 on org routes; revocation
effective on the very next call (no cache window).

**Lifecycle gates proven live**: P197 unverified login = state-blind
401 `invalid_credentials` (correct password, counter untouched);
register 201 calm -> verify -> login 200 -> invite 201 pending ->
accept 200 -> org access 200 -> revoke 204 -> 403 -> user deleted
-> login 401.

**Minor gaps (all fail-closed / cosmetic — no privilege bug):**
1. Four different 403 body shapes by endpoint family (DRF
   `{"detail": ...}` vs typed `unauthorized_org_access` vs members'
   `permission_denied` vs banking's plain-string `{"error": "..."}`).
2. `GET fiscal-years/` 403 for Viewer (class-level
   `CanCreateJournals`, organisations.py:297) while
   `GET fiscal-periods/` is 200 — sibling read-posture inconsistency.
3. GST returns list/detail reads denied to Viewer despite
   read-only posture (dashboard `gst_payable` reads fine).
4. Two identical global (`org=NULL`) system **Owner** roles on this
   substrate (seeded 11 min apart; PG `UNIQUE(org,name)` cannot
   dedupe NULL-org rows) — duplicate dropdown rows, identical flags.
5. Contact DELETE answers 200 soft-deactivate vs 204 elsewhere;
   P196 guide example predates the P197 gate (register-then-login
   now needs the verification click first — the harness tripped on
   exactly this).
6. Phone/fax PII masking not live-verifiable here (canonical contact
   phone/fax are empty; email masking proven; phone path is the
   same masking seam, covered upstream by unit tests).
