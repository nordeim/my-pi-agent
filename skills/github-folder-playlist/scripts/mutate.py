#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply the skill's eleven mutation cases by exact source-byte match.

Closes the v2.2 audit's silent no-op hole (P1): the break-safe-guard mutation
expressed in prose ("replace indexOf('\\') with indexOf('')") collapses to the
same string on both sides once rendered, so a hand-applied mutation replaced
nothing and "passed". This harness expresses every target as exact page bytes
and exits non-zero when a target is absent or ambiguous — a mutation can
never silently no-op.

Usage:
  python3 scripts/mutate.py --page player.html --out mutant.html --case rename-row
      [--inventory player.html.inventory.json]
  python3 scripts/mutate.py --page player.html --inventory player.html.inventory.json --all

--inventory runs scripts/verify.py against the mutated page and requires the
case's named check to FAIL (inclusion semantics per evals.json: the named
check must be among the failures; others may trip as well).

Targets are byte-exact against the shipped template; a template edit must
update them — the harness fails loudly instead of silently skipping. Note
break-safe-guard's target contains TWO backslash characters between the
quotes (the exact bytes of the v2.1.1 transcription defect).

Exit 0 = applied (and the named check failed when verification ran) |
1 = a named check did not fail (verification hole) |
2 = target not found / not unique / usage error. Standard library only.
"""
import argparse, json, re, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

# id -> (find bytes, replacement bytes, named check). find=None for
# rename-row: its target is derived from the page's first data-name value.
CASES = [
    ("rename-row", None, None, "25"),
    ("sink-direct", "'use strict';\n(function(){",
     "'use strict';document.body.innerHTML='';(function(){", "08"),
    ("sink-compound", "'use strict';\n(function(){",
     "'use strict';document.body.innerHTML+='';(function(){", "08"),
    ("script-edit", "})();\n</script>", "})();window.__mut=1;\n</script>", "11"),
    ("drop-playsinline", ' controls playsinline preload="metadata"',
     ' controls preload="metadata"', "19"),
    ("drop-sync-sort", "res.ok.sort(function(x,y){return cmp(x.name,y.name);});",
     "", "26"),
    ("break-safe-guard", r"n.indexOf('\\')<0", r"n.indexOf('')<0", "15"),
    ("drop-sync-cap",
     " if(d.length>=1000){dead=true;throw new Error('listing hit the Contents API 1,000-entry cap"
     " - rebuild required');}\n", "", "31"),
    ("drop-sentinel",
     '<script id="integrity">\n\'use strict\';\n'
     'window.__gfp||function(){var s=document.getElementById(\'status\');if(s)'
     '{s.className=\'warn\';s.textContent=\'Script failed integrity - the saved copy may '
     'be corrupted in transit; rebuild or re-copy it.\';}}();\n</script>\n',
     "", "32"),
    # v2.5.0 audit F3: the encoding-parity gotcha becomes a gated mutation —
    # swapping encodeURIComponent for encodeURI in row() is exactly the baked-
    # vs-synced URL divergence the parity exists to prevent (names with spaces
    # still encode, but ?&=#@ and friends stop being escaped).
    ("break-encoding-parity", "a.href=(f.lfs?C.media:C.raw)+encodeURIComponent(f.name);",
     "a.href=(f.lfs?C.media:C.raw)+encodeURI(f.name);", "23"),
    # v2.5.0 audit F4: an artifact that no longer self-identifies its builder
    # (the versioned generator comment) must fail verification.
    ("strip-generator", "<!-- built with github-folder-playlist 2.6.0 -->\n",
     "", "34"),
]
BY_ID = {c[0]: c for c in CASES}   # id -> (find, replacement, named check)


def apply_case(cid, html):
    """Return (mutated_html or None, named_check, occurrence_count)."""
    _, find, repl, check = BY_ID[cid]
    if cid == "rename-row":
        m = re.search(r'data-name="([^"]+)"', html)
        if not m:
            return None, check, 0
        find = 'data-name="%s"' % m.group(1)
        repl = 'data-name="%s.mut"' % m.group(1)
    n = html.count(find)
    if n != 1:
        return None, check, n
    return html.replace(find, repl), check, 1


def run_verify(page_path, sidecar):
    """Run verify.py on the mutant; return (exit, sorted failed check ids)."""
    r = subprocess.run([sys.executable, str(SCRIPTS / "verify.py"),
                        str(page_path), str(sidecar)], capture_output=True, text=True)
    checks = {}
    try:
        checks = json.loads(r.stdout[:r.stdout.rfind("}") + 1])
    except ValueError:
        pass
    return r.returncode, sorted(k.split()[0] for k, v in checks.items() if not v)


def main():
    ap = argparse.ArgumentParser(description="Apply mutation cases by exact source-byte match.")
    ap.add_argument("--page", required=True, help="the pristine built page")
    ap.add_argument("--out", help="output file for a single case")
    ap.add_argument("--case", choices=[c[0] for c in CASES])
    ap.add_argument("--inventory", help="sidecar (or inventory) to verify the mutant against")
    ap.add_argument("--all", dest="run_all", action="store_true",
                    help="run all eleven cases and verify each (requires --inventory)")
    a = ap.parse_args()
    if (a.run_all and (a.case or a.out)) or (not a.run_all and not (a.case and a.out)):
        print("ERROR: give either --all, or --case NAME --out FILE", file=sys.stderr)
        return 2
    page = Path(a.page)
    if not page.exists():
        print("ERROR: page not found: %s" % page, file=sys.stderr)
        return 2
    html = page.read_text(encoding="utf-8")

    if a.run_all:
        if not a.inventory:
            print("ERROR: --all requires --inventory — verification is the point", file=sys.stderr)
            return 2
        if not Path(a.inventory).exists():
            print("ERROR: inventory not found: %s" % a.inventory, file=sys.stderr)
            return 2
        refused, holes = [], []
        with tempfile.TemporaryDirectory() as td:
            for i, cid in enumerate([c[0] for c in CASES], 1):
                mutated, check, n = apply_case(cid, html)
                if mutated is None:
                    print("M%d %-17s REFUSED: target bytes found %d time(s) — not unique/absent"
                          % (i, cid, n))
                    refused.append(cid)
                    continue
                p = Path(td) / ("mutant_%s.html" % cid)
                p.write_text(mutated, encoding="utf-8")
                rc, failed = run_verify(p, a.inventory)
                hit = check in failed
                print("M%d %-17s applied (1 replacement) -> verify exit %d FAILED %s"
                      " — named check %s %s" % (i, cid, rc, ",".join(failed) or "NONE",
                                               check, "TRIPPED" if hit else "NOT TRIPPED"))
                if not hit:
                    holes.append(cid)
        print("RESULT: %d/%d applied, %d/%d named checks tripped%s"
              % (len(CASES) - len(refused), len(CASES),
                 len(CASES) - len(holes + refused), len(CASES),
                 "" if not (refused or holes) else " — %s" % ", ".join(refused + holes)))
        if refused:
            return 2          # harness/lockstep breakage: a target is gone
        if holes:
            return 1          # applied but the verifier did not catch it
        return 0

    mutated, check, n = apply_case(a.case, html)
    if mutated is None:
        print("ERROR: %s target found %d time(s) — refusing a silent no-op"
              % (a.case, n), file=sys.stderr)
        return 2
    Path(a.out).write_text(mutated, encoding="utf-8")
    print("applied %s (1 replacement) -> %s" % (a.case, a.out))
    if not a.inventory:
        return 0
    rc, failed = run_verify(a.out, a.inventory)
    hit = check in failed
    print("verify exit %d FAILED %s — named check %s %s"
          % (rc, ",".join(failed) or "NONE", check, "TRIPPED" if hit else "NOT TRIPPED"))
    return 0 if hit else 1


if __name__ == "__main__":
    sys.exit(main())
