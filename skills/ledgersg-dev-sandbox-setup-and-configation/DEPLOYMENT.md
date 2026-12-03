# Deployment Guide — LedgerSG

**Deploy the entire application (backend + frontend) on a freshly installed
host, starting from `git clone`.** LedgerSG ships as two applications over
one PostgreSQL database plus one Redis: a Django 6 REST API (`apps/backend`),
a Next.js 16 web app (`apps/web`), PostgreSQL 16+ with a hand-written SQL
schema (the source of truth — Django migrations are permanently disabled),
and Redis (the Django cache AND the Celery broker).
**This revision (2026-12-01, session 148 / P64)** was re-verified on
a FULLY-RECYCLED fresh sandbox — the sixth and deepest recycle class
since P49 (the clone, the venv, node_modules, Redis AND the PG
binaries + data dir were all taken) — so the §1–§11 path ran
end-to-end from nothing: the rootless PG 17 install, the roles + both
databases + the v1.2.3 schema load (30 domain tables + 47
NUMERIC(19,4) columns, exact), Redis 8.0.2 rootless, the venv +
npm ci + chromium-1208, the daemonised stack (:8000, :8001 as
ledgersg_app, :3000), the §9 bootstrap, `make substrate-reset` →
the canonical 12/0/aged 1417.00. The P64 headline: the audit-log
INSERT policy scoping (the §18 block — the WITH CHECK (TRUE)
forgery surface closed, proven live as ledgersg_app; plus the
second face: the ORM's INSERT ... RETURNING read is governed by the
SELECT policy, so pre-org LOGIN/LOGOUT rows never landed in
production — the SELECT NULL branch restores them). The prior
revision preambles moved to §16 (the appendix at the end — the
history is preserved verbatim; the guide now leads the document).

---

## Step-by-step overview

> **The fast path for sandbox rebuilds:** if you are rebuilding a
> recycled dev sandbox (not deploying to a fresh production host), the
> condensed, deviation-proofed version of §2–§9 — with the three
> conventions that cost previous sessions real time (the
> `test_ledgersg_dev` DB name · the `ledgersg_app` /
> `CHANGE_ME_IN_PRODUCTION` password · the `LOG_DIR` default) and the
> troubleshooting table for every observed failure shape — is
> `docs/ledgersg-dev-sandbox-setup-and-configation_SKILL.md` (written
> and validated end-to-end on a fully-wiped sandbox, P80). This
> document remains the authoritative full guide.

| Step | Section | What you end up with |
|---|---|---|
| 0 | §1 | Prerequisites checked |
| 1 | §2 | The repo cloned |
| 2 | §3 | PostgreSQL running on :5432, role + both databases created |
| 3 | §4 | The SQL schema loaded (BOTH databases) |
| 4 | §5 | Redis running on :6379 |
| 5 | §6 | Backend venv installed, `manage.py check` green |
| 6 | §7 | Backend verified: full pytest suite green |
| 7 | §8 | Backend serving on :8000 |
| 8 | §9 | Frontend installed and serving on :3000 |
| 9 | §10 | (Optional) Celery worker for async tasks |
| 10 | §11 | End-to-end verification checklist |
| 11 | §12 | Production notes (Gunicorn, secrets, cookies, backups) |
| — | §13 | Updating an existing deployment |
| — | §14 | Common issues |
| — | §15 | Pushing changes to this repository |

### §0 The production path in one page (P58/DOC-P58-L2)

Sections §1–§11 describe the **verified developer path** (the
`development` settings module, `runserver`, `npm run dev`). A production
operator follows the SAME step order with these changes — the guide is
one story, not two:

| Step | Developer path (§1–§11) | Production change |
|---|---|---|
| 1. Clone | `git clone https://github.com/nordeim/ledgersg.git` | identical |
| 2–3. PostgreSQL + schema | rootless PG under `$PG_BASE`, role `ledgersg` SUPERUSER for the schema load | any managed/system PostgreSQL 16+; load the schema with the SUPERUSER, then run the app as `ledgersg_app` (§12.3: rotate its password) |
| 4. Redis | rootless on :6379 | a managed/clustered Redis is fine — point `REDIS_URL` at it |
| 5–6. Backend install | `.venv` + `pip install -e ".[dev]"` + pytest | `pip install -e .` (no dev extras) — the suite is CI's job, not the prod host's |
| 7. Backend serving | `runserver` (development settings) | **`DJANGO_SETTINGS_MODULE=config.settings.production`**, `DEBUG=false`, a real `SECRET_KEY`, real `ALLOWED_HOSTS`, `REDIS_URL`, `CORS_ALLOWED_ORIGINS` in `apps/backend/.env`; serve with **gunicorn** on a local port (§12.1 unit) behind nginx (§12.2) |
| 8. Frontend | `npm run dev` on :3000 | **`npm run build:server`** (the ONLY supported build — standalone) then `npm start` / `node .next/standalone/server.js` (§12.1 web unit); set `NEXT_PUBLIC_API_URL` to the public API origin at BUILD time |
| 9. Celery | optional | run the worker + beat units (§10, §12.1) |
| 10. Verify | §11 checklist against localhost | the same curls against the public origin; the prod-CSP smoke (`scripts/prod-csp-smoke.js`) |
| 11. TLS | — | terminate TLS at nginx with certbot on BOTH server blocks (web :3000 proxy + API :8000 proxy — §12.2); `SECURE_SSL_REDIRECT` warnings apply |

One-page TL;DR: **clone → PG + schema → Redis → backend venv (prod
settings, gunicorn) → frontend `build:server` (standalone) → nginx + TLS
for both → systemd units → verify with the §11 curls.**


---

## 1. Prerequisites

- **Python 3.12+** with `venv` (on Debian/Ubuntu: `sudo apt-get install python3.12 python3.12-venv` — the bare `python3` may lack ensurepip). The canonical manifest is
  `apps/backend/pyproject.toml` (`pip install -e ".[dev]"`). The root
  `requirements.txt` is a stale second manifest — do not use it.
- **Node.js 20+** with npm. `apps/web/package-lock.json` is the lockfile.
- **A reachable PostgreSQL 16+**. The **rootless install in §3 is the
  documented and verified method** and needs no root. Any other PostgreSQL —
  system service, Docker, or a managed instance — works identically; the
  application only ever sees `DB_*` variables. The §3 script defaults its install prefix to the sandbox layout `/home/z/my-project/pg` — export `PG_BASE="$HOME/pg"` first on any other host (P18/DOC-M9; everything derives from it). One caveat: the schema file's
  DO blocks CREATE ROLEs, so the **loading role must be SUPERUSER** (the dev
  role `ledgersg` is created SUPERUSER for exactly this reason; the runtime
  application role is `ledgersg_app`, which the schema grants and RLS binds).
- **A reachable Redis 7.x or 8.x** on `:6379` (or set `REDIS_URL`; the 6.4.0 pin in pyproject is the Python client, not the server — both server majors are verified). Rootless
  method in §5.
- `git`, `curl`, and on Debian/Ubuntu `apt-get` (for the rootless
  PostgreSQL/Redis package extraction).
- Ports free: **3000** (web), **8000** (API), **5432** (PostgreSQL),
  **6379** (Redis).

## 2. Clone the repository

```bash
git clone https://github.com/nordeim/ledgersg.git
cd ledgersg
```

Nothing is read from the repo root `.env` — each app has its own audited
template (backend: 17 settings-read vars, all listed — ENABLE_ADMIN and LOG_DIR included; web: live vars +
a clearly-marked reserved section):

```bash
cp apps/backend/.env.example apps/backend/.env
cp apps/web/.env.example    apps/web/.env.local
```

Edit `apps/backend/.env` now: set `SECRET_KEY` (the production settings
refuse to boot on the placeholder — H-06 gate), `ALLOWED_HOSTS`,
`CORS_ALLOWED_ORIGINS` (must include the web origin), and the `DB_*` values
matching §3. Edit `apps/web/.env.local`: `NEXT_PUBLIC_API_URL` pointing at
the backend (browser-facing; `http://localhost:8000` for dev) and
`NEXT_OUTPUT_MODE` (`standalone` for server mode — see §9).

## 3. Install PostgreSQL (rootless — the verified path)

`docs/setup_pg_z.sh` installs PostgreSQL without root (Debian/Ubuntu:
`apt-get download postgresql-17 …` extracted with `dpkg-deb -x` into a
user-owned prefix), initialises it on `:5432` loopback-only, and starts it:

```bash
bash docs/setup_pg_z.sh
# [pg] ready: postgresql://postgres:postgres@127.0.0.1:5432/app_db
```

The script's own database (`app_db`) belongs to a sibling repo's contract —
LedgerSG creates its own role and databases (run once; SUPERUSER is
required because the schema CREATEs ROLEs in DO blocks):

```bash
# PGBIN derives from PG_BASE (P18/DOC-M9 + P19/X-M4 — the hardcoded
# sandbox path broke the fresh-host story on any other prefix). NOTE
# (P20/X-L4): the resolved MAJOR is printed by setup_pg_z.sh ("[pg]
# resolved major: 17"); export PG_MAJOR to match it — the shell cannot
# see the script's internal variable, so the :-17 fallback below is a
# default, not a probe.
export PG_BASE="${PG_BASE:-/home/z/my-project/pg}"   # adjust to your host
export PG_MAJOR=17                                    # = the major §3 printed
PGBIN="${PG_BASE}/root/usr/lib/postgresql/${PG_MAJOR}/bin"
"$PGBIN/psql" -h 127.0.0.1 -U postgres -d postgres -c \
  "CREATE ROLE ledgersg WITH LOGIN PASSWORD 'ledgersg_secret_to_change' SUPERUSER;"
for db in ledgersg_dev test_ledgersg_dev; do
  "$PGBIN/psql" -h 127.0.0.1 -U postgres -d postgres -c "CREATE DATABASE $db OWNER ledgersg;"
done
```

(When prompted, the postgres role's password is `postgres`. On a system
PostgreSQL, use its superuser for these two commands instead.)

Lifecycle (P20/X-M1: every path below derives from `$PG_BASE` — the
hardcoded sandbox paths broke stop/status on any other prefix; the logs
live under `${PG_BASE}/log/`):

```bash
"$PGBIN/pg_ctl" -D "${PG_BASE}/data" status
# stop / restart: same command with "stop" / "restart"
```

**P39 troubleshooting — the recycled-host recovery (walked live,
session 76):** if the data directory SURVIVED an unclean shutdown (a
killed VM/container — `PG_VERSION` still present) but the server
refuses to start with `FATAL: could not open directory "pg_notify"`,
the EMPTY housekeeping subdirectories were lost (some sandboxes/backup
tools drop empty dirs). Recovery: recreate them and let WAL recovery
run — no `initdb`, no data loss:

```bash
cd "${PG_BASE}/data"
mkdir -p pg_commit_ts pg_dynshmem pg_notify pg_replslot pg_serial \
         pg_snapshots pg_stat pg_stat_tmp pg_tblspc pg_twophase \
         pg_logical/snapshots pg_logical/mappings
chmod 700 pg_commit_ts pg_dynshmem pg_notify pg_replslot pg_serial \
          pg_snapshots pg_stat pg_stat_tmp pg_tblspc pg_twophase
"$PGBIN/pg_ctl" -D "${PG_BASE}/data" -l "${PG_BASE}/log/postgres.log" \
    -w -t 30 -o "-p 5432" start
# the log shows "database system was not properly shut down; automatic
# recovery in progress" → "redo done" — then the roles/databases/schema
# survive intact (verify with §4's own queries)
```

**P63 troubleshooting — the partially-survived ROOT prefix (walked live,
session 146, both shapes the same morning):** a recycle can keep the
`pg/root` **binaries** (initdb present) while dropping parts of the
extracted **share** tree — then `bash docs/setup_pg_z.sh` (pre-P63 its
extraction guard checked only initdb) skipped the re-extraction and
`pg_ctl start` died:

```
FATAL:  could not open directory ".../pg/root/usr/share/postgresql/17/timezonesets":
        No such file or directory
HINT:  This may indicate an incomplete PostgreSQL installation...
```

The P63 fix makes the script's guard require BOTH sides (the initdb binary
AND the `usr/share/postgresql/<major>/timezonesets` sentinel), so
**re-running `bash docs/setup_pg_z.sh` now re-extracts the debs over the
partial tree and starts cleanly** (the extraction is idempotent; the deb
cache under `${PG_BASE}/deb` survives these recycles). The same session
also hit the P39 data-dir shape right after the WAL-recovered boot
(`pg_notify` missing) — the two shapes compose: re-run the script, then
apply the P39 mkdir repair above if the log still shows a missing
housekeeping subdirectory.

On another host, any PostgreSQL works — keep the `DB_*` values in
`apps/backend/.env` in lockstep. See `skills/rootless-postgresql/SKILL.md`
for the full runbook (the `skills/` folder is reference material, not part
of the build).

## 4. Load the SQL schema (SQL-First — never run migrations)

The schema is the source of truth; Django models are unmanaged mirrors
(`managed = False`, `MIGRATE = False`). Load it into **both** databases —
`test_ledgersg_dev` is what the pytest suite runs against (P62/BE-C1:
`config/settings/testing.py` reads `DB_NAME` from the environment only —
the default `test_ledgersg_dev` applies locally regardless of
`apps/backend/.env`; CI sets the same value explicitly. Pre-P62 the
documented dev `.env`'s `DB_NAME=ledgersg_dev` leaked through decouple's
AutoConfig walk and silently retargeted the local suite — and any
unflagged pytest invocation — at the DEV database):

```bash
cd apps/backend
export PGPASSWORD=ledgersg_secret_to_change
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev     -f database_schema.sql
psql -h 127.0.0.1 -U ledgersg -d test_ledgersg_dev -f database_schema.sql
```

Verify (a fresh v1.2.4 load carries 29 domain tables + 1 view in the
seven domain schemas this query counts = 30; the token-blacklist (§15b)
and Django framework tables (§15c) live in `public` and are NOT counted
here — the count is 30 on any schema-load-only host. A database that
ever ran `manage.py migrate` historically carries extra legacy rows in
`core` and counts higher; only the 30 are required. Money at 19,4):

```bash
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('core','coa','gst','journal','invoicing','banking','audit');"
# 30
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -tAc \
  "SELECT count(*) FROM information_schema.columns WHERE table_schema IN ('core','coa','gst','journal','invoicing','banking','audit') AND data_type='numeric' AND numeric_precision=19 AND numeric_scale=4;"
# 47
# P65/BE-M1 — the audit-log write surface is FULLY closed (v1.2.4 §19:
# the SECURITY DEFINER writer audit.append_event is the ONLY INSERT path;
# there is NO INSERT policy — direct INSERT by any non-superuser role is
# denied. Pre-v1.2.4 the scoped policy still admitted two shapes, both
# proven live as ledgersg_app: the NULL-org noise row and the
# self-set-context org-attributed row):
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -tAc \
  "SELECT count(*) FROM pg_policies WHERE schemaname='audit' AND tablename='event_log' AND cmd='INSERT';"
# 0
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -tAc \
  "SELECT p.proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='audit' AND p.proname='append_event';"
# {"search_path=pg_catalog, audit, public}
```

**Existing database on schema ≤ v1.0.2?** Do not re-load. Apply the §16
in-place widening block at the end of `database_schema.sql` (monetary
columns 10,4 → 19,4; idempotent — it skips when nothing remains):

```bash
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -f - < <(sed -n '/^-- §16/,/^-- §17/p' database_schema.sql)
```

**Existing database on schema v1.1.0 (post-widening, pre-P15)?** Apply the
§17 RLS-completion block (idempotent DO blocks — safe to re-run):

```bash
cd apps/backend
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -f - < <(sed -n '/^-- §17/,/^-- ╚══/p' database_schema.sql)
# Verify: every tenant table has row-level security enabled
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -c \
  "SELECT n.nspname||'.'||c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('core','gst','audit','invoicing','banking','journal','coa') AND c.relkind='r' AND NOT c.relrowsecurity AND c.relname NOT IN ('app_user','currency','account_type','account_sub_type');"
# (expected: 0 rows — only the documented globals are un-scoped)
```

**Existing database on schema v1.2.0 (pre-P17)?** Apply the §15c block
(idempotent `CREATE TABLE IF NOT EXISTS` — safe even on databases that
already carry some of these tables):

```bash
cd apps/backend
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -f - < <(sed -n '/^-- §15c/,/^-- §16/p' database_schema.sql)
```

The §15c tables let the pytest suite run transactional test classes — the
teardown flush needs `django_session` / `django_admin_log` /
`django_content_type` (the P17 fresh-host gap: on a schema-only v1.2.0
database every transactional teardown errored out).

**Existing database on schema v1.2.2 (pre-P64)?** Apply the §18 audit-
INSERT-policy scoping block, then §19 (both idempotent; the standing
gates `apps/backend/tests/security/test_audit_log_insert_policy_p64.py`
and `test_audit_log_secdef_writers_p65.py` pin the shapes):

```bash
cd apps/backend
sed -n '/^-- §18  AUDIT INSERT POLICY SCOPING/,/^-- §19/p' database_schema.sql | grep -vE '^-- ' > /tmp/section18.sql
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev     -f /tmp/section18.sql
psql -h 127.0.0.1 -U ledgersg -d test_ledgersg_dev -f /tmp/section18.sql
```

**Existing database on schema v1.2.3 (pre-P65)?** Apply the §19
SECURITY-DEFINER-writer block (idempotent — CREATE OR REPLACE FUNCTION
+ DROP POLICY IF EXISTS; the emission layer calls it through
`AuditEventLog.emit`):

```bash
cd apps/backend
python3 - <<'PY'
src = open('database_schema.sql').read()
start = src.index('-- §19  AUDIT SECURITY-DEFINER WRITER')
end = src.index('-- VERSION CHANGELOG', start)
open('/tmp/section19.sql','w').write(src[start:end])
PY
psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev     -v ON_ERROR_STOP=1 -f /tmp/section19.sql
psql -h 127.0.0.1 -U ledgersg -d test_ledgersg_dev -v ON_ERROR_STOP=1 -f /tmp/section19.sql
```

**Never run `python manage.py makemigrations`** — schema changes are
hand-written DDL patches + version bump + model alignment, gated by
`tests/invariants/test_schema_conformance.py`.

## 5. Install Redis (rootless)

The backend 500s every org-scoped request with `tenant_context_error`
without Redis (the membership cache). Rootless install on Debian/Ubuntu:

```bash
mkdir -p ~/redis/deb ~/redis/root && cd ~/redis/deb
apt-get download redis-server redis-tools liblzf1
for f in *.deb; do dpkg-deb -x "$f" ~/redis/root/; done
export LD_LIBRARY_PATH=~/redis/root/usr/lib/x86_64-linux-gnu
~/redis/root/usr/bin/redis-server --daemonize yes --port 6379 \
  --dir ~/redis --save '' --appendonly no
~/redis/root/usr/bin/redis-cli -p 6379 ping   # PONG
```

(`liblzf1` is required by the extracted redis binaries. A system
`redis-server` or a managed Redis is equally fine — point `REDIS_URL` at it.)

