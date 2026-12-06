#!/usr/bin/env python3
"""One-command gate chain for github-folder-playlist:
fetch -> build -> verify -> mutations -> offline LFS fixture.

Closes the v2.2 audit's P2 ("workflow checklist assumes Python
unconditionally"; an agent under tool-failure pressure skipped the real
verifier and hand-assembled the page). The orchestrator makes skipping a
gate mechanically impossible: every stage runs the skill's own pinned
scripts and the chain stops at the first failure, printing the failing
stage's full output.

Usage:
  python scripts/run_pipeline.py --repo OWNER/REPO --ref main --path media/clips
      [--out player.html] [--title T] [--date YYYY-MM-DD]
      [--inventory existing.json] [--token-env NAME] [--skip-mutations]

--inventory reuses an existing Contents/Trees listing instead of fetching
(the split-egress case: enumerate out-of-band, then let this run every gate).
--token-env is passed through to fetch_inventory.py (runtime-only token env
name; never written anywhere). --skip-mutations is the one disclosed CI
opt-out of the mutation gate (v2.3.1 audit): the skip is printed loudly,
never silent — local validation runs should keep the gate. Artifacts land
next to --out: the page, its resolved sidecar and inventory.json.

Exit 0 = every gate green | 1 = a gate failed (stage output printed) |
2 = usage/setup error. Standard library only.
"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # skill root
SCRIPTS = ROOT / "scripts"


def stage(num, total, name, cmd, cwd=None):
    print("[%d/%d] %-9s %s" % (num, total, name, " ".join(str(c) for c in cmd)))
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=cwd)
    if r.stdout:
        print(r.stdout.rstrip())
    if r.returncode != 0:
        if r.stderr:
            print(r.stderr.rstrip(), file=sys.stderr)
        print("PIPELINE FAILED at stage %d (%s): exit %d" % (num, name, r.returncode),
              file=sys.stderr)
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description="Run every github-folder-playlist gate in order.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--path", default="")
    ap.add_argument("--out", default="player.html")
    ap.add_argument("--title")
    ap.add_argument("--date")
    ap.add_argument("--inventory", help="reuse this listing instead of fetching")
    ap.add_argument("--token-env", metavar="NAME",
                    help="runtime-only token environment variable name, passed "
                         "through to fetch_inventory.py (e.g. GITHUB_TOKEN in CI)")
    ap.add_argument("--skip-mutations", action="store_true",
                    help="disclosed opt-out of the mutation gate (CI-only; the "
                         "skip is printed loudly, never silent)")
    a = ap.parse_args()
    out = Path(a.out)
    if str(out.parent) not in ("", "."):
        out.parent.mkdir(parents=True, exist_ok=True)
    side = Path(str(out) + ".inventory.json")
    inv = Path(a.inventory) if a.inventory else out.parent / "inventory.json"
    if a.inventory and not inv.exists():
        print("ERROR: --inventory not found: %s" % inv, file=sys.stderr)
        return 2
    total = 5

    if a.inventory:
        print("[1/%d] fetch    SKIPPED (--inventory %s)" % (total, inv))
    else:
        cmd = [sys.executable, SCRIPTS / "fetch_inventory.py", "--repo", a.repo,
               "--ref", a.ref, "--path", a.path, "--out", inv]
        if a.token_env:
            cmd += ["--token-env", a.token_env]
        if not stage(1, total, "fetch", cmd):
            return 1

    cmd = [sys.executable, SCRIPTS / "build_player.py", inv, "--repo", a.repo,
           "--ref", a.ref, "--path", a.path,
           "--template", ROOT / "assets" / "player-template.html",
           "--out", out, "--lfs-check"]
    if a.title:
        cmd += ["--title", a.title]
    if a.date:
        cmd += ["--date", a.date]
    if not stage(2, total, "build", cmd):
        return 1

    if not stage(3, total, "verify", [sys.executable, SCRIPTS / "verify.py", out, side]):
        return 1
    if a.skip_mutations:
        print("[4/%d] mutations SKIPPED (--skip-mutations — disclosed validation "
              "hole for CI; local validation should keep this gate)" % total)
    elif not stage(4, total, "mutations",
                   [sys.executable, SCRIPTS / "mutate.py",
                    "--page", out, "--inventory", side, "--all"]):
        return 1
    with tempfile.TemporaryDirectory() as td:   # fixture scratch stays out of the tree
        if not stage(5, total, "fixture",
                    [sys.executable, SCRIPTS / "fixtures" / "run_lfs_regression.py"],
                    cwd=td):
            return 1
    print("PIPELINE OK: all gates green%s -> %s (+ %s)"
          % (" (mutations SKIPPED by --skip-mutations — disclosed)"
             if a.skip_mutations else "", out, side))
    return 0


if __name__ == "__main__":
    sys.exit(main())