### 6b. Seed the Peppol housekeeping beat tasks (P81 — once, after §6)

The repo's Celery beat uses django-celery-beat's DatabaseScheduler,
which schedules NOTHING until `PeriodicTask` rows exist. P81 ships the
documented seeder (idempotent — safe on every bootstrap):

```bash
cd apps/backend
.venv/bin/python ../../scripts/seed_beat_tasks.py
# → [seed-beat] created: peppol-status-poll-sweep   (every 15 min)
# → [seed-beat] created: peppol-transmission-cleanup (daily, 90-day)
# → [seed-beat] created: peppol-overdue-sweep        (daily)
```

Without it: the delivery-status backstop poll never runs, the 90-day
transmission-log cleanup never runs, and no document is ever MARKED
overdue (the state machine's OVERDUE branch — the pre-P81 gaps the
external audit verified).

## 6. Backend install

```bash
cd apps/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python manage.py check     # 0 errors (1 known django_ratelimit W001)
```

**P62/DOC-M2 — the venv prerequisite (hit live on the fourth-recycle fresh
host):** `python3 -m venv` needs `ensurepip`, which a bare Debian host does
not carry — the failure reads *"The virtual environment was not created
successfully because ensurepip is not available … apt install
python3-13-venv"*. Rootless hosts cannot `apt install`; the two verified
workarounds (both exercised 2026-11-30): create the venv from any
interpreter that carries pip's bootstrap (`/path/to/pip-carrying-python -m
venv .venv` — this sandbox's venv-python 3.12.16 worked; the project floor
is `requires-python = ">=3.12"`), or `uv venv .venv` + `uv pip install -e
".[dev]"`. Where root IS available, `apt install python3-venv` is the
canonical fix.

## 7. Backend verification (the suite must be green)

```bash
export DB_NAME=test_ledgersg_dev DB_USER=ledgersg DB_PASSWORD=ledgersg_secret_to_change \
       DB_HOST=127.0.0.1 DB_PORT=5432
pytest --reuse-db --no-migrations -q
# expected (post-2026-12-04 P87): 1367 passed, 0 failed, 0 skipped
# (1328 + the membership-cache batch's 5; the corpus-truth gate pins the docs to scripts/status_manifest.json)
# — the ZERO-SKIP suite holds (P67 closed the last dead skip, the H-08
# vacuous deferral: a test whose whole body was a docstring + pytest.skip
# over a feature shipped in P5/C-2; its real body now runs + the 6-test
# no-vacuous-skips standing gate
# tests/security/test_no_vacuous_skips_p67.py [an AST walk: no test
# function may be a docstring + a sole unconditional pytest.skip call])
# (P71: +13 the no-dead-migrations standing gate
# tests/security/test_no_dead_migrations_p71.py [the SQL-First posture's
# own seam: no LOCAL app may ship a migrations/ directory, no LOCAL
# app-config may register a pre/post-migrate signal handler — the
# migration machinery is retired; the schema is THIS repo's
# database_schema.sql loaded in §4; the P70 report's suggested-next
# class, closed RED-first: the register (common/migrations/ + the
# pre-migrate wiring in common/apps.py) deleted with it]; the
# deletions remove zero tests; at P70 the count was 1257; the same
# sprint closed the pytest advisory PYSEC-2026-1845 in-range on the
# dev-group pin [9.0.2 -> 9.0.3 — the pip-audit walk's first finding,
# proven inert: the suite moved by the gate's own 13 tests only])
# (P70: +10 the no-dead-settings-keys standing gate
# tests/security/test_no_dead_contract_classes_p70_settings.py [a
# reference walk over the config/settings seam: no non-contract settings
# key may be zero-referenced — the 4-key dead register deleted with it
# {the scaffold-era decimal/financial trio + the no-op migrations flag}];
# the deletions remove zero tests; at P69 the count was 1247)
# (P69: +9 the no-dead-contract-classes standing gate
# tests/security/test_no_dead_contract_classes_p69.py [a reference walk
# over the serializer/permission/exception/model/flat-service/middleware
# seams: no contract-layer def may be zero-referenced — the 27-name
# register deleted with it, the P68 gate's flat-service-module hole
# closed]; the deletions remove zero tests [all 27 were never referenced
# by any test]; at P68 the count was 1238)
# (P68: +9 the no-dead-service-methods standing gate
# tests/security/test_no_dead_service_methods_p68.py [a reference walk:
# no service-layer def may be zero-referenced across the whole tree] −
# 7 the TestMoneyClass tests deleted WITH the dead `Money` class [the
# P0/L-06 residue — 8 zero-reference service methods, the class, the
# py-moneyed + next-themes never-imported deps, the never-rendered
# match-suggestions component]; at P67 the count was 1236)
# (+7 on P66: the 4 never-executing rate-limit/contract tests now run
#  [the register 5/hour + login 10/min 429s + the DRF user throttle 5/min,
#  the DRF import-time class-attribute binding fixed via the double
#  monkeypatch, the stale-skipped trial-balance contract] + the 6-test
#  no-dead-skips standing gate; at P66 the count was 1229/1 skipped —
#  that skip was the now-closed H-08 deferral)
# (+11 the P65 SECURITY-DEFINER-writer gates [the §19 definer path, the
#  closed direct-INSERT shapes, the guards] + the version-gate pin move
#  v1.2.3 -> v1.2.4; at P64 the count was 1207 = 1199 + the 7 audit-policy
#  gates + the version-gate split)
# (+7 the P64 audit-policy gates [the §18 scoped INSERT+SELECT policies,
#  the emission contract] + the version-gate split that moved the pin to
#  v1.2.3; the historical counts follow:)
# (+12 the P48 gates: the posting-basis truth — the creation-recognition
# double-post fixed [a payment created WITH partial allocations posts its
# allocated slice's AR/AP leg exactly once] + the FX-basis consistency
# [every posting leg in the base currency] + the unallocate recognition
# [the release path returns the creation-backed slice];
# +16 the P47 gates: the netting + the deposit-based posting)
# (+5 the P45 gates: the documents list's related_document_id filter —
#  the already-credited query the credit-note creation UI consumes;
#  unchanged by P41–P44 on the counts they carried — FE-only sprints,
#  the full suite re-run each)
# (the P40 gates: the original-invoice reference on the document detail
#  serializer + the bounded query seam; the P39 gates: the emailed-PDF
#  credit-note gates; the P38 gates: the credit-note InvoiceNow gates +
#  the Celery web-process wiring; the P37 gates: the credit-note
#  reference truth; the P24-era suite
#  was re-verified 969P on a fresh clone — the role `ledgersg_app` must
#  still carry the schema's dev default password
#  `CHANGE_ME_IN_PRODUCTION` for the RLS tests)
pytest tests/invariants -q    # 34 passed (conformance, capacity, balances,
                              # filed-return immutability, GST lock, RLS)
pytest tests/security -q      # 83 passed, 3 skipped (RLS, tokens, cookies,
                              # posture gates incl. the service-key gate)
```

(The `DB_NAME` export overrides `apps/backend/.env` — which points at the
dev database — so the runner targets the pre-initialised `test_ledgersg_dev`
instead of prompting to destroy `ledgersg_dev`. And note: `manage.py test` is
NOT this repo's runner — the custom SchemaTestRunner it would use targets
`DB_NAME` too; always drive the suite with pytest as above.)

**P62/BE-C1 — the export is now belt-and-braces, and a bare `pytest` is
safe.** Pre-P62, three seams cooperated to make an unflagged `pytest` destroy
the dev database on any host with `apps/backend/.env` present: (1) the
testing settings read `DB_NAME` through decouple, whose `AutoConfig` walk
stops at the dev `.env` (`DB_NAME=ledgersg_dev`), retargeting `TEST.NAME` at
the DEV database; (2) pytest-django's default (no `--reuse-db`) drops and
recreates `TEST.NAME` empty; (3) without `--no-migrations` it migrates the
empty shell (`django_migrations` + `django_content_type` into `core`, nothing
else — unmanaged models recreate nothing). Proven by execution twice on
2026-11-30 (`7 failed, 189 passed, 1022 errors`; `ledgersg_dev` at 2 tables;
every auth endpoint 500ing). The P62 fix closes all three at the root:
`config/settings/testing.py` reads `DB_NAME` from the **environment only**
(the `.env` walk cannot retarget the suite; the CI env-var contract is
honored identically — `DB_NAME: test_ledgersg_dev` in ci.yml), and
`pytest.ini`'s `addopts` carries `--reuse-db --no-migrations` (a bare
`pytest` is byte-equivalent to `make test`). The export above stays: it is
harmless, explicit, and matches CI's shape. After a schema change, force the
fresh-DB path explicitly with `pytest --create-db` (then re-check §4's
counts — the SQL-First contract). The standing probe:
`apps/backend/.venv/bin/python scripts/p62-probe-test-db-contract.py` (4/4
scenarios: the leak, the env-var override, the addopts guard, the
documented-flags controls).

## 8. Run the backend

Development:

```bash
python manage.py runserver 127.0.0.1:8000
curl http://127.0.0.1:8000/api/v1/health/
# {"status": "healthy", "database": "connected", "version": "1.0.0"}
```

Production serves with Gunicorn (the `production` settings module). Three
requirements: the **`LOG_DIR` directory must exist and be writable by
the service user** before the boot (the file handler logs there — see
`apps/backend/.env.example`), `SECRET_KEY` must be real (§12), and
**static files must be collected before the first boot** — production
uses WhiteNoise's `CompressedManifestStaticFilesStorage` (P17/BE-L4),
which requires the `staticfiles/` manifest; without `collectstatic`
every static URL 404s and HTML surfaces that reference `{% static %}`
(the browsable API, `/admin/` under `ENABLE_ADMIN`) raise
"Missing staticfiles manifest entry":

```bash
sudo mkdir -p /var/log/ledgersg && sudo chown $SERVICE_USER /var/log/ledgersg
# or set LOG_DIR in .env to a directory you own
# Collect static files (idempotent; safe to re-run after upgrades):
DJANGO_SETTINGS_MODULE=config.settings.production \
python manage.py collectstatic --noinput
DJANGO_SETTINGS_MODULE=config.settings.production \
gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3
```

## 9. Frontend install and run

```bash
cd apps/web
npm install
npx playwright install chromium   # once per environment (e2e suites)
# (on a bare Debian/Ubuntu host: npx playwright install --with-deps chromium
#  installs the system libraries headless chromium needs)
```

Development server (hot reload; expects the backend on :8000):

```bash
npm run dev          # http://localhost:3000
```

Production server build (standalone — the ONLY supported build since
P10/M-12; the static-export mode was retired because API-driven detail
routes cannot prerender):

```bash
npm run build:server         # NEXT_OUTPUT_MODE=standalone + static copy
npm run start                # node .next/standalone/server.js
```

**P16/FE-C1 — the production-CSP smoke (run after every production build).**
The production CSP is per-request nonce-based (`src/proxy.ts` +
`src/lib/csp.ts`); the dev-mode test suite cannot cover the production
branch (dev CSP allows `unsafe-inline`). The smoke builds nothing itself —
it boots the standalone output on a scratch port and asserts the served
nonce, hydration and zero CSP violations:

```bash
# from the repo root, after `npm run build:server` in apps/web:
node scripts/prod-csp-smoke.js   # 5/5 checks (nonce, no unsafe-inline,
                                 # hydration, zero violations, shell renders)
```

Frontend gates (run before every push):

```bash
npm run typecheck           # 0 errors
npm test                    # 795 vitest tests (97 files, on vitest 4.1.12;
                            #  post-2026-12-01 P73: +9 the two new web standing
                            #  gates — no-dead-public-assets 4 + the web
                            #  no-dead-dependencies 5)
npm run test:coverage       # green at the honest measured-floor ratchet
npm run build:server        # the only build mode
npm run test:e2e            # green without a backend (gated specs skip)
```

The full live gate (`npm run test:e2e:full`) additionally needs the dev DB
bootstrapped with a demo user, organisation, contact and posted accounting
activity (the banking + P11 specs' dependency). The e2e specs read
`E2E_DEMO_EMAIL` / `E2E_DEMO_PASSWORD` (defaults `demo@ledgersg.sg` /
`demo1234pass` — already at the 12-char register floor; the pre-P19
8-char fallback could never actually log in, X-P19-L2).
Bootstrap through the public API (idempotent — reuse what exists), then run
the suite serially:

```bash
export E2E_API_URL=http://127.0.0.1:8000 E2E_DEMO_EMAIL=demo@ledgersg.sg \
       E2E_DEMO_PASSWORD=demo1234pass

# P20/X-H1: the ONE command bootstrap — scripts/bootstrap_demo_substrate_
# session40.sh performs §9 steps 1-5 below idempotently against the live
# stack (register/login, org, contact + profile PATCH, the invoice +
# linked credit note + approvals, the pagination fodder top-up, the F5
# compute). Run it once on a fresh database:
bash scripts/bootstrap_demo_substrate_session40.sh http://127.0.0.1:8000

# P55/E2E-P55-M1 — THE SINGLE COMMAND: from the repo root, after any
# drift (the e2e fodder, the probes' mints) or before any capture run:
#   make substrate-reset        # the GC -> the compactor -> the
#                               # VERIFICATION (exit 1 on any mismatch)
#   make substrate-reset-full   # the same, with the idempotent §9
#                               # bootstrap prepended (the fresh-DB
#                               # recovery path; a no-op reuse on a
#                               # healthy book)
# The standing gate scripts/p55-probe-substrate-reset.js pins the
# cycle (the deterministic drift via the p47 probe -> one command ->
# the canonical + zero; the full-path idempotence; the p53 probe's
# compacted-substrate journeys; the final reset). The two sibling
# tools (below) remain individually invocable.
#
# P74/E2E-P74-M2 — the reset's canonical world now includes the CASH
# side: the compactor collects the demo org's imported bank
# transactions (the statement-import e2e spec mints a row per run;
# pre-P74 they survived every reset while the gate printed RESET OK),
# the verification asserts bank transactions = 0, and the RESET OK
# line names it.
#
# P75/TOOLING-P75-M1+M2 — the scratch-substrate COMPLETENESS pass:
# (1) the canonical world now carries exactly ONE bank account — the
#     bootstrap's step 3b mints (create-or-reuse) the canonical "Demo
#     Operating" on the 1100 GL, the p47/p48 probes' bank-account
#     dependency is documented canonical state (pre-P75 it was
#     satisfied only by un-reset e2e mints), and the compactor
#     collects every NON-canonical account in the demo org;
# (2) the rls_smoke (§12.3) now mints under the probe convention
#     domain @ledgersg.example.sg, so its whole scratch universe is
#     GC-collectable (the pre-P75 @example.com mints accumulated
#     forever — verified live: an "RLS Smoke Org" survived every
#     reset); the GC also collects the accumulated pre-P75 universes
#     (the rls_smoke_-prefix criterion) and its delete order is now
#     explicit: payments -> bank accounts -> org cascade (the
#     RESTRICT/PROTECT web, hit live);
# (3) the RESET OK line names the full canonical world:
#   RESET OK — canonical 12 documents · 0 payments · 0 bank
#   transactions · 1 bank account(s) · probe set 0 users / 0 orgs ·
#   aged 1417.00
#
# P80/TOOLING-P80-M1 — the canonical-marker BACKFILL (the RESET-OK
#   line made deterministic on every host state): pre-P80 the reset
#   gate asserted the canonical contact set ONE-SIDEDLY (strays
#   rejected, missing markers ignored) — and since the three e2e
#   marker contacts ("E2E Picked Customer" [p10], "E2E-P41-CONVERTED"
#   [quotes], "E2E-P45-ORIGINAL" [credit notes]) are minted by the
#   e2e specs' own beforeAll, a host that never ran e2e (the §4→§7
#   sequence + bootstrap, NO e2e — a legitimate state) printed
#   RESET OK with "3 contact(s)" against the documented contract line
#   (4) — executed RED on the P80 session's own rebuilt host. The fix
#   is the markers' own doctrine: the reset gate find-or-creates the
#   missing marker rows BEFORE counting (name + contact_type=CUSTOMER
#   + is_customer — the API layer's own shape; the DB's
#   contact_contact_type_check forbids blank even though the model's
#   CharField does not), so the RESET OK line is byte-identical on
#   every host state and the specs' beforeAll REUSES the rows
#   (e2e:full 53/53 re-proven post-fix). The stray-contact, profile
#   and every other assertion is unchanged; the compactor's canonical
#   set already tolerates both states.
#
# P79/SEC — the dead-test-runner deletion (no §9 behavior change; the
#   note lives here because the §7 "manage.py test is NOT this repo's
#   runner" line is its contract): common/test_runner.py's
#   SchemaTestRunner + the TEST_RUNNER key in config/settings/testing.py
#   are DELETED. The runner had zero live consumers (pytest never
#   instantiates it — conftest's django_db_setup is `pass`) and was
#   broken by construction: it loaded the schema, then super() tried
#   to re-create the same test DB (the DuplicateDatabase destroy
#   prompt — EOFError under CI; a "yes" DROPPED the pre-initialised
#   DB empty after the load). The standing gate
#   tests/security/test_no_dead_test_runner_p79.py pins the closure
#   (no runner subclass under the backend tree, no TEST_RUNNER
#   assignment in any settings module). The §7 path is unchanged:
#   pytest with the §7 export block is the single runner.
#
# P78/TOOLING-P78-M1 — the audit-orphan pass:
# (1) the AUDIT TRAIL is written by DB TRIGGERS (audit.log_change()
#     on 8 org-scoped tables), not the ORM — and the GC's Django
#     collector plans its audit-row cascade from the rows that exist
#     BEFORE the deletes run, while the triggers write NEW rows (the
#     DELETE-action records of the collected rows themselves) DURING
#     the delete transaction, after the plan is fixed. Those fresh
#     rows escaped EVERY collection (the table carries no FK to
#     organisation by design — the append-only trail's independence)
#     and accumulated forever: measured on a worked host, 4000 rows
#     (72% of the table) referenced dead orgs, and the pre-P78 GC
#     was a net PRODUCER of orphans on every run. The GC now sweeps
#     every dead-org event_log row AFTER its deletes (both its own
#     escapees and the accumulated pre-P78 pile) and prints the
#     swept count; the demo org's own rows never match (its org
#     lives) — the canonical history is untouched;
# (2) the reset gate ASSERTS zero audit orphans (a VERIFY FAIL names
#     the count) and the RESET OK line gained the segment:
#   RESET OK — canonical 12 documents · 0 payments · 0 bank
#   transactions · 1 bank account(s) · 4 contact(s) · probe set 0
#   users / 0 orgs · audit orphan(s) 0 · aged 1417.00
#   (the p55 probe's regex parses this AND every historical shape);
# (3) the new --gate-only flag runs ONLY the verification block
#     (skipping the GC/compactor subprocesses) — the FAIL-path proof
#     tool: plant a drift, run it, see the gate refuse (no state is
#     mutated). A gate that can never fail is no gate.
#
# P77/TOOLING-P77-M1 — the canonical-profile pass:
# (1) the CANONICAL CONTACT PROFILE is now part of the reset's
#     contract: the bootstrap's documented "truthful profile" mint
#     (uen 519234567K · gst_reg_number M9123456X · peppol_id
#     0195:519234567K · email billing@demotrading.example.sg · blank
#     phone/address/postal) is RESTORED by the compactor on every
#     reset and ASSERTED by the gate. The p11 e2e helper
#     unconditionally PATCHes its own round-trip vector over the same
#     row on every run (the edit-dialog prefill surface under test —
#     the spec's PATCH stays BY DESIGN); pre-P77 the reset left p11's
#     values standing while the gate asserted the contact NAME SET
#     only — RESET OK printed while the row carried uen T08LL1234A
#     (verified live — false in fact on the profile surface);
# (2) the reset heals what it can and the gate catches what it can't:
#     a drifted profile is restored BEFORE the assertion runs, so
#     RESET OK implies the canonical profile (psql-verified through
#     the p11-mutate → reset-restore round trip).
#
# P76/TOOLING-P76-M1+M2 — the e2e mint-convention pass:
# (1) the p10 e2e spec's self-serve register mint now carries the
#     PROBE CONVENTION DOMAIN (e2e-p10-<stamp>@ledgersg.example.sg),
#     so every e2e:full run's scratch universe (user + org + COA +
#     sequences, ~125 rows) is GC-collectable by construction (the
#     register endpoint has no domain restriction — the journey is
#     unchanged). Pre-P76 it minted @ledgersg.sg (the DEMO user's
#     domain, invisible to the GC) and FOUR accumulated orgs stood
#     through every RESET OK while the line printed "probe set 0/0"
#     (verified live); the GC also gained the e2e-p10--prefix +
#     @ledgersg.sg pair as its THIRD criterion for those accumulated
#     universes (never the bare domain — a real user may hold it);
# (2) the canonical CONTACT world: the demo org carries exactly the
#     bootstrap's "Demo Trading Pte Ltd" + the e2e journeys' three
#     marker contacts (find-or-create, idempotent); the compactor
#     collects every other "E2E"-prefixed contact no document or
#     payment references (RESTRICT-aware), and the gate asserts the
#     set (pre-P76 a stray "E2E-STRAY" contact survived every RESET OK
#     uncounted — verified live);
# (3) the RESET OK line names the contact world too:
#   RESET OK — canonical 12 documents · 0 payments · 0 bank
#   transactions · 1 bank account(s) · 4 contact(s) · probe set
#   0 users / 0 orgs · aged 1417.00
#
# P54/E2E-P54-M1 — the probe-org GC: the standing-gate probes (p50/p51/
# p52) mint per-run scratch users+orgs (self-signed
# @ledgersg.example.sg); they accumulate — collect them with
# `apps/backend/.venv/bin/python scripts/gc_probe_orgs.py [--dry-run|
# --report]` (the signature-based, transaction-wrapped, idempotent
# reset; the standing gate scripts/p54-probe-probe-org-gc.js pins the
# mint → prove → collect cycle). The two substrate tools are siblings:
# the compactor resets the demo org's canonical story, the GC collects
# the probes' scratch state.
#
# P53/E2E-P53-M1 — the substrate-compaction contract: this script's §9
# bootstrap mints the CANONICAL story (INV-00001 + CN-00001, the "Demo
# substrate" descriptions) and the e2e journeys mint their fodder per run
# (self-signed with e2e-prefixed line descriptions). When the demo book's
# story needs resetting — before a demo, after a CI cycle — run the
# compactor: `apps/backend/.venv/bin/python
# scripts/compact_demo_substrate.py [--dry-run]` (the signature-based,
# FK-safe, idempotent reset; the canonical contract it restores: 12
# documents, 1417.00 netted outstanding, 0 payments; the standing gate
# scripts/p53-probe-substrate-compaction.js pins it). The suite is the
# load, the compactor is the reset.
#
# P52/E2E-P52-M1 — the full-set contract: this script's own pick queries
# are UNBOUNDED (the additive full-set mode — no `limit` param returns the
# COMPLETE filtered set). The P50-era `limit=100` bounds made the credited
# map a guard over a SUBSET of the state: beyond the bound the map missed
# the oldest credit notes, the pick overrated the headroom, and the CN
# creation 400ed (executed at the exact border: a 101-CN org's invoice
# passed the map's predicate at 218.00 of fake headroom → the 400 → exit
# 1 — the recovery contract broken on that state; the drift direction is
# the same class — a QUALIFYING invoice beyond the bound is missed and the
# fresh-invoice fallback mints per run). The p11 e2e helper's CN query and
# the p47/p48 probes' reads went unbounded in the same sprint (pinned by
# scripts/p52-probe-full-set-contract.js).
#
# P51/E2E-P51-M1+M2+M3 — the e2e helper speaks the same contracts: the
# p11 ensureDemoActivity pick is cap-aware in BOTH dimensions (amount_paid
# AND the non-VOID credited total — DRAFT credit notes count against the
# P14/H-4 cap) and its F5 return-creation id reads the LIST envelope's
# results[0] (the pre-P51 data[0] read THREW TypeError on any
# fresh-database run, masked since P21 only because this bootstrap
# pre-creates the return). The banking settle test's row picker is pinned
# to its own invoice and the quotes journey self-stocks its marker
# substrate — the suite is run-stable: two consecutive test:e2e:full runs
# on the same substrate stay 48/48 (proven by the standing gate
# scripts/p51-probe-e2e-helper-contracts.js + the two-run GREEN gate).
#
# P50/TOOLING-P50-M1..M6 — the bootstrap is now RECOVERY-COMPLETE: its
# guards speak the substrate contract on every re-run state (the step-4b
# guard counts APPROVED credit notes; the step-4a pick is cap-aware; the
# CN's contact derives from the picked invoice), every contract-bearing
# call fails LOUD (the invoice approve, the contact-profile PATCH — whose
# Peppol ID payload was never valid pre-P50, so the step-3 truthful
# profile never landed on any fresh host — the fodder create/approve, and
# the F5 compute, whose id extraction read the wrong envelope pre-P50 so
# the compute never ran). The recovery paths are pinned by the standing
# gate: node scripts/p50-probe-substrate-contract.js (3 scratch-org
# scenarios against the real script — all green).
#
# P49/TOOLING-P49-M1 — ASSERT the substrate after the bootstrap (the
# one-liner this checklist gained the hard way: the pre-P49 script's
# documents queries spoke `?document_type=`, a param the API does not
# read — the CN-count guard counted ALL documents, the CN-creation
# block was skipped entirely, and a fresh host's substrate silently
# shipped WITHOUT its APPROVED credit note, breaking the p11 e2e trio
# 45/48 on every cold start while accumulated databases stayed green.
# The script now speaks `?type=` and FAILS LOUD on a rejected CN
# creation — assert the state anyway; a success echo is not a success
# proof):
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/invoicing/documents/?type=SALES_CREDIT_NOTE&status=APPROVED" \
  | python3 -c "import sys,json; r=json.load(sys.stdin)['results']; print('substrate CN:', r[0]['document_number'], r[0]['status']) if r else (_ for _ in ()).throw(SystemExit('FAIL: no APPROVED credit note — the substrate contract broke'))"

# The equivalent manual steps (what the script does):
# 1) register/login the demo user:  POST /api/v1/auth/register/
#    {"full_name":"Demo User","email":"demo@ledgersg.sg","password":"demo1234pass"}
#    (201 with tokens; 200 login if the user already exists)
# 2) create the demo org with the token:  POST /api/v1/organisations/
#    {"name":"Ledger Demo Pte Ltd","uen":"202612345D","entity_type":"PRIVATE_LIMITED",
#     "gst_registered":true,"gst_reg_number":"M9034567K","gst_reg_date":"2026-01-01",
#     "fy_start_month":1,"base_currency":"SGD"}   (seeds CoA + fiscal year + tax codes)
# 3) create a contact (the P11 contacts specs' prefill substrate):
#    POST /api/v1/{org}/invoicing/contacts/  {"name":"Demo Trading Pte Ltd", ...}
#    then PATCH the detail with a truthful profile
#    (uen, gst_reg_number, peppol_id — the edit dialog prefills from DETAIL)
# 4) post one invoice and one credit note (the C-1/F5 truth substrate):
#    POST /api/v1/{org}/invoicing/documents/  with  document_type SALES_INVOICE
#    and SALES_CREDIT_NOTE (a credit note additionally carries
#    "related_document_id": <the invoice's id> — the P11 linkage contract;
#    issue_date inside an open fiscal period; lines reference a REVENUE
#    account id AND the SR tax code id — P25/E2E-M1: the line serializer
#    has REQUIRED tax_code_id since P14/M-4; the pre-P25 script omitted
#    it, the POSTs failed silently and the substrate's own invoice never
#    landed on a fresh host), then
#    POST …/documents/{id}/approve/  for each (posts the journal entries —
#    the credit note's are direction-reversed, P11/C-1)
# 4c) the pagination fodder top-up (P25/E2E-M1): the script counts the
#    org's ledger lines (journal-entries/ledger/?limit=1 → count) and its
#    APPROVED invoices, and while lines < 36 or approved < 4 (max 12
#    iterations) creates + approves a small 50.00 SR fodder invoice —
#    guaranteeing the P24 pagination spec's documented "36+ lines" claim
#    and a durable voidable-document stock for the P7 void spec. The
#    loop re-queries the count each iteration and is idempotent (a
#    re-run at target creates nothing).
# 5) compute an F5 return:  POST /api/v1/{org}/gst/returns/
#    {"filing_frequency":"MONTHLY","start_date":"<month>-01","periods":1}
#    then POST /api/v1/{org}/gst/returns/{id}/?force=true
npm run test:e2e:full       # 48 specs: 11 always + 37 backend-gated
                           # (48/48 live-green on the FIRST run of a
                           # fresh DB — re-proven P26: the new invoices
                           # pagination spec stocks its own fodder
                           # through the public API; re-proven P49: the
                           # fixed bootstrap actually lands the APPROVED
                           # credit note on a cold start — the wiped →
                           # schema → bootstrap → 48/48 first-run walk)
```

(P20/X-H1, the truth correction: the old parenthetical claimed "the p11
spec's `ensureDemoActivity` performs steps 3–5 idempotently itself — a
fresh DB self-bootstraps on the first run". That was FALSE —
`ensureDemoActivity` REQUIRES a contact (it PATCHes one, never creates
it), and the banking spec (alphabetically second) consumes
`contacts.results[0]` before any contact-creating spec runs — a fresh DB
was deterministically red on run 1, green on run 2. The P20 fix makes the
banking helper self-sufficient AND ships this script; the suite is now
green on the FIRST run of a fresh database.)

## 10. (Optional) Celery worker — async tasks

PDF generation, invoice email delivery and InvoiceNow transmission run as
Celery tasks. Development can run them inline (`CELERY_ALWAYS_EAGER=true`
is the dev default); otherwise start a worker:

```bash
cd apps/backend && source .venv/bin/activate
celery -A config worker -l info
```

(P38 note: `config/__init__.py` imports the Celery app — the canonical
Celery+Django wiring — so EVERY Django process (runserver, gunicorn, wsgi)
loads the configured app and `@shared_task` binds to it: the broker from
`REDIS_URL` and the eager flag from the settings. Pre-P38 the web process
silently used Celery's default app (amqp broker, eager off) and the first
real task dispatch from a request 500'd — if you ever remove that import,
the wiring spec `tests/peppol/test_celery_app_wiring_p38.py` fails first.)

## 11. End-to-end verification checklist

> **P83 note — the same checklist now runs in CI on every push:** the
> new `e2e-live` lane in `.github/workflows/ci.yml` reproduces this
> section's stack shape (services, schema, migrate, health wait,
> substrate) and runs the full 53-spec live e2e suite
> (`E2E_API_URL=http://127.0.0.1:8000 npx playwright test
> --workers=1`, from `apps/web`). The local walk below remains the
> operator's own verification of a fresh-host deployment.

```bash
# 1. Backend health
curl http://127.0.0.1:8000/api/v1/health/
# {"status": "healthy", "database": "connected", ...}

# 2. Frontend up
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:3000/login/  # 200 (the canonical URL —
# next.config.ts sets trailingSlash: true, so /login 308-redirects to /login/;
# curl without -L would print 308)

# 3. Login sets BOTH cookies (P4 flow) — refresh works via the cookie alone
curl -s -c /tmp/cj.txt -X POST http://127.0.0.1:8000/api/v1/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"demo@ledgersg.sg","password":"demo1234pass"}' -o /dev/null -w '%{http_code}\n'
# 200 — /tmp/cj.txt contains refresh_token (HttpOnly) + session_hint
curl -s -b /tmp/cj.txt -X POST http://127.0.0.1:8000/api/v1/auth/refresh/ \
  -H 'Content-Type: application/json' -d '{}' -o /dev/null -w '%{http_code}\n'
# 200 — the cookie alone refreshes (rotation re-sets it)

# 3b. Bearer token + the default org id for the API spot checks below
#     (JWT-only endpoints — the cookie jar is for the refresh flow only):
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"demo@ledgersg.sg","password":"demo1234pass"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['tokens']['access'])")
export ORG_ID=$(curl -s -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:8000/api/v1/auth/organisations/ \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['results'][0]['org']['id'])")
echo "org: $ORG_ID"

# 4. Browser: log in at http://localhost:3000, press F5 — you must stay on
#    /dashboard (the reload-persistence acceptance test, e2e/session.spec.ts)

# 5. P7 API-truth spot checks
#    - fiscal periods route (was 404 pre-P7):
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/fiscal-periods/"   # 200 (with auth)
#    - malformed query params are 400s, not 500s:
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/journal-entries/entries/?date_from=garbage"  # 400

# 6. P8 reporting-truth spot checks
#    - financial reports (the route is single-prefixed /reports/financial/):
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/reports/financial/?report_type=trial_balance&as_at_date=2026-12-31"  # 200
#    - aged receivables buckets:
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/reports/aged/?type=receivables"   # 200
#    - quotes list via the type filter key the backend reads:
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/invoicing/documents/?type=SALES_QUOTE"  # 200

# 7. Browser (P8): open /reports — the tabs (Trial Balance / P&L / Balance
#    Sheet / GST F5 / Aged AR-AP) render real statements (rows or an
#    explicit empty state); open /quotes — the list, New Quote form and
#    the quote detail (QUOTATION framing + Convert) are live.

# 8. P9 onboarding + banking spot checks
#    - the seeded bank accounts are filterable (children of the 1000 header):
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8000/api/v1/$ORG_ID/accounts/?is_bank=true"        # 200 (results non-empty)
#    - the aged report honours its as-at date (docs issued after it are excluded)
#    - InvoiceNow refuses non-invoice types (a converted quote is APPROVED
#      but must not transmit as a UBL Invoice):
#      POST /invoicing/documents/{quote_id}/send-invoicenow/ -> 400 naming the type
#    - the bank-account create accepts null PayNow (the no-PayNow wire value):
#      POST /banking/bank-accounts/ with "paynow_type": null -> 201
#    - Browser (P9): /settings/organisations/new renders the create form
#      (the onboarding dead-end closer); /banking — the Add Account dialog
#      opens with bank-type GL options; Receive Payment picks contacts
#      through the searchable picker and lists the contact's open invoices
#      for allocation; the dashboard shows only real figures.

# 9. P10 self-serve + compliance spot checks
#    - duplicate organisation UEN is a clean 400 (was an IntegrityError 500):
#      POST /api/v1/organisations/ with an existing UEN -> 400 {"uen": [...]}
#    - a rate-limited request returns the 429 contract (not a raw 403):
#      burst past a limit -> 429 {"error":{"code":"rate_limit_exceeded",
#      "details":{"retry_after":60}}} with a Retry-After header
#      (P66: these live checks are now also pinned by EXECUTING tests —
#      tests/security/test_rate_limiting.py::TestAuthRateLimiting proves
#      the register 5/hour and login 10/min 429s against the cache
#      backend, running wherever Redis is live, CI's redis:7 included)
#    - the fiscal-period open endpoint (P10/M-8):
#      POST /api/v1/$ORG_ID/fiscal-periods/{period_id}/open/ -> 200 (manager)
#    - the GST F5 review route (P10/H-3):
#      POST /api/v1/$ORG_ID/gst/returns/{return_id}/review/ -> 200 (manager)
#    - Browser (P10): /register — a fresh visitor can self-serve (register →
#      org creation → dashboard; the anonymous 401 never bounces them);
#      /contacts — search, edit, deactivate; /invoices/new — the Customer
#      picker defaults to existing contacts (no contact row created);
#      /reports GST F5 tab — create periods, compute, review, file, amend +
#      the next-filing deadline banner; /settings — change password + the
#      InvoiceNow card + fiscal open/close; /banking Accounts — per-row Edit
#      + deactivate; Payments — per-payment allocation rows with a toggle.

# 10. P11 accounting-truth spot checks
#    - a credit note posts REVERSED journal lines (P11/C-1): after approving
#      one SALES_INVOICE and one SALES_CREDIT_NOTE, the ledger shows the
#      invoice's AR-debit/revenue-credit/gst-credit and the credit note's
#      AR-CREDIT/revenue-debit/gst-debit — mirror images:
#      GET /api/v1/$ORG_ID/journal-entries/entries/  (or /ledger in the UI)
#    - the F5 boxes net credit notes (P11/H-3): with a 2500.00 SR-9% invoice
#      and a 750.00 SR-9% credit note in the period, Box 1 = 1750.00 and
#      Box 6 output tax = 157.50 — the credit note NETS, never adds.
#    - the F5 boxes panel renders REAL values (P11/H-2): /reports → GST F5
#      tab → View boxes — monetary values, never the pre-P11 "—" row
#    - the dashboard GST payable is REAL (P11/H-4): equals the F5 net GST
#      (e.g. "SGD 315.00"), never the pre-P11 hardcoded 0.00; single
#      currency prefixes (no "S$ SGD …" doubling)
#    - the contacts edit round-trip tells the truth (P11/H-1 + M-4):
#      /contacts → Edit — the dialog PREFILLS uen / GST Registration No /
#      Peppol ID from the detail endpoint, and a save PERSISTS them (a
#      saved dialog never silently wipes those fields)
#    - garbage path UUIDs 404 at the routing layer (P11/M-6):
#      GET /api/v1/$ORG_ID/invoicing/documents/not-a-uuid/ -> 404 (not 500)
#    - the org settings PATCH accepts choice fields and 400s garbage
#      (P11/M-5): PATCH base_currency="garbage" -> 400; timezone="Asia/Singapore" -> 200
#    - garbage env combinations boot cleanly (P11/H-5):
#      DEBUG=true + DEBUG_TOOLBAR=false starts and serves (no ImportError)

# 11. P44 URL-surface guard spot check
#    - the banking receive-payment deep link only prefills allocations the
#      visible open-documents list carries: an invoice detail's Record
#      Payment CTA deep link opens /banking prefilled with the invoice's
#      row visibly carrying the amount; a CRAFTED deep link (or a stale
#      bookmark) carrying any other document id — a quote, a credit note,
#      a settled invoice, another contact's invoice — opens the form with
#      the contact picked but NO invisible allocation riding the submit
#      (the pre-P44 chain flipped an APPROVED quote PAID through an
#      allocation the user never saw; the AllocationSection guard prunes
#      what the visible list does not carry when the list's data arrives).
```

The full e2e run performs ~30 logins/refreshes. The dev settings budgets
(`LOGIN_RATELIMIT_IP` 60/min, `LOGIN_RATELIMIT_USER` 120/min,
`REFRESH_RATELIMIT_IP` 240/min — the P10 pass raised the per-user login
budget after the suite's tail tripped the base 30/min; P11 added
`REGISTER_RATELIMIT_IP` 120/hour after re-runs of the suite exhausted the
hardcoded 5/hour register literal) cover it; production keeps 10/min IP +
30/min user + 20/min refresh + 5/hour register. A rate-limited request now
returns the documented 429 `rate_limit_exceeded` contract (P10 — previously
a raw 403 "You do not have permission…", indistinguishable from an authz
failure). If a dev run fails only on login/refresh 429s, flush the dev cache
(`redis-cli -n 0 FLUSHDB`) or wait out the window.

## 12. Production notes

- **SECRET_KEY**: `config.settings.production` refuses the placeholder
  (H-06). Generate one:
  `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`.
- **LOG_DIR (P11/C-2)**: the production settings build the file-handler log
  path from `LOG_DIR` (default `/var/log/ledgersg`) with copy-on-write
  LOGGING — create the directory before boot (§8). A missing directory is
  the one documented production-boot crash of the P11 audit.
- **Cache backend**: production uses the **builtin
  `django.core.cache.backends.redis.RedisCache`** (P11/C-2 — production
  previously declared `django_redis`, a dependency production never
  installs, so every cache touch crashed the boot). The builtin backend is
  served by the same `REDIS_URL`.
- **CORS**: `CORS_ALLOWED_ORIGINS` must list the exact web origin(s)
  (scheme + host + port). The preflight path skips JWT (OPTIONS) via
  `CORSJWTAuthentication`.
- **RLS**: the runtime DB role is `ledgersg_app` (schema §15 grants; every
  table has `FORCE ROW LEVEL SECURITY` keyed on `app.current_org_id`).
  The dev role `ledgersg` is SUPERUSER only because the schema loader
  needs it — do not use it as the runtime role in production.
- **Rate limiting** is ON by default (`RATELIMIT_ENABLE=true`); login and
  refresh rates are settings knobs — production defaults 10/min per IP
  (login), 30/min per user, 20/min (refresh). Blocked requests return the
  429 `rate_limit_exceeded` contract with a `Retry-After` header (P10).
- **Session cookies (P4)**: the refresh cookie is `SameSite=Lax`, correct
  when web + API share a site. For a **cross-site production topology**
  (web on `app.example.com`, API on `api.example.com`), cookies must be
  `SameSite=None; Secure` — a one-line change in
  `apps/backend/apps/core/views/_refresh_cookie.py` plus HTTPS on both
  origins. The body-based refresh flow keeps working for API clients.
- **API error contract (P7)**: business errors return
  `{"error": {"code", "message", "details"}}` with the mapped status code
  (the custom exception handler is active and posture-gated); the web
  client surfaces `error.message` directly in toasts.
- **Money precision** is `NUMERIC(19,4)` — all Python money math goes
  through `common.decimal_utils.money()` (rejects floats).
- **Audit trail** (`audit.event_log`) is append-only with no UPDATE/DELETE
  grants to the application role (IRAS 5-year retention).
- **Backups**: standard `pg_dump` of the database is sufficient (schema +
  data + RLS policies all live in SQL). The P58/DOC-P58-L2 procedure:

  ```bash
  # 1. BACKUP (all schemas, roles NOT included — keep the role grants in
  #    your host provisioning; the app role's password is env state):
  PGPASSWORD='<superuser-or-ledgersg-password>' \
    pg_dump -h 127.0.0.1 -U ledgersg -Fc -f ledgersg_$(date +%F).dump ledgersg_dev

  # 2. VERIFY the backup is restorable (a backup untested is a hope):
  PGPASSWORD=postgres pg_restore -h 127.0.0.1 -U postgres -c -d ledgersg_restore_test \
    --no-owner --role=ledgersg ledgersg_$(date +%F).dump   # into a scratch db

  # 3. RESTORE on the new host (fresh db, schema NOT pre-loaded — the
  #    dump carries it):
  PGPASSWORD=postgres pg_restore -h 127.0.0.1 -U postgres -d ledgersg_dev \
    --no-owner --role=ledgersg ledgersg_$(date +%F).dump

  # 4. VERIFY the restored world (the §4 queries + the RLS check):
  psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -tAc \
    "SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('core','coa','gst','journal','invoicing','banking','audit');"
  # 30 — and the §17 RLS 0-rows check
  ```

  Automate step 1 with a cron/systemd-timer (e.g. daily 02:00, keep 30
  days); the audit schema's 5-year retention requirement means the
  backup window must cover it.

### 12.1 Process management (systemd)

Nothing in this repo ships process units; a bare `runserver`/`npm start`
dies with its terminal. On a fresh host use systemd units (templates —
adjust users/paths):

```ini
# /etc/systemd/system/ledgersg-backend.service
[Unit]
Description=LedgerSG API (gunicorn)
After=network.target postgresql.service redis.service

[Service]
User=ledgersg
WorkingDirectory=/opt/ledgersg/apps/backend
EnvironmentFile=/opt/ledgersg/apps/backend/.env
# The manifest storage needs staticfiles/ present before every boot
# (idempotent; P18/DOC-M1 — mirrors the §8 manual step):
ExecStartPre=/opt/ledgersg/apps/backend/.venv/bin/python manage.py collectstatic --noinput
ExecStart=/opt/ledgersg/apps/backend/.venv/bin/gunicorn config.wsgi:application \
    --bind 127.0.0.1:8000 --workers 3 --timeout 60
Restart=always

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/ledgersg-web.service
[Unit]
Description=LedgerSG web (Next.js standalone)
After=network.target ledgersg-backend.service

[Service]
User=ledgersg
WorkingDirectory=/opt/ledgersg/apps/web
Environment=NODE_ENV=production PORT=3000
EnvironmentFile=/opt/ledgersg/apps/web/.env.local
ExecStart=/usr/bin/node .next/standalone/server.js
Restart=always

[Install]
WantedBy=multi-user.target
```

Plus a Celery unit (`celery -A config worker`) if asynchronous InvoiceNow
transmission is used. Enable with `systemctl enable --now <unit>`.

### 12.2 Reverse proxy and TLS (nginx)

`config.settings.production` forces `SECURE_SSL_REDIRECT=True`, HSTS and
`SECURE_PROXY_SSL_HEADER` — the API MUST sit behind a TLS-terminating
proxy or it redirect-loops. Minimal nginx shape:

```nginx
server {
    listen 443 ssl http2;
    server_name api.ledgersg.sg;           # your API host
    ssl_certificate     /etc/letsencrypt/live/api.ledgersg.sg/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/api.ledgersg.sg/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;   # SECURE_PROXY_SSL_HEADER
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
# a twin server block proxies 127.0.0.1:3000 for the web host
```

Issue certificates with certbot (`certbot --nginx -d api.ledgersg.sg`).
Port 80 should redirect to 443 (Django also redirects at the app layer).

### 12.3 The runtime DB role's password

`database_schema.sql` creates `ledgersg_app` with the placeholder password
`CHANGE_ME_IN_PRODUCTION`. Before production traffic:

```bash
"$PGBIN/psql" -h 127.0.0.1 -U postgres -d <your-production-db> \
    -c "ALTER ROLE ledgersg_app PASSWORD '<a-real-secret>';"
```

then set `DB_USER=ledgersg_app` + that password in the backend `.env`
(the dev role `ledgersg` keeps its SUPERUSER for schema loads only).

**Verify the runtime role before traffic** (P14/C-1 + H-7 — the whole gate
previously ran as SUPERUSER, which bypasses RLS). Start a second backend
as the app role and walk the full onboarding path:

```bash
cd apps/backend && source .venv/bin/activate
DB_NAME=ledgersg_dev DB_USER=ledgersg_app DB_PASSWORD=<a-real-secret> \
DB_HOST=127.0.0.1 DB_PORT=5432 DJANGO_SETTINGS_MODULE=config.settings.development \
python manage.py runserver 127.0.0.1:8001 --noreload &
python ../../scripts/rls_smoke.py --base http://127.0.0.1:8001
# expected: "13/13 steps green as ledgersg_app" — register → create org
# (201 — the C-1 regression) → contact → invoice → approve (journal posts
# under RLS) → bank account → payment+allocation → F5 compute
#
# P75/TOOLING-P75-M1 — the smoke mints its scratch user under the probe
# convention domain (@ledgersg.example.sg), so the whole run universe
# (user, org, contact, bank account) is collected by
# `make substrate-reset`'s GC step (pre-P75 it minted @example.com —
# invisible to the GC and accumulating forever on a dev host).
#
# P64/BE-M1 — while you are on the app role, close the loop on the audit
# policy too: the smoke's own login audit rows + the §18 scoped policies.
# A live login through the :8001 instance must land its LOGIN audit row
# (the emission sets the tenant context — pre-P64 the row silently never
# landed under the app role):
#   curl -s -X POST http://127.0.0.1:8001/api/v1/auth/login/ \
#     -H 'Content-Type: application/json' \
#     -d '{"email":"demo@ledgersg.sg","password":"demo1234pass"}'
#   psql -h 127.0.0.1 -U ledgersg -d ledgersg_dev -tAc \
#     "SELECT org_id IS NOT NULL FROM audit.event_log WHERE action='LOGIN'
#      ORDER BY id DESC LIMIT 1;"   # t (a row, carrying its org)
#
# P65/BE-M1 — the closure went further: direct INSERT into audit.event_log
# is policy-denied for the runtime role entirely (NO INSERT policy, v1.2.4
# §19) and the emission lands through the SECURITY DEFINER writer
# audit.append_event (the org derived from the audited subject). The same
# live-login check above still proves the production-shaped path; while
# you are there, prove the closed surfaces (both REJECTED with
# "row-level security"):
#   PGPASSWORD=CHANGE_ME_IN_PRODUCTION psql -h 127.0.0.1 -U ledgersg_app \
#     -d ledgersg_dev -c "INSERT INTO audit.event_log (org_id, action,
#     entity_schema, entity_table, entity_id) VALUES (NULL, 'CREATE',
#     'core', 'app_user', gen_random_uuid());"
#   PGPASSWORD=CHANGE_ME_IN_PRODUCTION psql -h 127.0.0.1 -U ledgersg_app \
#     -d ledgersg_dev -c "BEGIN; SELECT set_config('app.current_org_id',
#     '<any-org-uuid>', true); INSERT INTO audit.event_log (org_id, action,
#     entity_schema, entity_table, entity_id) VALUES ('<any-org-uuid>',
#     'CREATE', 'core', 'app_user', gen_random_uuid()); ROLLBACK;"
```

### 12.4 Email (SMTP)

Invoice email delivery is a Celery task; production otherwise inherits
Django's default SMTP backend with no host. Configure an SMTP relay via
`EMAIL_HOST`/`EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD` environment additions
(extend `config/settings/production.py` when you wire them) — or leave
email tasks unwired and rely on the UI/Peppol channels.

### Optional: the Docker route

`apps/backend/Dockerfile` (backend) and `apps/backend/docker-compose.yml`
(backend + PostgreSQL + Redis) ship a container path fixed in P11 (H-6/H-7:
pinned installs, the gunicorn CMD so the container serves instead of
sleeping, compose credentials wired, and the removed-at-boot migrate step —
migrations are permanently disabled in this codebase, the schema loads via
`database_schema.sql`).

```bash
cd apps/backend              # the compose file lives here, not at the repo root
docker compose up -d          # backend on :8000 + postgres + redis
```

**Validated statically, not built in this environment** — the Dockerfile
and compose YAML were linted against the repo's own contracts (entrypoint,
env wiring, service dependencies) but no image was built or booted here.
The §1–§9 native path above is the fully verified one.

## 13. Updating an existing deployment

```bash
git pull
cd apps/backend && source .venv/bin/activate && pip install -e ".[dev]"
# schema changed? apply the versioned section from database_schema.sql (§4)
# to BOTH ledgersg_dev and test_ledgersg_dev — never re-load over live data
#   ≤ v1.0.2 → apply §16 (the NUMERIC(19,4) widening)
#   v1.1.0   → apply §17 (the RLS completion, v1.2.0)
#   v1.2.0   → apply §15c (the Django framework tables, v1.2.1)
#   v1.2.1   → apply the §15c v1.2.2 completion (django_session +
#              django_admin_log — only needed if you plan to enable
#              /admin/ via ENABLE_ADMIN; the API never touches them)
#   v1.2.2   → apply §18 (the scoped audit INSERT + SELECT policies,
#              v1.2.3 — the WITH CHECK (TRUE) forgery surface closed;
#              idempotent DROP+CREATE, see §4's verification query), then §19
#   v1.2.3   → apply §19 (the SECURITY DEFINER writer + the INSERT policy
#              drop, v1.2.4 — the full write-surface closure; the emission
#              layer calls audit.append_event through AuditEventLog.emit)
cd ../web && npm install
npm run build:server       # cold build for production
node ../../scripts/prod-csp-smoke.js   # P16: the CSP/hydration smoke gate
# restart gunicorn / node / celery
```

Then re-run the §7/§11 checklists; the invariant gates
(`pytest tests/invariants -q`) are the fastest signal that schema, models
and code still agree.

## 14. Common issues

| Symptom | Cause | Fix |
|---|---|---|
| `relation "core.app_user" does not exist` | Schema not loaded into the DB the app points at | §4 `psql -f database_schema.sql` into BOTH databases |
| 500 `tenant_context_error` on every org URL | Redis down (membership cache) | Start Redis on :6379 (§5); read the middleware log line |
| `numeric field overflow` on a ≥ S$1M amount | Database still on schema ≤ v1.0.2 (10,4 columns) | Apply the §16 widening block (§4) |
| `ModuleNotFoundError: django_celery_beat` in a fresh venv | Installing from the root `requirements.txt` | Install from `pyproject.toml`: `pip install -e ".[dev]"` |
| 403 on EVERY org-scoped URL | `UserOrganisation.accepted_at` is NULL (pending invitation) | Accept the membership (or set `accepted_at`) |
| Endpoint 404 that "exists" in a urls.py | Route defined in the shadowed `apps/core/urls.py` module | Register in the `apps/core/urls/` PACKAGE (P7/F-4) |
| In-view permission errors surface as 500 | Custom exception handler not active | Check `EXCEPTION_HANDLER` (not `DEFAULT_EXCEPTION_HANDLER`) in REST_FRAMEWORK (P7/F-19) |
| Dashboard "Loading..." stuck in production build | Missing static files in standalone output | `npm run build:server` (auto-copies `.next/static`) |
| Login silently does nothing | Password shorter than 12 chars — the native `minLength` on the register/change-password forms blocks the submit (the backend floor since the P10 audit: `AUTH_PASSWORD_VALIDATORS` `min_length: 12`) | Use a 12+ character password |
| e2e `Executable doesn't exist` | Declared browsers not installed | `npx playwright install chromium` |
| e2e full-run login/refresh 429s | Dev rate window spent | Dev budgets 60/120/240 per min (login IP / login user / refresh); flush the dev Redis cache or wait |
| e2e full-run register 429 (spec stuck on /register) | Repeated full-suite runs exhausted the 5/hour register budget (P11 turned it into the `REGISTER_RATELIMIT_IP` knob) | Development raises it to 120/hour — restart the backend after a settings change; or flush the dev cache |
| Second organisation without a UEN → 500 | `core.organisation.uen` is VARCHAR UNIQUE — two blank (`''`) UENs collide at the DB (multiple NULLs would not); the P10 serializer guard skips blanks, so the DB constraint itself fires | Known deferred debt (needs the null-vs-blank schema decision); give the org a UEN for now |
| GST computed at the wrong rate | Document date outside the code's effective window | Pass `document_date` inside the row's window (P2 contract) |
| `psql ... liblzf.so.1: cannot open shared object file` | Redis extraction missing liblzf | `apt-get download liblzf1` + extract (§5) |

## 15. Pushing changes to this repository

GitHub Actions CI (`.github/workflows/ci.yml`) runs the backend suite
against a schema-initialized PostgreSQL 16 service container and the
frontend typecheck/test/build — the DB password is generated per run
(no credential is committed; `config/settings/testing.py` reads `DB_*`
from the environment) plus the always-green no-backend e2e subset
(P18/CFG-L1 — the webServer self-boots the frontend; chromium only).
Still run the local §7/§11 gates and the LIVE e2e suite (`npm run
test:e2e:full`) before pushing: CI cannot run the backend-gated 29
specs (they mutate shared backend state). Commit to `main` (no feature branches), then
push with the SSH wrapper so the deploy key never touches the tree:

```bash
# key -> a 0600 file OUTSIDE the repo (e.g. /tmp/deploy.key)
python3 docs/ssh_git_wrapper_v3.py --key-file /tmp/deploy.key \
  --remote git@github.com:nordeim/ledgersg.git
```

**The `--remote` override is mandatory** (the wrapper's default remote
points at a different repo). The wrapper verifies the remote ref equals
local HEAD after the push and shreds its temp key copy; shred your key file
afterwards. Full instructions:
`docs/how-to-git-push-using-ssh-wrapper_SKILL.md` (for sandboxes without
an OpenSSH binary it also documents the paramiko `ssh` shim to put on
PATH). `.gitignore` rejects `.env`, `.env.local`, `*.key`.



## 16. Revision history (appendix — moved to the end by P64/DOC-M1)

<!-- The revision preambles accumulated at the top of the document from
     P46 to P63 — 437 lines of history a reader had to wade through
     before "Step-by-step overview". P64 moved them here VERBATIM;
     nothing was deleted. New revision notes prepend to this appendix
     (newest first, the same order they accumulated in). -->


This revision
(2026-12-04, session 193/194 / P87) was verified on a FULLY-REBUILT
host — the environment this guide's own §2–§9 walk describes, executed
verbatim (git clone → rootless PG 17 via docs/setup_pg_z.sh → the role +
BOTH databases → the SQL-First schema [30 tables · 99 policies, zero
errors] → Redis built from source [PONG] → the backend venv → the web
node_modules + the matching chromium-1208 → both dev servers → the
canonical substrate), so the guide itself is re-validated end-to-end on
a fresh host every rebuild. The P87 sprint (the P86 deferred register's
first item): the membership-management endpoints — the org-scoped
members surface (GET roster / POST invite / PATCH role / DELETE revoke,
`can_manage_users`-gated) + the member's own non-org-scoped
auth-surface invitations pair (GET my pending / POST accept — the
verified constraint: a PENDING member cannot reach org-scoped routes),
every mutation carrying the P85 invalidation seam — the B-9 window (a
revoked member keeping access up to the 300s cache TTL) now closes AT
the revoke site. Plus the two audit finds that rode along: the
`UserOrganisation.is_active` double-`@property` fix (any read was a
TypeError; zero consumers pre-P87 — the new MembershipSerializer
consumes it) and the P86 BCRS toggle's `aria-describedby` hint wiring.
This document's own §7 expected-output comment is one of the
corpus-truth gate's six pinned surfaces (moved with the manifest this
sprint, per the P84 doctrine: 1367 · 800 · 56 · badge 2223). The gate
after the change: backend **1367P/0F/0S ×2** (1333 + the 34-test P87
batch) · vitest **800/800** (799 + the hint-association spec) ·
tsc 0 · eslint 0 · mypy 630/823 (the ratchet held — the new files typed
clean) · **e2e:full 56/56** · mobile-nav 17/17 + translate (re-proven
POST-change — the twenty-fourth consecutive sprint, NO TailwindCSS v4
bug) · the probes PASS · 8 screenshots (656-663) pixel-verified via the
canonical script.


This revision
(2026-12-03, session 191/192 / P86) was verified on a SURVIVED host
again (the repo, PG 17 with its data, Redis, the venv, node_modules +
chromium-1208 all intact; the stack up: backend :8000 health 200, web
:3000). The P86 sprint (audit report 2's F-12 — the BCRS UI affordance —
plus the F-13 hygiene register's safe subset): the per-line BCRS deposit
toggle in the invoice form (an accessible checkbox driving the GST
engine's existing statutory exemption, live-previewed and reversible; the
form now sends is_bcrs_deposit the way API clients always could), the
docker/ prune (13 zero-referenced HuggingFace dockerfile variants deleted;
the real 5 kept), and the capture-script consolidation (112 per-session
scripts pruned; the canonical arg-driven
scripts/capture-screenshots-session.js pair is the new convention — the
screenshots in this repo's docs/screenshots/ from 640 on are its output).
This document's own §7 expected-output comment is one of the
corpus-truth gate's six pinned surfaces (moved with the manifest this
sprint, per the P84 doctrine). The gate after the change: backend
**1333P/0F/0S** (unchanged — no backend byte) · vitest **799/799** ·
tsc 0 · eslint 0 · mypy 630/823 · **e2e:full 56/56** · mobile-nav 17/17
+ translate · the probes PASS · 8 screenshots (640-647) pixel-verified
via the canonical script.


This revision
(2026-12-03, session 189/190 / P85) was verified on a SURVIVED host
again (the repo, PG 17 with its data, Redis, the venv, node_modules +
chromium-1208 all intact; the stack up: backend :8000 health 200, web
:3000). The P85 sprint (audit report 2's F-07 cache seam + the
F-08/09 claim-precision remainder): the membership-cache library seam
`common/membership_cache.py` (verify_membership — the middleware's own
dance lifted out, positive-only caching preserved) + the invalidation
trio (invalidate / invalidate_user / invalidate_org — the registered
B-9 revocation window closed by construction; the Redis SCAN walk
prefix-normalized against Django's `:1:` version+db key prefix), the
middleware delegating, the org-creation site carrying the seam, the
README/PAD claims scoped to their real semantics (the multi-tenancy row:
RLS defends against app query bugs; the §5 JWT invariant stated
precisely — no persistent token storage, refresh never handled by JS).
This document's own §7 expected-output comment is one of the
corpus-truth gate's six pinned surfaces (moved with the manifest this
sprint, per the P84 doctrine). The gate after the change: backend
**1333P/0F/0S** · vitest 795/795 (inertness) · tsc 0 · eslint 0 ·
mypy 631/823 · e2e:full 53/53 · mobile-nav 17/17 + translate · the
probes PASS · 8 screenshots (632-639) pixel-verified.


This revision
(2026-12-03, session 187/188 / P84) was verified on a SURVIVED host
(the repo, PG 17 with its data, Redis, the venv, node_modules +
chromium-1208 all intact; the stack up: backend :8000 health 200, web
:3000 — the §1–§11 path stood already-verified from the P83 rebuild,
and the §7 suite run this session re-proved it: pytest
**1328P/0F/0S** [the fresh-session baseline first caught the P83
overdue-sweep test's date-line window defect — date.today() is
server-local UTC+8, the sweep filters timezone.now().date() UTC, and
between 16:00 UTC and midnight UTC they disagree; fixed by deriving
every fixture date from the task's own clock; the full-suite re-run is
the exact context where the defect first surfaced] · vitest 795/795 ·
tsc 0 · eslint 0 · mypy 631/823 · e2e:full 53/53 · mobile-nav 17/17 +
the translate probe PASS — the TWENTY-FIRST consecutive sprint, NO
TailwindCSS v4 bug · the .env.example sweep holds). The P84 sprint
itself (audit report 2's F-06, closed): the standing corpus-truth gate
`tests/security/test_no_status_corpus_drift_p84.py` (4 tests, RED
while the six status surfaces carried 2,096/1270/1279/779-48/2,026 →
GREEN after the corrections) + `scripts/status_manifest.json` (the
single source: backend 1328 · web 795 · e2e 53 = 15+38 · badge 2176) +
`scripts/status_block.py` (the generator) — this document's own §7
expected-output comment is one of the six pinned surfaces; the §16
revision history below carries its era's numbers verbatim by doctrine.
The gate after the change: backend **1328P/0F/0S** · vitest 795/795
(inertness) · tsc 0 · eslint 0 · mypy 631/823 · e2e:full 53/53 ·
mobile-nav 17/17 + translate · the probes PASS · 8 screenshots
(624-631) pixel-verified.


This revision
(2026-12-03, session 185/186 / P83) was verified on a FULLY-REBUILT
host (the sandbox recycle took the repo — re-cloned; PG 17 rootless
re-installed via §3's own script with the §3 role/DB steps re-walked
[30 tables · 99 policies into BOTH databases, zero errors]; Redis
rebuilt from source [PONG]; the venv + node_modules + chromium-1208
reinstalled; the §6–§9 dev stack up [backend :8000 health 200, web
:3000]; the canonical substrate bootstrapped) and every P82 baseline
number reproduced exactly BEFORE any change — ZERO matrix drift
(backend 1320P ×2 · vitest 795/795 ×2 · tsc 0 · eslint 0 · mypy
631/823 · e2e:full 53/53 · the p47/p48/p53/p54/p55/p58/p62/p63/p72f3
probes PASS · mobile-nav 17/17 + the translate probe PASS — the
TWENTIETH consecutive sprint, NO TailwindCSS v4 bug · the
.env.example sweep holds). The P83 sprint itself is CI + test
infrastructure (audit report 2's F-05, closed): the new **e2e-live CI
lane** in `.github/workflows/ci.yml` — the full 53-spec live suite
against a REAL stack on every push (PG 16 + Redis 7 service containers,
the SQL-First schema into `ledgersg_dev`, the framework-table migrate,
the Django backend on :8000 with a health-endpoint readiness wait, the
canonical bootstrap substrate, `E2E_API_URL` at the test-step env +
`--workers=1`) — wired into the `ci-summary` needs so the lane gates
the pipeline's overall status; the no-backend subset job stays the fast
lane. Guarded by `scripts/p83-probe-ci-live-e2e.py` (9/9, the
p63/p72f3 REAL-YAML-walk idiom). The F-10 residue closed: the
overdue-marking sweep (`mark_overdue_documents_task`) — shipped P81,
seeded by `scripts/seed_beat_tasks.py` — had ZERO direct tests; the
P83 batch (4 tests) pins its own contract. The claim-precision doc
register: the security badge scoped to the closed findings register,
the WCAG bullet AA, the Quick Start's host-agnostic verification, the
roadmap E2E/CI-CD items checked off, the CLAUDE.md status-table +
Latest-Milestone drift. The gate after the change: backend
**1324P/0F/0S** (1320 + 4) · vitest 795/795 (inertness) · tsc 0 ·
eslint 0 · mypy 631/823 · e2e:full 53/53 · mobile-nav 17/17 +
translate · the probes PASS (the new p83 among them). The §1–§11 path
itself was re-walked as part of the rebuild (the validation), and the
CI lane's own steps (the .env-from-template preparation, the migrate,
the health wait, the substrate bootstrap) were validated against the
same live stack.


This revision
(2026-12-03, session 179 / P80) was verified on a FULLY-WIPED host
(the recycle took the repo, the PG data, Redis, the venv, node_modules,
the ssh shim and paramiko; only the PG deb cache, the extracted PG root
and chromium-1200 survived — the third full rebuild in five sessions)
and every P79 baseline number reproduced exactly BEFORE any change —
ZERO matrix drift (backend 1281P/0S ×2 · vitest 795/795 (97 files) ×2
· tsc 0 · eslint 0 · mypy 822/823 · build:server green + the prod-CSP
smoke 5/5 · the CI shape 15P/38S · rls_smoke 13/13 · mobile-nav 17/17
+ the translate probe PASS — the SEVENTEENTH consecutive sprint · the
p47/p48/p53/p54/p55/p58/p62/p63/p72f3 probes PASS · npm audit 0 +
--omit=dev 0 + pip-audit 0 · the .env.example sweep holds). The
rebuild itself took ZERO detours (the P79-era deviations — the DB
name, the app-role password, the LOG_DIR override — avoided by
following the documented conventions), which became the session's
deliverable: the validated rebuild sequence is now the runbook
`docs/ledgersg-dev-sandbox-setup-and-configation_SKILL.md` (the
Agent-Skills-spec-compliant fast path for sandbox rebuilds: the §0
conventions, the recycle-survival survey, PG/Redis/venv/chromium, the
readiness gate, the troubleshooting table), pinned to the codebase by
the standing truth gate
`tests/security/test_sandbox_runbook_truth_p80.py` (5 tests: the
test-DB name, the app-role password line, LOG_DIR, every named entry
point, the suite-count floor — TDD-proven: the §0 line broken →
RED → restored → GREEN). The sprint's finding was on the RESET-OK
contract surface (the session's own §7-order reset ran BEFORE any
e2e): the line's documented contract ("names the full canonical
world … 4 contact(s)") was broken on pre-e2e hosts — the three e2e
marker contacts are minted by the specs' own beforeAll, and the
reset gate asserted the set one-sidedly (strays rejected, missing
markers ignored), so the fresh host printed RESET OK with "3
contact(s)" (executed RED). The P80 fix: the reset gate
find-or-creates the missing canonical marker rows before counting
(the markers' own doctrine — name + contact_type=CUSTOMER +
is_customer; the DB's contact_contact_type_check forbids blank, the
model's CharField does not — a live constraint the first draft hit),
making the RESET OK line byte-identical on every host state; the
specs' beforeAll reuses the rows (e2e:full 53/53 re-proven post-fix;
the p53/p54/p55 trilogy PASS; idempotence proven over repeated
resets). The suite moves 1281 → 1286 (+5 the truth gate's tests);
ruff 0; the web suite 795/795 unchanged (the inertness proof); no
schema change, no API-surface change, no web source change, no new
env var.

This revision
(2026-12-02, session 177 / P79) was verified on a REBUILT host (the
sandbox recycled mid-session: repo gone, PG data in the P39
partial-survival shape, Redis/venv/node_modules gone — chromium + the
PG deb cache survived; the full documented recovery re-walked: §3
roles/databases, §4 schema into BOTH DBs [30 tables · 99 policies],
§5 Redis built from source, §6 the venv, the web node_modules + the
matching chromium; the stack up, the substrate bootstrapped canonical)
and every P78 baseline number reproduced exactly BEFORE any change —
ZERO matrix drift (backend 1279P/0S ×2 · vitest 795/795 (97 files) ×2
· tsc 0 · eslint 0 · mypy 823/823 · build:server green + the prod-CSP
smoke 5/5 · the CI shape 15P/38S · rls_smoke 13/13 · mobile-nav 17/17
+ the translate probe PASS — the SIXTEENTH consecutive sprint · the
p47/p48/p53/p54/p55/p58/p62/p63/p72f3 probes PASS · npm audit 0 +
--omit=dev 0 + pip-audit 0 · the .env.example sweep holds). The
sprint's finding was on the TEST-INFRASTRUCTURE surface (the recovery
walk itself — the session re-derived the §4/§7 bootstrap and then
audited the ALTERNATIVE path the docs promise): common/test_runner.py's
SchemaTestRunner, wired by TEST_RUNNER in config/settings/testing.py
and documented in AGENTS.md as a working "Alternative" to pytest, had
ZERO live consumers (pytest never instantiates it — conftest's
django_db_setup is `pass`) and was BROKEN BY CONSTRUCTION — it loaded
the schema, then super() tried to re-create the same test DB (the
DuplicateDatabase destroy prompt — executed RED: EOFError exit 1 on
any real DB test; a "yes" at the prompt DROPPED the §4-pre-initialised
DB empty AFTER the runner's own load). The P71 dead-code class (the
scaffold-era pretense that PRESENTS as schema behavior), missed by the
P71 sweep. The P79 remediation is the pure-removal + gate pattern:
the runner file + the TEST_RUNNER key + the AGENTS.md "Alternative"
block deleted (no replacement runner — pytest is the single path, per
§7); the standing gate
tests/security/test_no_dead_test_runner_p79.py (the P71 AST-walk
shape: no LOCAL module may subclass Django's test runners, no
settings module may assign TEST_RUNNER) pins the closure — the suite
moves 1279 → 1281 (+2 the gate's own tests); the mypy ratchet shrinks
823 → 822/823 (the runner carried 1 error; the never-grows rule
holds with +1 headroom). The §4 fresh-host path itself was validated
by the recovery walk (the session's three detours — a wrongly-named
test DB, a custom app-role password vs the documented
CHANGE_ME_IN_PRODUCTION default [the DEPLOYMENT.md:440 note], a
LOG_DIR override vs the documented default — were deviations FROM
the docs, repaired BY the docs: the validation).

This revision
(2026-12-02, session 176 / P78) was verified on a SURVIVED host (the
first non-recycled host in four sessions: PG running with its data
intact [30 tables · 99 policies], Redis PONG, the venv + node_modules
+ chromium intact, the stack up, the substrate canonical) and every
P77 baseline number reproduced exactly BEFORE any change — ZERO
matrix drift (backend 1279P/0S ×2 · vitest 795/795 (97 files) ×2 ·
tsc 0 · eslint 0 · mypy 823/823 · build:server green + the prod-CSP
smoke 5/5 · the CI shape 15P/38S · rls_smoke 13/13 · mobile-nav 17/17
+ the translate probe PASS — the FIFTEENTH consecutive sprint · the
p46 [two-run contract]/p47/p48/p53/p54/p55/p58/p62/p63/p72f3 probes
PASS · npm audit 0 + --omit=dev 0 + pip-audit 0 · the .env.example
sweep holds · the CI pipeline GREEN live on 75ef0b08). The sprint's
finding was on the AUDIT TRAIL's collection contract (the P77
report's carry-forward, examined at the collected-orgs level): the
GC's own TRIGGER-WRITTEN audit rows escape every collection — the
audit trail is written by DB triggers (audit.log_change()), the
Django collector plans its audit-row cascade BEFORE the triggers
write the collection's own DELETE records, and the table carries no
FK by design — so the escapees accumulated forever (executed RED: a
fresh p52 universe's collection RAISED the orphan count 2005 → 2670;
measured standing pile: 4000 rows = 72% of the table), while the
GC's docstring claimed "audit rows" collected — false in fact. The
P78 remediation is the AUDIT-ORPHAN pass — no schema change, no
backend source change, no web source change, no e2e spec change:
(1) the GC gained the post-delete SWEEP (every dead-org event_log
row — its own escapees + the accumulated pre-P78 pile; the demo
org's own canonical history untouched; the post-state prints the
swept count — GREEN: 4000 collected → 0 orphans, the demo org's
1045 rows retained); (2) the reset gate ASSERTS zero audit orphans
(a VERIFY FAIL names the count) + the RESET OK line gained the
"audit orphan(s) 0" segment (the P74/P75/P76/P77 output-contract
convention); (3) the new --gate-only flag runs only the verification
block — the FAIL-path proof tool (planted orphan → exit 1 naming the
problem; the full reset's sweep then heals it — the reset heals what
it can, the gate catches what it can't); (4) the p55 probe's regex
gained the optional segment (parsing every historical shape — one
word-order bug in the first draft caught and fixed by the probe
itself, the TDD loop working as designed). The user-orphan class
measured ZERO (no separate sweep warranted); the bank-account
field-level and org-settings surfaces carry no mutator (no finding —
the theoretical-only class, documented as examined).

This revision
(2026-12-02, session 174 / P77) was verified on a FULL-RECYCLE fresh
host (the sandbox wiped the repo + PG's data dir [the documented
partial-survival class: pg_notify missing under a surviving PG_VERSION
— the installer's idempotence guard fooled; wiped + re-initdb'd via
docs/setup_pg_z.sh] + Redis + the venv + node_modules; the repo
re-cloned at f8cddeb, the ledgersg role + both databases re-created +
database_schema.sql re-loaded [§4's counts exact: 30 tables · 99
policies], Redis re-installed rootless, the backend venv re-created
via the pip-carrying python3.12 + .env from the template [the
documented two-convention alignment: the role's password set to the
scripts' ledgersg_secret_to_change AND the backend given its .env so
both agree], node_modules + chromium re-installed, the substrate
bootstrapped + reset to canonical) and every P76 baseline number
reproduced exactly BEFORE any change (backend 1279P/0S ×2 · vitest
795/795 (97 files) ×2 · tsc 0 · eslint 0 · mypy 823/823 · build:server
green + the prod-CSP smoke 5/5 · the CI shape 15P/38S · rls_smoke
13/13 · mobile-nav 17/17 + the translate probe PASS — the FOURTEENTH
consecutive sprint · the p46 [two-run contract]/p47/p48/p53/p54/p55/
p58/p62/p63/p72f3 probes PASS · npm audit 0 + --omit=dev 0 + pip-audit
0 · the .env.example sweep holds · the CI pipeline GREEN live on all
three P76-era pushes [6378f979/4912216d/f8cddeb — the actions-page
read]) — ZERO matrix drift; the sprint's finding was on the
CANONICAL-CONTACT PROFILE surface (the P76-M2 follow-on, one level
deeper: the gate asserted the contact NAME SET — but never the FIELDS
on the canonical row). The P77 remediation is the CANONICAL-PROFILE
pass — no behavior change, no API-surface change, no schema change,
no backend source change, no web source change, no e2e spec change:
(1) TWO MINTERS DISAGREED on the canonical contact's profile — the
bootstrap's documented "truthful profile" (P50/TOOLING-P50-M4+M5: uen
519234567K · gst_reg_number M9123456X · peppol_id 0195:519234567K)
vs the p11 e2e helper's UNCONDITIONAL PATCH of its own round-trip
vector over the same row (uen T08LL1234A et al — executed RED: RESET
OK printed while the row carried p11's values); (2) the fix rides the
P75 "Demo Operating" precedent in the RESET layer (the spec's PATCH
is the surface under test and stays BY DESIGN): the compactor
RESTORES the bootstrap's mint on every reset (idempotent; the
non-minted fields phone/address_line_1/postal_code reset to blank,
the bootstrap's own shape) + the gate ASSERTS the canonical profile
(a VERIFY FAIL names the drifted fields); the round trip is
psql-verified (p11 mutates → the reset restores → RESET OK); the
reset heals what it can, the gate catches what it can't. The RESET OK
contract is unchanged in shape (12/0/0/1 bank account/the canonical
contact set/probe set 0/0/1417.00) — but its "canonical world" claim
is now true in fact on the profile surface too.

This revision
(2026-12-01, session 172 / P76) was verified on a SURVIVED host at
audit time (the sandbox kept the repo at eb4070e6 + PG running with
both databases + all four roles + the §4-exact schema, Redis, the
venv, node_modules, chromium, and the live stack — the first
fully-survived verification; the substrate reset to canonical ran
BEFORE any audit line; a mid-session recycle then re-cloned the repo
and the sprint was re-executed deterministically with the same
findings — every number below re-measured on the re-built host) and
every P75 baseline number reproduced exactly BEFORE any change
(backend 1279P/0S ×2 · vitest 795/795 (97 files) ×2 · tsc 0 · eslint 0
· the coverage ratchet exit 0 · build:server green + the prod-CSP
smoke 5/5 · e2e:full 53/53 from a TRUE canonical reset · the CI shape
15P/38S · rls_smoke 13/13 · mobile-nav 17/17 + the translate probe
PASS — the THIRTEENTH consecutive sprint · mypy 823/823 · npm audit 0
+ pip-audit 0 · the .env.example sweep holds · the schema drift zero
[99 policies]) — ZERO matrix drift; the sprint's finding was on the
E2E MINT surface (the audit seam this sprint, the session-170
"suggested next"). The P76 remediation is the E2E MINT-CONVENTION
pass — no behavior change, no API-surface change, no schema change,
no backend source change, no web source change (the one web diff is
an e2e SPEC file's mint address + comment): (1) the p10 e2e spec's
register mint moved to the probe convention domain (e2e-p10-<stamp>@
ledgersg.example.sg — GC-collectable by construction; the register
endpoint has no domain restriction, the journey unchanged) + the GC
gained the e2e-p10--prefix + @ledgersg.sg pair as its THIRD criterion
for the FOUR accumulated pre-P76 universes (verified live: they stood
through every RESET OK while the line printed "probe set 0/0" —
collected this session); (2) the canonical CONTACT world: the
compactor collects every other "E2E"-prefixed contact nothing
references (RESTRICT-aware) + the reset gate asserts the set + the
RESET OK line names it (4 contact(s)); the p55 probe's RESET-OK regex
tolerates every historical shape. The RESET OK contract:
RESET OK — canonical 12 documents · 0 payments · 0 bank transactions ·
1 bank account(s) · 4 contact(s) · probe set 0 users / 0 orgs ·
aged 1417.00.

This revision
(2026-12-01, session 170 / P75) was verified on a FULL-RECYCLE fresh
host (the sandbox wiped to download/ + upload/ only: the repo
re-cloned at b2b62f96, the PG binaries survived but the data dir was
partially wiped — the documented partial-survival class, re-initdb'd
via docs/setup_pg_z.sh; the ledgersg role + both databases re-created +
database_schema.sql re-loaded [§4's counts re-verified exact], Redis
re-installed rootless, the backend venv re-created, node_modules +
playwright chromium re-installed) — so the §1–§11 path ran end-to-end
from nothing AGAIN, the fifth full-recycle verification of the guide's
own story, and every P74 baseline number reproduced exactly BEFORE any
change (backend 1279P/0S ×2 · vitest 795/795 (97 files) · tsc 0 ·
eslint 0 · the coverage ratchet exit 0 · build:server green + the
prod-CSP smoke 5/5 · e2e:full 53/53 from a TRUE canonical reset · the
CI shape 15P/38S · rls_smoke 13/13 · mobile-nav 17/17 + the translate
probe PASS — the TWELFTH consecutive sprint · mypy 823/823 · npm audit
0 + pip-audit 0 · the .env.example sweep holds) — ZERO matrix drift;
the sprint's findings were all on the SUBSTRATE-TOOLING surface (the
audit seam this sprint). The P75 remediation is the SCRATCH-SUBSTRATE
COMPLETENESS pass — no behavior change, no API-surface change, no
schema change, no backend source change, no web source change: (1) the
rls_smoke's mint moved to the probe convention domain + the GC gained
the rls_smoke_-prefix criterion for the accumulated pre-P75 universes
+ the GC's delete order is now explicit (payments -> bank accounts ->
org cascade — the RESTRICT/PROTECT web, hit live on the first
collection attempt); (2) the bootstrap's NEW step 3b mints the
canonical "Demo Operating" bank account (the p47/p48 probes'
bank-account dependency is DOCUMENTED CANONICAL STATE, previously
satisfied only by un-reset e2e mints — executed RED: both probes exit
1 on a bank-account-free substrate) + the compactor collects every
non-canonical bank account + the reset gate asserts exactly one
canonical account; (3) the reset's probe-set query gained the same
union as the GC (the "probe set 0/0" claim true in fact). The proofs:
the GC collected the standing rls_smoke universe (165 rows incl.
cascades), p47/p48 GREEN on the canonical state, e2e:full 53/53 from
the remediated reset with the post-run reset returning exactly the
canonical world (RESET OK — 12 documents · 0 payments · 0 bank
transactions · 1 bank account(s) · probe set 0/0 · aged 1417.00), the
p53/p55/p46 probes PASS, the backend suite 1279P/0S unchanged ×2 + the
web suite 795/795 unchanged ×2 (the inertness proofs — the sprint
touches no production file). The CI pipeline GREEN on all three P74
pushes (verified live from GitHub's actions page — the P74 closure
read completed this session).

This revision
(2026-12-01, session 168 / P74) was verified on a FULL-RECYCLE fresh
host (the sandbox was wiped to download/ + upload/ only: the repo
re-cloned at 20304685, rootless PG 17 re-installed via
docs/setup_pg_z.sh, the ledgersg role + both databases re-created +
database_schema.sql re-loaded [§4's counts re-verified exact: 30
domain tables · 47 NUMERIC(19,4) · 0 audit INSERT policies], Redis
re-installed rootless, the backend venv re-created, node_modules +
playwright chromium re-installed) — so the §1–§11 path ran end-to-end
from nothing AGAIN, the fourth full-recycle verification of the
guide's own story, and every P73 baseline number reproduced exactly
BEFORE any change (backend 1279P/0S ×2 · vitest 795/795 (97 files) ·
tsc 0 · eslint 0 · the coverage ratchet exit 0 · build:server green +
the prod-CSP smoke 5/5 · the CI shape 15P/38S · rls_smoke 13/13 ·
mobile-nav 17/17 + the translate probe PASS — the ELEVENTH
consecutive sprint · mypy 823/823 · npm audit 0 + pip-audit 0 · the
schema drift re-check zero · the .env.example sweep holds) — with ONE
drift, the sprint's own finding: the e2e:full run failed 52/53 on
the freshly-reset substrate (the banking statement-import spec's
strict-mode violation — its bare role locator resolves to TWO "Import
Statement" buttons whenever the transactions list is empty: the
section-header CTA + the empty-state card's own button). The P74
remediation is E2E RUN-STABILITY — no behavior change, no
API-surface change, no schema change, no backend source change: the
spec's click scoped to the header CTA (the "Bank Transactions"
heading region — one button on EVERY substrate state), and — the
second finding the sprint's own screenshot capture surfaced — the
substrate compactor's BANK-TRANSACTION collection gap closed (the
pre-P74 compactor collected documents/payments/journal entries but
never banking.bank_transaction, so imported statements survived every
`make substrate-reset` while the gate printed RESET OK; the
verification now asserts bank transactions = 0 and the RESET OK line
names the count — §9's P74 note). The proofs: the remediated spec
green on the SAME empty substrate (the RED run's state), the FULL
e2e:full 53/53 from a TRUE canonical reset (the M1+M2 interaction),
the p53/p55/p46 probes PASS, lint-scripts 0, the backend suite
1279P/0S unchanged ×2 (the inertness proof — the sprint touches no
backend file). The CI pipeline GREEN on all four post-P72 pushes
(read live from the public GitHub API).

This revision
(2026-12-01, session 166 / P73) was verified on a FULL-RECYCLE fresh
host (the deepest class — the sandbox was wiped to `download/` +
`upload/` only: the repo re-cloned at `19e730fe`, rootless PG 17
re-installed via `docs/setup_pg_z.sh`, the `ledgersg` role + both
databases re-created + `database_schema.sql` re-loaded [§4's counts
re-verified exact: 30 domain tables · 47 NUMERIC(19,4) columns · 0
audit INSERT policies], Redis re-installed rootless, the backend venv
re-created, node_modules + playwright chromium-1208 re-installed) — so
the §1–§11 path ran end-to-end from nothing AGAIN, the third
full-recycle verification of the guide's own story, and every P72
baseline number reproduced exactly BEFORE any change (backend 1279P/0S
×2 · vitest 786/786 (95 files) · e2e:full 53/53 · the CI shape
15P/38S · rls_smoke 13/13 · mobile-nav 17/17 + the translate probe
PASS — the TENTH consecutive sprint · mypy 823/823 · npm audit 0 +
pip-audit 0 · the schema drift re-check zero · the `.env.example`
sweep holds). The P73 findings + remediation: the five create-next-app
scaffold SVGs in `apps/web/public/` (zero references repo-wide — the
web-side scaffold-artifact register, the P70/P71 class) deleted
RED-first + the NEW no-dead-public-assets standing gate
`apps/web/src/__tests__/no-dead-public-assets.test.ts` (RED the
5-file register → GREEN 4/4; the public/ folder leaves the tree — the
build + prod-CSP 5/5 + e2e 53/53 all green without it); the web
manifest's own no-dead-dependencies standing gate
`apps/web/src/__tests__/no-dead-dependencies.test.ts` (the P69
hand-walk institutionalized — 39/39 alive, the machinery proven by the
synthetic-manifest self-tests + a live injection drill: a fake dep
flagged, then reverted byte-identical); and this guide's own §9 truth
pass (the frontend-gates line had sat four sprints stale at 779/92 —
the live count 786/95 at the sprint's start, 795/97 after the gates).
The backend tree is UNTOUCHED by the sprint (the suite 1279P/0S
unchanged ×2). The CI pipeline GREEN and STABLE on all three post-P72
pushes (read live from the public GitHub API).

This revision
(2026-12-01, session 164 / P72) was verified on a FULL-SURVIVAL recycle
(the repo git-pulled; PG 17 with both databases, Redis, the backend
venv, node_modules + playwright chromium all survived; the substrate
reset to canonical and every P71 baseline number reproduced exactly
BEFORE any change — ZERO matrix drift). The P72 remediation is
CI-HEALTH + MANIFEST DELETION — no behavior change, no API-surface
change, no schema change (the §19 v1.2.4 surface is untouched; this
guide's §1–§15 flow is byte-identical): the CI pipeline's own RED
status closed (the first sprint to walk the pipeline's live state —
the last three pushes all failed: the e2e job's Playwright-chromium
install step exits 1 on the drifting ubuntu-latest image while the
same pinned @playwright/test 1.58.2 + its chromium build run green in
the dev sandbox — the runner pinned to ubuntu-24.04 + one bounded
install retry; the security-scan job's `safety check` can never pass
again [safety 3.8.1 itself requires filelock<4.0 while its own DB
flags every filelock >=3.20.4 — proven live on the exact CI-shaped
tree, exit 64, 14 findings] — the gating auditor swapped safety ->
pip-audit, the PyPA auditor over the authoritative PyPI advisory DB, 0
findings verified live — the P71 report's own suggested-next,
institutionalized as the CI step; the stale 1199 header count brought
to the live number), and THREE never-referenced production pins
deleted RED-first (the P68 py-moneyed class, now with its own gate
tests/security/test_no_dead_dependencies_p72.py — RED the 3-pin
register -> GREEN 9/9): pydantic==2.12.5 (zero references repo-wide;
the pin carried the live safety-DB advisory SFTY-20261029-23230),
structlog==25.5.0 (the never-wired "Structured logging" pretense),
argon2-cffi==25.1.0 (the hasher never selected — the security-shaped
capability protecting nothing) + the dev-chain close (pre-commit
retired — no .pre-commit-config.yaml exists; its only living function
was transitively supplying PyYAML to the p63 wiring probe — now the
explicit pyyaml==6.0.4 dev pin; the virtualenv->python-discovery->
filelock chain's 13 safety-DB advisories leave the manifest tree). The
suite 1270P/0S -> 1279P/0S (+9 the gate; the deletions remove zero
tests; two consecutive runs on the venv re-created from the cleaned
manifest); the mypy ratchet 823/823 unchanged; the mobile-nav verdict
holds for the NINTH consecutive sprint — NO TailwindCSS v4 bug.
§7's expected count is the only step-level edit (1270 -> 1279 with the
P72 genealogy). The post-push follow-up loop closed the security-scan
job's pip-audit step at its ROOT CAUSE (three pushes' runs read live:
the audit ran on the runner's SYSTEM python — pip-audit's environment
mode audits every installed distribution, and the ubuntu image bakes
its own pip/setuptools/wheel there [all image-era versions carry live
advisories; the repo's own tree audits 0, re-proven on both python
3.12 and 3.13] — so the gate failed on packages the repo never asked
for): the job now runs actions/setup-python@v5 with 3.12 + the runner
pinned to ubuntu-24.04 + the install AND audit routed through a fresh
.audit-venv (the audited scope is exactly the project tree + the
pinned tooling), guarded RED-first by
scripts/p72f3-probe-ci-audit-scope.py (5/5; the ci.yml version
comment 1.2.7).

This revision
(2026-12-01, session 162 / P71) was verified on a FULL-RECYCLE fresh
host (the sandbox was wiped to download/ + upload/ only — the repo
re-cloned, rootless PG 17 re-installed via docs/setup_pg_z.sh, the
ledgersg role + both databases re-created with database_schema.sql
re-loaded, Redis re-installed rootless, the backend venv re-created,
node_modules + playwright chromium re-installed, the substrate
bootstrapped + reset to canonical [make substrate-reset --full → RESET
OK, 12/0/1417.00] and every P70 baseline number reproduced exactly
BEFORE any change — ZERO matrix drift this sprint). The P71 remediation
is DEPENDENCY-HEALTH + DELETION — no behavior change, no API-surface
change, no schema change (the §19 v1.2.4 surface is untouched; this
guide's §1–§15 flow is byte-identical): the pytest advisory
PYSEC-2026-1845 (CVE-2026-57845, CVSS 6.8 — the /tmp/pytest-of-{user}
local-access pattern; a dev-group dependency, never shipped) closed
in-range on the pinned dev dependency (pyproject.toml pytest==9.0.2 →
9.0.3, the patched release in the same 9.0.x line — the pip-audit walk's
first finding, its RED→GREEN proof pip-audit 2 findings → 0, the
inertness proof the full suite ×2), and the dead MIGRATION surface
deleted (the P70 report's own suggested-next class): common/migrations/
— the tree's last migrations directory, never executed by ANY documented
flow (this guide's §4 loads the schema via psql; pytest runs
--no-migrations) — plus the pre_migrate signal handler + wiring in
common/apps.py (the scaffold-era schema-creation pretense; its SQL
carried GRANT USAGE ... TO PUBLIC grants the RLS design never makes) +
the NEW no-dead-migrations standing gate
tests/security/test_no_dead_migrations_p71.py (RED the register → GREEN
13/13); the URL/route-table seam walked + closed EMPTY with evidence
(scripts/p71-probe-url-table.py — 85/85 routes enumerated; the names are
the deliberate documentation convention, zero reverse() consumers by
design). The suite 1257P/0S → 1270P/0S (+13 the gate; the deletions
remove zero tests; two consecutive runs); the mypy ratchet re-pinned
DOWNWARD 825 → 823 (the dead register carried 2 errors); the mobile-nav
verdict holds for the EIGHTH consecutive sprint — NO TailwindCSS v4 bug.
§7's expected count is the only step-level edit (1257 → 1270 with the
P71 genealogy).

This revision
(2026-12-01, session 160 / P70) was verified on a FULL-SURVIVAL-recycle
sandbox (the repo, PG, Redis, the venv, node_modules and the daemonised
dev stack [web :3000 + both backends] all survived; the substrate was
reset to canonical and every P69 baseline number reproduced exactly
BEFORE any change — with two matrix drifts themselves the sprint's
findings: the shipped P69 gate file carried an E501 line over the
tests-tree floor, and a new cross-spawn critical advisory had landed on
the dev-only eslint chain). The P70 remediation is GATE-HEALTH + DELETION
— no behavior change, no API-surface change, no schema change (the §19
v1.2.4 surface is untouched; this guide's §1–§15 flow is byte-identical):
the dead SETTINGS tier closed (the P69 report's own suggested-next seam —
four zero-reader module-level assignments in config/settings deleted
[the scaffold-era decimal/financial trio MONEY_PRECISION /
DISPLAY_PRECISION / DEFAULT_CURRENCY, and the no-op MIGRATE flag whose
real mechanism was always the pytest.ini --no-migrations addopt], the
pytest.ini narrative corrected with it), the P69 gate file's E501 line
wrapped to the floor (the standing ruff tests E501 gate repaired: 1 →
0), and the cross-spawn critical advisory closed in-range
(package-lock 7.0.6 → 7.1.2 via npm audit fix — the patched release
inside eslint's semver spec, no override forcing, no engine-floor
conflict; prod exposure was verified 0 via npm audit --omit=dev both
before and after). One new standing gate pins the settings tier:
tests/security/test_no_dead_contract_classes_p70_settings.py (a
reference walk over config/settings with the Django/Celery/CORS/
ratelimit/DRF contract keys the skip set — RED the 4-key register →
GREEN 0). The suite moves 1247P/0S → 1257P/0S (+10 the gate; the
deletions remove zero tests); vitest 786/786 and e2e 53/53 unchanged
(the dev-dep bump proven inert); the schema-vs-live drift re-check
zero drift; npm audit 0 (repaired). §7's expected count updated with
the P70 genealogy.

This revision
(2026-12-01, session 158 / P69) was verified on a FULL-SURVIVAL-recycle
sandbox (the repo, PG, Redis, the venv, node_modules and the daemonised
dev stack [web :3000 + both backends] all survived; the substrate was
reset to canonical and every P68 baseline number reproduced exactly
BEFORE any change). The P69 remediation is DELETION-ONLY — no behavior
change of any kind, no API-surface change, no schema change (the §19
v1.2.4 surface is untouched; this deployment guide's §1–§15 flow is
byte-identical): the sprint closed the dead CONTRACT layer the P68
gate never walked — 27 zero-reference defs deleted (12 never-routed
DRF serializer classes + the TrialBalanceEntrySerializer cascade, 4
never-applied permission classes [security-shaped capability protecting
nothing], 4 never-raised exception classes, 6 dead model members [the
abstract SequenceModel no concrete model inherits, the model methods/
properties no consumer calls, the system-role definitions dict
duplicated inline by the live role-creation path], the flat-service
method in the single apps/coa/services.py module the P68 gate's
directory-only glob never walked, and the never-read contextvar getter
+ its dead store). Two new standing gates pin the class:
tests/security/test_no_dead_contract_classes_p69.py (backend, the
whole-tree reference walk over the contract seams, the P68 gate's
flat-module hole closed) and apps/web/src/__tests__/dead-exports.test.ts
(web, the symbol tier under the file tier: no fully-dead exported
symbol — 28 web dead exports deleted incl. the cascades). The suite
moves 1238P/0S → 1247P/0S (+9 the backend gate; the deletions remove
zero tests — none of the 27 was ever referenced by any test); vitest
783 → 786 (+3 the web gate; two consecutive runs); the mypy ratchet
re-pinned DOWNWARD 849 → 825 (the shrink-only ratchet's documented
convention); the schema-vs-live drift re-check re-run (99 RLS policies
+ the full pg_dump surface, identical — zero drift). §7's expected
count updated with the P69 genealogy.

This revision
(2026-12-01, session 156 / P68) was verified on a FULL-SURVIVAL-recycle
sandbox (the repo, PG, Redis, the venv, node_modules and the :3000 web
server survived; only the two daemonised backends were re-daemonised;
the substrate was reset to canonical and every P67 baseline number
reproduced exactly BEFORE any change). The P68 remediation is
DELETION-ONLY — no behavior change of any kind, no API-surface change,
no schema change (the §19 v1.2.4 surface is untouched; this deployment
guide's §1–§15 flow is byte-identical): the sprint closed the P0
audit's L-06 register, dead code standing since 2026-11-21 — 8
zero-reference service methods (GSTCalculationService.calculate_tax_
inclusive_gst + validate_gst_precision, GSTReturnService.get_f5_json,
TaxCodeService.validate_tax_code_for_invoice + get_current_gst_rate,
the three private TransmissionService _get_*_service helpers), the
test-only `Money` class in common/decimal_utils.py (+ its 7 tests),
the never-imported `py-moneyed==3.0` dependency (pyproject.toml), the
never-imported `next-themes` dependency (apps/web), and the
never-rendered `match-suggestions.tsx` component (+ its test). Two new
standing gates pin the class: tests/security/test_no_dead_service_
methods_p68.py (backend, a whole-tree reference walk) and
apps/web/src/__tests__/orphan-graph.test.ts (web, an import-graph
reachability walk from the Next.js entry surface, dynamic imports
resolved). The suite moves 1236P/0S → 1238P/0S (−7 Money tests +9 the
backend gate); vitest 786 → 783 (−6 the component's tests +3 the web
gate); the mypy ratchet re-pinned DOWNWARD 859 → 849 (the deletions
shrink the count — the shrink-only ratchet's documented convention);
the vitest src/app/** coverage floor re-measured at the shrunk surface
(lines 77 → 76, statements 76 → 75: the dead component's test-exercised
lines left the tier's denominator). A fresh schema-vs-live drift check
(scratch DB loaded from database_schema.sql, all 99 RLS policies + the
full pg_dump surface compared byte-identical) was added to the audit
register as evidence the SQL-First contract holds.


This revision
(2026-12-01, session 154 / P67) was verified on a FULL-SURVIVAL-recycle
sandbox (the lightest class ever: the repo, PG, Redis, the venv,
node_modules AND the entire daemonised stack [:8000, :8001, :3000] all
survived — nothing needed re-daemonisation; the substrate was reset to
canonical and every P66 baseline number reproduced exactly BEFORE any
change). The P67 remediation is TEST-LAYER ONLY — no production code,
no schema change (the §19 v1.2.4 surface is untouched; this deployment
guide's §1–§15 flow is byte-identical): the suite's LAST remaining skip
— the registered H-08 send_invoicenow deferral — was a VACUOUS test
(a docstring plus a sole unconditional `pytest.skip`, zero assertions)
over functionality shipped the same day the deferral was registered
(P5/C-2 wired the real transmission pipeline: the PeppolTransmissionLog
row + the Celery task + the real log id). The test body is now written
to its documented contract (queue the real task, return the real log
id, the log row at PENDING) and the suite moves 1229P/1S → **1236P/0S
— the ZERO-SKIP suite** (§7 updated). The new standing gate
`tests/security/test_no_vacuous_skips_p67.py` pins the class-level
lesson: no test function may be a docstring + a sole unconditional
`pytest.skip(...)` call (a test that can never assert anything — the
sanctioned shapes, proven by the gate's own self-tests, are skipif, the
conditional runtime skip with assertions after the guard, and a runtime
skip in a body that also pins contract). The read-side audit-log review
(the register's suggested next) concluded this session with live
evidence: a self-set tenant context as `ledgersg_app` exposes any
org's rows (audit/documents/journal alike) — the caller-settable-GUC
ground truth every tenant table's SELECT policy carries; registered as
the reviewed architectural limit (no API endpoint reads audit.event_log
— re-verified; a DB-layer closure would need per-table SECURITY
DEFINER read functions, a migration-weight change with no current
consumer). No API/frontend/schema/config changes. The §1–§15 path and
all commands in this guide are unchanged.


This revision
(2026-12-01, session 152 / P66) was verified on a SHALLOW-recycle
sandbox (the repo, PG, Redis, the venv, node_modules and even the :3000
web server all SURVIVED; only the two daemonised backends died and were
re-daemonised). The P66 remediation is TEST-LAYER ONLY — no production
code, no schema change (the §19 v1.2.4 surface is untouched; this
deployment guide's §1–§15 flow is byte-identical): the four
never-executing tests (three rate-limit security tests + one
stale-skipped contract test, all dead-skipped since their writing) now
run and pass — the suite count moves 1219P/5S → **1229P/1S** (§7
updated; the only remaining skip is the registered H-08 deferral), and
the new standing gate `tests/security/test_no_dead_skips_p66.py`
pins the class-level lesson (no unconditional `@pytest.mark.skip` may
land again — the sanctioned shapes are `skipif` and the runtime
`pytest.skip(...)`). The rate-limit live checks in the P10 spot-check
block (§9) are now pinned by executing tests
(`tests/security/test_rate_limiting.py::TestAuthRateLimiting` +
`TestGlobalThrottling` — the register 5/hour and login 10/min 429s and
the DRF user throttle 5/minute, all executing wherever the cache
backend is live, including CI's redis:7 service). Every P65 baseline
number reproduced exactly before any change, and the full gate matrix
re-measured green after (the screenshots 480–487 re-captured on the
reset canonical substrate).

This revision
(2026-12-01, session 150 / P65) was re-verified on a SHALLOW-recycle
sandbox — the lightest class since P49: the repo, the PG binaries + data
dir + socket, Redis, the backend venv AND node_modules all SURVIVED the
recycle; only the daemonised stack died, and the §1–§11 path shrank to
the stack re-daemonisation + the substrate reset — every P64 baseline
number reproduced exactly before any change (pytest 1207P/5S · p62 5/5 ·
p63 4/4 · the lint gates 0 · mypy 859/859 · vitest 786/786 at the P64
ratchet · tsc/eslint 0 · build + prod-CSP 5/5 · e2e:full 53/53 ·
CI-shape 15P/38S · rls 13/13 · mobile-nav 17/17 + translate PASS ·
RESET OK 12/0/1417.00). The P65 headline: the audit-log write surface
FULLY closed — two app-role-reachable shapes remained open under the
§18 scoped policy (both proven live: the NULL-org noise forgery, row id
716; the set_config context-setting bypass), and the §19 closure
(schema v1.2.4) makes audit.append_event (SECURITY DEFINER, the
log_change search_path discipline) the ONLY INSERT path: the org is
DERIVED from a live whitelisted subject row — the entity itself, or the
bank_account/payment anchor for the import-batch and post-delete shapes
— never a caller-supplied parameter, never the tenant context; the
INSERT policy is DROPPED (direct INSERT denied for every non-superuser
shape); the emission layer migrates to AuditEventLog.emit (the 11 ORM
sites; _emit_auth_audit sheds the P64 SET LOCAL machinery). The new
standing gate tests/security/test_audit_log_secdef_writers_p65.py
(11 scenarios) + the P64 gate's now-inverted scenarios updated in place.
§4's verification queries now expect NO INSERT policy + the pinned
append_event proconfig; §13's ladder gains the v1.2.3 → §19 line; §7's
expected count moves to 1219; §12.3 gains the two REJECTED-forgery live
checks. The vitest per-glob coverage tiers raised at the engine-measured
floor (lib/hooks/app — the P64 register's json-aggregation follow-up).

This revision
(2026-11-30, session 136 / P58) was re-verified on a FULLY-RECYCLED fresh
sandbox — the recycle lost the clone, the venv, node_modules, Redis AND
the PG binaries AND the PG data directory this time (the SECOND complete
loss since P49), so the guide's §1–§11 path ran end-to-end from nothing:
the PG 17 install + roles/databases + schema load (30 domain tables + 47
NUMERIC(19,4) columns), Redis 8.0.2 rootless, the venv (django 6.0.10) +
npm ci + chromium-1208, the daemonised stack (:8000, :8001 as
`ledgersg_app`, :3000), the §9 bootstrap, `make substrate-reset` → the
canonical 12/0/aged 1417.00 — every documented count reproduced exactly.
The P58 headlines: the gate's own truths (the mypy ratchet now runs from
ANY interpreter — `sys.executable -m mypy` — so the CI step can actually
run on the GitHub runner, and a crashed mypy is a hard FAIL instead of a
false-green 0; `make lint-mypy` exit 0 at 860 — the pin P59 later shrank
honestly to **859** via the invoicing/tasks.py `list[str]` params; P61
closed the seam's last sibling: an interpreter with NO mypy prints
"RATCHET OK — 0/859" because `python -m mypy` exits rc=1 with zero
stdout — the fix makes the rc=1-with-zero-findings shape a hard FAIL,
provable by scripts/p57-probe-mypy-gate.py S4) + the
compactor's
reversal-partner contract delivered (the pointer-following closure + the
two-phase JE delete around `chk_reversal_consistency` + the reset gate's
new journal-entry assertions) + the GC's blast-radius guards + the ruff
UP slice (production 148 → 42). NEW in this revision: the §0 production
path in one page (the dev-vs-prod step table an operator previously had
to derive by merging §1–§11 with §12) and the §12 backup/restore
procedure (the tested pg_dump/pg_restore/verify sequence). The prior
revision (2026-11-30, session 132 / P57) was re-verified on a FULLY-RESET sandbox
— the recycle lost the clone, the venv, node_modules, Redis AND the PG
binaries, but the PG data directory SURVIVED and was REPAIRED (the new
§3 sub-path: 12 emptyable runtime subdirectories recreated
[pg_notify, pg_serial, pg_snapshots, pg_twophase, pg_stat,
pg_stat_tmp, pg_replslot, pg_logical/snapshots, pg_logical/mappings,
pg_tblspc, pg_commit_ts, pg_dynshmem, the pg_multixact pair], the stale
postmaster.pid removed, `pg_ctl start` → the WAL replay clean — the
databases, the roles AND the demo substrate intact), then Redis
reinstalled rootless per §5, the venv + node_modules + chromium-1208
rebuilt, the stack up, the substrate reset. The P57 headlines: the mypy
ratchet (the register's standing precondition — the shrink-only pin at
860 [P59: 859] over the production scope, `make lint-mypy` + the CI
step) and the
compactor's cross-universe dashboard-cache sweep (the invalidation now
lands in BOTH dev Redis dbs — the settings default db 1 and the
runserver convention db 0 — so the post-compaction mirror holds). The
prior revision (2026-11-30, session 128 / P56) was re-verified on a RECOVERED sandbox
again (the recycle kept everything; the stack answered before any
rebuild), then the P56 headline landed — the cold-reload silence (the
registered INFO-45-1, closed eleven sprints after its registration):
the web client now PRE-REFRESHES on a cold reload when the session_hint
cookie says a session exists but the in-memory access token is gone
(the token is never persisted — the zero-JWT-exposure mandate), so the
boot's first authenticated call carries a fresh token instead of eating
a 401 (measured: 2 noisy 401s per dev boot → 0; 38 requests → 35). The
first production frontend change since P44 — exactly one file
(apps/web/src/lib/api-client.ts); the frontend suite 783/783 (93 files
— the count moved for the first time since P49) and the live e2e 49/49
(the new "the cold reload is silent" test). The prior revision
(2026-11-30, session 124 / P55) was re-verified on a RECOVERED sandbox
again (the recycle kept everything; the stack answered before any
rebuild) and then — the P55 headline — the substrate-reset entry point
landed: the repo's FIRST root `Makefile` (`make substrate-reset` /
`make substrate-reset-full`) + `scripts/reset_substrate.py` compose the
trilogy (the GC → the compactor → the VERIFICATION — the canonical 12
with exact numbers, 0 payments, raw 1635.00 / netted 1417.00, the probe
set at 0; exit 1 on any mismatch; `--full` prepends the idempotent
§9 bootstrap, a no-op reuse on a healthy book). The standing gate
`scripts/p55-probe-substrate-reset.js` pins the cycle. The full gate
matrix re-executed on the reset substrate (the e2e run ALONE — the
serial-order lesson): 1199P/0F/5S (unchanged — zero production source
files in the diff), 779/779 (92 files), e2e 48/48, rls 13/13,
mobile-nav 17/17 + the `translate` probe PASS, ruff 148/73, prod-CSP
5/5, and the P46-P54 probes all re-PASS. The prior revision
(2026-11-30, session 120 / P54) was re-verified on a RECOVERED sandbox
again (the recycle kept everything; the stack answered before any
rebuild) and then — the P54 headline — the probe-org GC landed: the
p50/p51/p52 standing-gate probes mint per-run scratch users+orgs
(self-signed @ledgersg.example.sg), measured on the base tree at 33
users / 33 orgs / 1234 documents / 300 journal entries (67% of the
DB's users); `scripts/gc_probe_orgs.py` collects them (the
signature-based, transaction-wrapped, idempotent reset, speaking the
DB's own guards: the PROTECT web [memberships → roles → orgs → users],
chk_reversal_consistency [the two-phase JE delete], and the
line-immutability trigger [bypassed surgically inside the atomic
block, re-armed before commit]). The standing gate
`scripts/p54-probe-probe-org-gc.js` pins the mint → prove → collect
cycle. The full gate matrix re-executed on the GC'd DB: 1199P/0F/5S
(unchanged — zero production source files in the diff), 779/779 (92
files), e2e 48/48, rls 13/13, mobile-nav 17/17 + the `translate` probe
PASS, ruff 148/73, prod-CSP 5/5, and the P46-P53 probes all re-PASS.
The prior revision (2026-11-30, session 116 / P53) was re-verified on a RECOVERED sandbox
again (the recycle kept everything — the PG data directory AND its
processes, Redis, the venv, node_modules; the stack answered before any
rebuild) and then — the P53 headline — the substrate-compaction contract
landed: the demo book's canonical story is a NAMED, RESTORABLE state
(12 documents — the §9 bootstrap's INV-00001 + CN-00001 + the aged
seed's INV-00002..00011; 1417.00 netted outstanding; 0 payments), and
`scripts/compact_demo_substrate.py` restores it (the signature-based,
FK-safe, idempotent reset — every e2e journey's document carries an
e2e-prefixed line description, the canonical rows carry the bootstrap's
"Demo substrate" descriptions; the ledger's line-immutability trigger
is surgically bypassed ONLY inside the tool's atomic block and re-armed
before commit; the org's dashboard cache is invalidated post-delete).
The standing gate `scripts/p53-probe-substrate-compaction.js` pins the
canonical contract + the idempotence + the marker journeys'
self-healing on the compacted substrate (the REAL credit-notes +
quotes specs re-run green), and the full live gate ran 48/48 on the
compacted substrate (the fresh-substrate first-run proof). The full
gate matrix re-executed: 1199P/0F/5S (unchanged — zero production
source files in the diff), 779/779 (92 files), rls 13/13, mobile-nav
17/17 + the `translate` probe PASS, ruff 148/73, prod-CSP 5/5, and the
P46-P52 probes all re-PASS. The prior revision (2026-11-30, session 112 / P52) was re-verified on a RECOVERED sandbox
(the recycle kept EVERYTHING — the PG data directory AND its running
processes, Redis, the venv, node_modules; the stack on :8000/:8001/
:3000 answered before any rebuild, the substrate verified — the
strongest form of the §3 recovery proof is the one that never has to
run) and then — the P52 headline — the full-set contract landed: every
contract-bearing pick now sees the COMPLETE state, never a bounded
subset (execution-proven by the new standing gate
`scripts/p52-probe-full-set-contract.js`: the p11 e2e helper's
credit-note query and THIS script's own two pick queries dropped their
P51/P50-era `limit=200`/`limit=100` bounds — a bounded fetch is a guard
over a SUBSET of the state, and beyond the bound the credited maps
missed the oldest rows, the picks overrated the headroom, and the
cumulative-cap 400 returned through the limit; executed: a 210-CN org
and a 101-CN border case both broken on the base tree, both green on
the unbounded queries — the additive full-set mode, no `limit` param,
the COMPLETE filtered set). The full gate matrix re-executed on the
remediated tree: backend 1199P/0F/5S (unchanged — zero production
source files in the diff), vitest 779/779 (92 files), live e2e 48/48,
rls_smoke 13/13, mobile-nav 17/17 + the `translate` probe PASS, ruff
148/73 exact, prod-CSP 5/5, and the P46/P47/P48/P50/P51 probes all
re-PASS. The prior revision (2026-11-30, session 108 / P51) was re-verified on a FULLY-RESET sandbox
(the recycle lost everything — PG, Redis, the venvs, the clone; the
complete fresh-install path from §1 was walked live from zero: the
rootless PG 17 install via `docs/setup_pg_z.sh`, the LedgerSG role +
both databases + the v1.2.2 schema loaded into BOTH (30 domain tables +
47 numeric(19,4) money columns, exact), Redis 8 rootless, the venv +
node_modules + Playwright chromium 1208, the daemonised stack (:8000,
:8001 as `ledgersg_app`, :3000), the §9 bootstrap run clean end to end,
the substrate asserted) and then — the P51 headline — the e2e suite was
run TWICE CONSECUTIVELY on the same substrate, 48/48 both runs: the
run-stability proof. The P51 sprint completed the e2e-helper contracts
(the p11 `ensureDemoActivity` helper now speaks the contracts the
P49/P50 sprints taught the bootstrap script, execution-proven by the
new standing gate `scripts/p51-probe-e2e-helper-contracts.js`: the
invoice pick subtracts each candidate's non-VOID credited total — DRAFT
credit notes count against the P14/H-4 cumulative cap — and the F5
return-creation id rides the P21/BE-M6 LIST envelope's `results[0]`
where the pre-P51 helper read `data[0]` and THREW on any fresh-database
run); the sprint's own two-run methodology ALSO caught a latent
run-stability defect no single-run gate can see: the banking settle
test's first-outstanding-row picker settled the quotes journey's
SGT-dated converted marker invoice on the second run (the convert flow
stamps `timezone.localdate()` — one day ahead of the UTC-stamped helper
invoice in the 16:00-24:00 UTC window, so it sorts first by
`-issue_date`) and broke the quotes journey's P44 block in the same
run; fixed by pinning the banking row to its own helper invoice + the
quotes marker-substrate no-outstanding self-healing. The full gate
matrix re-executed on the remediated tree: backend 1199P/0F/5S
(unchanged — zero production source files in the diff), vitest
779/779 (92 files), live e2e 48/48 × 2 consecutive, rls_smoke 13/13,
mobile-nav 17/17 + the `translate` probe PASS, ruff 148/73 exact,
prod-CSP 5/5, and the P46/P47/P48/P50 probes all re-PASS. The prior
revision (2026-11-30, session 104 / P50) was re-verified on a RECOVERED sandbox
(the PG data directory SURVIVED the recycle — the §3 recycled-host
recovery block below was walked live: the stale postmaster.pid removed,
WAL recovery ran, the roles + both databases + the v1.2.2 schema
intact; Redis + the venv + node_modules re-provisioned) and then
re-walked the COLD-START path end to end a SECOND time (the dev
database wiped → the schema reloaded → the FIXED bootstrap, every
step's echo a proven state → the substrate asserted → `npm run
test:e2e:full` **48/48 first-run**). That re-walk shipped the P50
headline — the substrate-contract completion: the bootstrap's guards
now speak the substrate contract on EVERY re-run state, not just the
fresh host. The step-4b guard counts **APPROVED** credit notes (never
"any row" — pre-P50 a VOID-only-CN org re-ran the script to a GREEN
"reused" echo while zero APPROVED credit notes existed), the step-4a
pick is **cap-aware** (`total_incl − Σ non-VOID credit-note totals ≥
218.00` — the P14/H-4 cumulative cap; pre-P50 the newest-invoice pick
could die on the cap while an older invoice carried the headroom), and
the CN's contact derives from the picked invoice's own row (the
same-contact rule). The loud-failure completion caught two latent
defects the old masks had hidden for good — the contact-profile
PATCH's Peppol ID was never valid (the §9 step-3 truthful profile
never landed on any fresh host; now `0195:<UEN>`), and the F5
return-creation id extraction read the wrong envelope (the §9 step-5
compute never ran; the return stayed DRAFT forever; now
`results[0].id` + a COMPUTED assertion). The recovery paths are
PROVABLE: `node scripts/p50-probe-substrate-contract.js` builds three
scratch-org recovery states and runs the real bootstrap against each —
3/3 green on the remediated script (all 3 broken on the base tree).
The full gate matrix re-executed on the remediated tree: backend
**1199P/0F/5S (unchanged — zero production source files in the
diff)**, vitest **779/779 (92 files)**, live e2e **48/48 first-run on
the re-bootstrapped substrate**, rls_smoke 13/13, mobile-nav 17/17 +
the `translate` probe PASS, ruff 148/73 exact, prod-CSP 5/5, and the
P46/P47/P48 probes all re-PASS (the P47 probe with its timezone-window
fix — a probe comparing server surfaces must compute time the way the
server does). The prior revision
(2026-11-29, session 101 / P49) was re-verified on a FULLY REBUILT
sandbox (the recycle lost EVERYTHING — the PG data directory included,
so this session walked the complete fresh-install path from §1: the
rootless PG 17 install, the schema load into both databases, Redis
8.0.2, the venv + node_modules + Playwright 1208, the daemonised
stack) and then — the P49 headline — re-walked the COLD-START path a
second time end to end (the dev database wiped → the v1.2.2 schema
reloaded → the demo-substrate bootstrap → the substrate asserted →
`npm run test:e2e:full` **48/48 first-run**). That cold start exposed
and closed a substrate-contract break the accumulated databases had
masked for 25+ sessions: the bootstrap script's documents queries
spoke `?document_type=` — a filter param the documents API does not
read (the view reads `type`; see the API guide) — so the CN-count
guard counted ALL documents, the CN-creation block was skipped
entirely (its success echo masking the skip), and a fresh host's demo
substrate shipped WITHOUT its APPROVED credit note (the p11 e2e trio
failed 45/48 on every cold start). Fixed this sprint: the 4 script
sites speak `?type=`, the CN creation/approve FAIL LOUD (a rejection
prints the body and exits 1), the p11 e2e helper derives the CN's
contact from its original invoice (the same-contact rule), and §11
below gains the one-line substrate assertion every fresh host should
run. The full gate matrix re-executed on the remediated tree: backend
**1199P/0F/5S (unchanged — zero production source files in the
diff)**, vitest **779/779 (92 files)**, live e2e **48/48 first-run on
the re-bootstrapped substrate**, rls_smoke 13/13, mobile-nav 17/17 +
the `translate` probe PASS, ruff 148/73 exact, prod-CSP 5/5, and the
P46/P47/P48 probes all re-PASS. The prior revision
(2026-11-29, session 98 / P48) was re-verified on a REBUILT sandbox (the
recycle lost the processes; the DATA survived): PG 17 recovered through the
documented recycled-host recovery block below (the `pg_notify` housekeeping
directories recreated, the stale postmaster.pid removed, WAL recovery ran,
NO data loss — the roles, both databases, the v1.2.2 schema [38 dev tables /
47 money columns], and the demo substrate intact), Redis 8.0.2 reinstalled
rootless, the venv + node_modules + Playwright 1208 re-provisioned per
§6/§9, and the full gate matrix re-executed on the remediated tree: backend
**1199P/0F/5S (+12 the P48 posting-basis gates — the creation-recognition
double-post, the FX basis, the unallocate recognition)**, vitest **779/779
(92 files)**, live e2e **48/48**, rls_smoke 13/13, mobile-nav 17/17 + the
`translate` probe PASS, ruff 148/73 exact, prod-CSP 5/5, and the P48 live
contract verified through the real API (`scripts/p48-probe-posting-basis.js`
PASS — a partial-allocation-at-creation payment posts its allocated slice's
AR leg exactly once: AR −20.00, bank +50.00, 2510 −30.00, the void restores
every account). The prior revision
(2026-11-29, session 93 / P46) was re-verified on a REBUILT sandbox (the
recycle lost the processes; the DATA survived): PG 17 recovered through the
documented recycled-host recovery block below (the `pg_notify` housekeeping
directories recreated, WAL recovery ran, NO data loss — the roles, both
databases, and the v1.2.2 schema intact: 30 domain tables + 47 numeric(19,4)
columns in `test_ledgersg_dev`), Redis 8.0.2 reinstalled rootless, the venv
+ node_modules + Playwright 1208 re-provisioned per §6/§9, and the full
gate matrix re-executed on the remediated tree: backend **1171P/0F/5S
(unchanged — zero backend files in the P46 diff)**, vitest **779/779
(92 files)**, live e2e **48/48**, rls_smoke 13/13, mobile-nav 17/17 + the
`translate` probe PASS, ruff 148/73 exact, prod-CSP 5/5, and the P46 live
contracts verified through the real browser (the copy-lines button
pre-fills the editor from a real APPROVED invoice with the total exact and
the equality boundary holding; the marker-reuse probe proving two
consecutive journey runs mint no duplicate markers). The prior revision
(2026-11-29, session 91 / P45) was re-verified on a sandbox whose full
stack SURVIVED the session recycle (PG 17 with the RLS connections,
Redis, both backend instances, the web dev server, the venvs — the
deepest continuity yet; the §1–§9 path stands as re-walked live by the
session-89 revision below, with the P45 gate matrix re-executed on the
remediated tree: backend 1187P/0F/5S (+16 the P47 netting + deposit-posting gates; carries the P45 +5), vitest
771/771 (91 files), live e2e 47/47, rls_smoke 13/13, mobile-nav 17/17 +
the `translate` probe PASS, ruff 148/73 exact, prod-CSP 5/5, and the
P45 live contract verified through the real browser — a credit note
created through the new form against a real APPROVED invoice with the
money truth exact through the API). The prior revision
(2026-11-29, session 89 / P44) was re-verified on a FULLY-RESET sandbox
(no PG, no Redis, no venvs — nothing survived): the §1–§9 fresh-host path
walked live from zero (rootless PG 17 installed via `docs/setup_pg_z.sh`,
the LedgerSG role + both databases + the v1.2.2 schema created per §3/§4
— 30 domain tables + 47 numeric(19,4) columns in BOTH databases, exact;
Redis 8.0.2 rootless per §5; the venv + node_modules + Playwright 1208
builds provisioned per §6/§9; the demo substrate bootstrapped via the
§9 one-command script), then the full gate matrix on the remediated
tree reproduced exactly: backend 1166P/0F/5S (unchanged — an FE-only
sprint), vitest 761/761 (90 files, +8 the P44 gates), tsc 0, eslint
0E/0W, live e2e 46/46 (the quotes journey gains the P44 URL-prefill
guard block), rls_smoke 13/13 as `ledgersg_app` (the :8001 instance per
§12.3), mobile-nav 17/17 + the `translate` probe PASS (the fifty-sixth +
fifty-seventh settlements), `make lint-mechanical` exit 0, ruff 148/73
exact, npm audit 0, build:server green + the prod-CSP smoke 5/5, the
coverage ratchet green, and the P44 live contract re-verified through
the browser (the crafted banking deep link `/banking/?receive=1&contact=…
&document={quoteId}&amount=…` records the payment while the quote stays
APPROVED with amount_paid 0.0000 and the newest payment carries NO
allocations — the pre-fix probe on the same URL flipped the quote PAID;
the invoice detail's Record Payment CTA still prefills the visible
allocation input — the §9 deep-link UX unchanged). The prior revision
(2026-11-29, session 87 / P43) was re-verified on a RECYCLED sandbox
whose processes died but whose data survived — the §3 recovery path
walked live AGAIN (the stale `postmaster.pid` removed, the missing
empty housekeeping subdirectories recreated, WAL recovery completed — no
re-initdb, no data loss, the roles/databases/v1.2.2 schema intact at 38
domain + 7 public dev tables), fresh Redis per §5 (rebound to both
loopbacks), the venv + node_modules re-provisioned (the recycled
`~/.cache/ms-playwright` again carried only the 1200 builds — `npx
playwright install chromium` re-provisioned the pinned 1.58.2's 1208
builds), then the full gate matrix on the remediated tree reproduced
exactly: backend 1166P/0F/5S (unchanged — an FE-only sprint), vitest
753/753 (89 files, +14 the P43 gates), tsc 0, eslint 0E/0W, live e2e
46/46 (the converted-link journey gains the wrong-route block),
rls_smoke 13/13 as `ledgersg_app` (the :8001 instance per §12.3),
mobile-nav 17/17 + the `translate` probe PASS (the fifty-fourth +
fifty-fifth settlements), `make lint-mechanical` exit 0, ruff 148/73
exact, npm audit 0, build:server green + the prod-CSP smoke 5/5, and
the P43 live contracts re-verified through the browser (the quote
under `/invoices/{id}` renders QUOTATION framing with the Send button
DISABLED, InvoiceNow/Record Payment absent, "Quote To" + the converted
badge rendering; the invoice under `/quotes/{id}` renders INVOICE
framing with no Convert — the wrong route self-corrects to the
document's own truth).
The prior revision (2026-11-29, session 85 / P42) was re-verified on a
RECYCLED sandbox
whose processes died but whose data survived — the §3 recovery path
walked live AGAIN (the stale `postmaster.pid` removed, the missing
empty housekeeping subdirectories recreated, WAL recovery completed — no
re-initdb, no data loss, the roles/databases/v1.2.2 schema intact at 38
domain + 7 public dev tables), fresh Redis per §5 (rebound to both
loopbacks), the venv + node_modules re-provisioned (note: on a recycled
`~/.cache/ms-playwright`, re-run `npx playwright install chromium` — the
pinned 1.58.2 needs its matching build), then the full gate matrix on
the remediated tree reproduced exactly: backend 1166P/0F/5S (unchanged —
an FE-only sprint), vitest 739/739 (88 files, +13 the P42 gates), tsc 0,
eslint 0E/0W, live e2e 46/46 (the converted-link journey gains the
Send-disabled assertion), rls_smoke 13/13 as `ledgersg_app` (the :8001
instance per §12.3), mobile-nav 17/17 + the `translate` probe PASS (the
fifty-second + fifty-third settlements), `make lint-mechanical` exit 0,
ruff 148/73 exact, npm audit 0, build:server green + the prod-CSP smoke
5/5, and the P42 live contracts re-verified through the browser (the
APPROVED quote's Send button renders DISABLED; the APPROVED invoice +
credit note KEEP theirs enabled; the toast renders the response's
type-true "queued for sending" copy).
The prior revision (2026-11-29, session 76 / P39) was re-verified on a
RECYCLED sandbox
whose processes died but whose data survived — the §3 recovery path
walked live (a rootless PG whose unclean shutdown had lost the EMPTY
housekeeping subdirectories [pg_notify, pg_stat, pg_replslot, …]:
recreate the missing empty dirs + WAL recovery runs + no re-initdb, no
data loss, the roles/databases/schema intact at 37 dev tables) + fresh
Redis per §5 (rebound to both loopbacks) + the venv + node_modules
re-provisioned, then the full gate matrix reproduced exactly. The
prior revision (2026-11-28, session 74 / P38) was verified **PROVISIONED FROM SCRATCH
through this guide's own steps §1–§9** (the sandbox recycle had wiped the
environment completely: fresh rootless PG 17 via §3's script, the ledgersg
role + both databases + the v1.2.2 schema load, fresh Redis 8 per §5, the
venv per §6, the §7 suite green **1146P/0F/5S (+12 the P38 gates: the
credit-note InvoiceNow gates + the Celery web-process wiring — the
canonical `config/__init__.py` app import the guide's own §10 worker
command depends on)**, the §9 web tree + `npm install` + the substrate
bootstrap script run — every step walked and re-verified on a fresh
host), then the live gates on the provisioned stack: e2e 46/46 ·
rls_smoke 13/13 as `ledgersg_app` (the :8001 instance per §12.3) ·
mobile-nav 17/17 + the translate probe PASS (the forty-eighth settlement)
· `make lint-mechanical` green (the closed ruff classes at 0 across the
whole tree) · `make lint-scripts` green (P59: the closed classes over the repo's
scripts/ tree; P61: the set grows to E501+S110+SIM105+F541 — the
scripts register is 0 AND gated; the wrap scripts carry file-level
`# ruff: noqa: E501`, their long lines ARE the wrap-pair data) ·
ruff E501 0 across the whole tree (P59 production 37 + P60 tests 76 +
P61 scripts 27) · the no-backend e2e subset 15
passed / 38 skipped (P59: the mobile-nav contract now gates every push)
· build:server + the prod-CSP smoke 5/5 · the credit-note
InvoiceNow contract live-verified (the real demo credit note queues
200/QUEUED with a pollable transmission log). The prior revision
(session 72 / P37) re-verified the guide against the then-current
codebase on the standing environment. The prior
revision (session 66 / P34 — the re-verification, unchanged in
substance
(2026-11-28, session 64 / P33) **provisioned from scratch through this
guide's own steps §1–§9** (the sandbox recycle had wiped the
environment: fresh rootless PG 17 via §3's script, the ledgersg role +
both databases + the schema load, fresh Redis 8 per §5, the venv per
§6, the §7 suite green 1047P/0F/5S (+11 the currency-truth gates), the
§9 web tree + the bootstrap script run — every step walked and
re-verified; rootless PG 17 + Redis per §3/§5 — the
cluster RECOVERED this session after the sandbox recycle damaged the
data directory's empty structural subdirectories; the databases, all
schemas and the three roles survived intact, backend
1036P/0F/5S (+2 — the P32 conftest fixture-resolution gates), the
closed ruff classes at 0 across the WHOLE tree (the P30 production
closure + the P31 B904/tests-tree extension + the P32 dead-code/shadow/
suppress set — `make lint-mechanical` / the CI step),
vitest 726/726
(85 files, on vitest 4.1.12 — the P23 advisory closure; the P28
dependency closure: npm audit 0 across dev+prod), typecheck 0 errors,
whole-tree eslint 0 errors / 0 warnings, build:server green, the
production-CSP smoke 5/5, live e2e 46P/0F/0S (46 specs), the runtime-role
smoke 13/13 as `ledgersg_app`, the mobile-nav probe 17/17 — the
thirty-third consecutive settlement, P32 (the dedicated `translate`
probe re-PASS: 7 mid-flight samples); the session-62 headline: the
dead-code & shadow-fragility closure + the tests-tree residual (the
F811 fixture class closed architecturally via the integration conftest
placement — see `docs/REMEDIATION_2026-11-28_P32_REPORT.md`) +
the tests-tree mechanical extension (221 findings closed) + the unified
closed-class ratchet; the session-57 headline: the ruff
mechanical closure (650 production findings closed — the mechanical
classes pinned at 0 by `make lint-mechanical` + the CI step; `ruff
check --fix` now SAFE) + the fourth-surface walk completion (the
reconcile/unreconcile responses JOIN bank_account — byte-identical
payloads — see `docs/REMEDIATION_2026-11-28_P30_REPORT.md`); the
session-55
headline: the SQL-level push-down (the four service-driven lists —
contacts, documents, payments, bank transactions — now fetch only the
requested page via SQL LIMIT/OFFSET and count via SQL COUNT(*), the
envelope byte-identical — see `docs/REMEDIATION_2026-11-28_P28_REPORT.md`); the
session-52 headline: the pagination state-machine truth (the debounce
race + the org-switch and filter-change offset resets on every list
surface — see `docs/REMEDIATION_2026-11-28_P27_REPORT.md`); the
session-50 headline: the frontend pagination wiring (every list surface
— invoices, contacts, payments, bank-transactions, quotes — pages
server-side at size 20 through the shared control) + the Peppol
transmission-log pagination contract (the last unbounded backend
list — see `docs/REMEDIATION_2026-11-28_P26_REPORT.md`) —
carrying the P17 concurrency truth forward (double-reversal / double-void /
double-reconcile refused under row locks; the 400-contract sweep; the Celery
tenant context; the `/admin/` gate; the `STORAGES` manifest migration) and
adding the P18 batch: the statutory-record locks on generate/review F5, the
unallocate/unreconcile/convert/credit-cap row locks, the header/archived
account posting gate, the remaining three Peppol task bodies under the RLS
tenant context, the on-commit dispatch coverage, the §15c completion
(admin opt-in tables) — on schema **v1.2.2** (v1.2.1 + django_session +
django_admin_log for the ENABLE_ADMIN opt-in; the API itself never touches
them).

Verified truths this guide is built on: the schema file
`apps/backend/database_schema.sql` (v1.2.2) CREATEs ROLEs inside DO blocks
so the loader must connect as a SUPERUSER; the backend suite requires
`--reuse-db --no-migrations` against a pre-initialised `test_ledgersg_dev`;
Redis on `:6379` is a hard prerequisite even for dev (the tenant middleware
membership cache); the web app reads exactly `NEXT_PUBLIC_API_URL` and
`NEXT_OUTPUT_MODE` (P2/B-4 audit; `BACKEND_URL` is reserved — P7/F-13);
money is `NUMERIC(19,4)` (§16 of the schema carries the in-place widening
migration for databases created on ≤ v1.0.2).

