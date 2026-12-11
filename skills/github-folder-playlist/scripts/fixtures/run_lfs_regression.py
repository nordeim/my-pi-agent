#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic Git LFS + name-encoding regression fixture for github-folder-playlist.

Runs the REAL build_player.probe_lfs()/main() against a local HTTP stand-in for
raw.githubusercontent.com. Only the transport is substituted (URL -> 127.0.0.1);
cfg, sidecar and page hrefs stay canonical, so verify.py runs unmodified.
Since v2.6.0 (v2.5.0 audit F3) it also gates the name-encoding parity: L13
builds a unicode/space/!*'() inventory and asserts the exact percent-encoded
bytes, and L14 drifts the builder's JSSAFE set to prove verify check 33 fails.

Usage:
  python3 scripts/fixtures/run_lfs_regression.py --skill-dir . [--slow] [--json report.json]

Exit 0 = every case behaved as specified | 1 = a case deviated | 2 = setup failure.
Standard library only. No credentials. Refuses any non-fixture URL.
"""
import argparse, contextlib, hashlib, html, importlib.util, io, json, re, socket, struct
import subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

RAW = "https://raw.githubusercontent.com/"
MED = "https://media.githubusercontent.com/media/"
REPO, REF, PATH = "acme/lfs-fixture", "main", "media"
BASE = "%s%s/%s/%s/" % (RAW, REPO, REF, PATH)
MBASE = "%s%s/%s/%s/" % (MED, REPO, REF, PATH)
FIX, REFUSED = {}, []


def pointer(label, real_size):
    """Exact Git LFS pointer text: 125 + len(str(real_size)) bytes."""
    oid = hashlib.sha256(label.encode("utf-8")).hexdigest()
    return ("version https://git-lfs.github.com/spec/v1\n"
            "oid sha256:%s\n"
            "size %d\n" % (oid, real_size)).encode("ascii")


def mp4_stub(n):
    """n bytes whose offset 4..8 is 'ftyp' so template kind() reports 'mp4'."""
    head = struct.pack(">I", 32) + b"ftypisom" + struct.pack(">I", 512) + b"isomiso2avc1mp41"
    return head + b"\x00" * max(0, n - len(head))


def build_fixtures():
    """name -> (logical blob, wire body, mode). The logical blob is what the API
    reports (size + sha); the wire body is what the stand-in host serves and
    differs only for 'full', which pads the pointer to 2 MiB to prove the probe's
    read stays bounded even when Range is ignored."""
    def ent(blob, mode, wire=None):
        return (blob, blob if wire is None else wire, mode)
    return {
        "1080.av1.mp4": ent(pointer("1080.av1.mp4", 8428440), "range"),
        "1080.av10.mp4": ent(pointer("1080.av10.mp4", 29496177), "range"),
        "1080.av2.mp4": ent(mp4_stub(4096), "range"),
        "720.av3.mp4": ent(mp4_stub(512), "range"),
        "720.av4.mp4": ent(pointer("720.av4.mp4", 5000000), "404"),
        "720.av5.mp4": ent(pointer("720.av5.mp4", 5000000), "reset"),
        "720.av6.mp4": ent(pointer("720.av6.mp4", 5000000), "full",
                           pointer("720.av6.mp4", 5000000) + b"\x00" * (2 * 1048576)),
        "720.av7.mp4": ent(mp4_stub(1023), "range"),
        "720.av8.mp4": ent(mp4_stub(1024), "range"),
        "720.av9.mp4": ent(pointer("720.av9.mp4", 5000000), "hang"),
        "README.md": ent(b"# fixture\n" + b"x" * 32, "range"),
        # v2.5.0 audit F3: the encoding-parity names (all >= 1 KB real media —
        # no LFS suspects, so L13 never touches the network).
        "space file (1).mp4": ent(mp4_stub(2048), "range"),
        "torture !*'()@&=#?.mp4": ent(mp4_stub(2048), "range"),
        "Ünïcødé 中文.mp4": ent(mp4_stub(2048), "range"),
    }


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        # percent-decoded: probes arrive with quote(safe="!*'()")-encoded paths
        name = unquote(self.path.lstrip("/").split("?")[0])
        entry = FIX.get(name)
        if entry is None:
            self.send_error(404)
            return
        body, _, mode = entry
        if mode == "reset":
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.connection.close()
            return
        if mode == "hang":
            time.sleep(12)                      # exceeds probe_lfs timeout=10
        if mode == "404":
            self.send_error(404)
            return
        m = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range", "") or "")
        if mode == "range" and m:
            start = int(m.group(1))
            end = min(int(m.group(2)) if m.group(2) else len(body) - 1, len(body) - 1)
            chunk = body[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, len(body)))
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)
            return
        self.send_response(200)                 # 'full': Range deliberately ignored
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass                                # client cancelled after one bounded read


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def load_builder(path):
    spec = importlib.util.spec_from_file_location("bp_%d" % int(time.time() * 1e6), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def install_shim(mod, port):
    real = mod.urlopen

    def shim(req, *a, **kw):
        url = getattr(req, "full_url", req)
        for pref in (BASE, MBASE):
            if url.startswith(pref):
                local = "http://127.0.0.1:%d/%s" % (port, url[len(pref):])
                new = mod.Request(local, headers=dict(req.header_items()), method=req.get_method())
                return real(new, *a, **kw)
        REFUSED.append(url)
        raise AssertionError("fixture refusing non-fixture URL: " + url)

    mod.urlopen = shim


def run_build(skill, names, flags, out, port):
    inv = [{"name": n, "path": PATH + "/" + n, "size": len(FIX[n][0]),   # logical blob
            "sha": hashlib.sha1(FIX[n][0]).hexdigest(), "type": "file"} for n in names]
    Path("lfs_inv.json").write_text(json.dumps(inv), encoding="utf-8")
    mod = load_builder(skill / "scripts" / "build_player.py")
    install_shim(mod, port)
    argv = ["build_player.py", "lfs_inv.json", "--repo", REPO, "--ref", REF, "--path", PATH,
            "--template", str(skill / "assets" / "player-template.html"),
            "--out", out, "--date", "2026-12-05"] + flags
    old, so, se = sys.argv, io.StringIO(), io.StringIO()
    sys.argv = argv
    t0 = time.time()
    try:
        with contextlib.redirect_stdout(so), contextlib.redirect_stderr(se):
            code = mod.main()
    finally:
        sys.argv = old
    rep = {}
    try:
        rep = json.loads(so.getvalue())
    except ValueError:
        pass
    return code, rep, se.getvalue(), time.time() - t0


def run_verify(skill, page, inv, extra=()):
    r = subprocess.run([sys.executable, str(skill / "scripts" / "verify.py"), page, inv, *extra],
                       capture_output=True, text=True)
    out = r.stdout
    checks = {}
    try:
        checks = json.loads(out[:out.rfind("}") + 1])
    except ValueError:
        pass
    failed = sorted(k.split()[0] for k, v in checks.items() if not v)
    return r.returncode, failed


def rows(page):
    html_ = Path(page).read_text(encoding="utf-8")
    out = {}
    # html.unescape: data-name/tag text carries &amp;/&#x27; when a filename
    # contains & or ' (the v2.6.0 encoding-parity names do).
    for name, inner in re.findall(r'<li class="item" data-name="([^"]+)"[^>]*>(.*?)</li>', html_, re.S):
        out[html.unescape(name)] = {"tags": re.findall(r'<span class="tag">([^<]*)</span>', inner),
                                    "cls": (re.search(r'<a class="(\w+)"', inner) or [None, "?"])[1]}
    return out


# want_files: name -> (lfs, host, tags). Tags include the resolution badge the
# builder always emits for 1080./720. names — the builder's own row contract.
CASES = [
    ("L1", ["1080.av1.mp4", "1080.av2.mp4"], ["--lfs-check"], 0, 0, None,
     {"1080.av1.mp4": (True, "media", ["LFS", "1080p"]),
      "1080.av2.mp4": (False, "raw", ["1080p"])}, []),
    ("L2", ["720.av4.mp4"], ["--lfs-check"], 3, 1, ["27"],
     {"720.av4.mp4": (None, "raw", ["LFS?", "720p"])}, ["720.av4.mp4"]),
    ("L3", ["720.av5.mp4"], ["--lfs-check"], 3, 1, ["27"],
     {"720.av5.mp4": (None, "raw", ["LFS?", "720p"])}, ["720.av5.mp4"]),
    ("L4", ["720.av4.mp4"], ["--lfs-check", "--allow-unknown-lfs"], 0, 1, ["27"],
     {"720.av4.mp4": (None, "raw", ["LFS?", "720p"])}, ["720.av4.mp4"]),
    ("L5", ["720.av3.mp4"], ["--lfs-check"], 0, 0, None,
     {"720.av3.mp4": (False, "raw", ["720p"])}, []),
    ("L6", ["1080.av1.mp4"], [], 3, 1, ["27"],
     {"1080.av1.mp4": (None, "raw", ["LFS?", "1080p"])}, ["1080.av1.mp4"]),
    ("L8", ["720.av6.mp4"], ["--lfs-check"], 0, 0, None,
     {"720.av6.mp4": (True, "media", ["LFS", "720p"])}, []),
    ("L9", ["720.av7.mp4", "720.av8.mp4"], ["--lfs-check"], 0, 0, None,
     {"720.av7.mp4": (False, "raw", ["720p"]), "720.av8.mp4": (False, "raw", ["720p"])}, []),
    ("L10", ["1080.av10.mp4", "1080.av2.mp4", "1080.av1.mp4", "README.md"], ["--lfs-check"], 0, 0, None,
     {"1080.av1.mp4": (True, "media", ["LFS", "1080p"]),
      "1080.av2.mp4": (False, "raw", ["1080p"]),
      "1080.av10.mp4": (True, "media", ["LFS", "1080p"]),
      "README.md": (False, "raw", [])}, []),
    # v2.5.0 audit F3: adversarial names — space, !*'()@&=#?, unicode — all
    # real media >= 1 KB (no suspects, no network). Verifies the exact
    # percent-encoded urls/hrefs both in sidecar and page bytes.
    ("L13", ["1080.av1.mp4", "space file (1).mp4", "torture !*'()@&=#?.mp4", "Ünïcødé 中文.mp4"],
     ["--lfs-check"], 0, 0, None,
     {"1080.av1.mp4": (True, "media", ["LFS", "1080p"]),
      "space file (1).mp4": (False, "raw", []),
      "torture !*'()@&=#?.mp4": (False, "raw", []),
      "Ünïcødé 中文.mp4": (False, "raw", [])}, []),
]
XFAIL = {}  # none currently: F15 closed in v2.1.1 — L6 asserts lfs:null + exit 3 + tag LFS?


def main():
    ap = argparse.ArgumentParser(description="Synthetic LFS regression fixture.")
    ap.add_argument("--skill-dir",
                    default=str(Path(__file__).resolve().parents[2]),
                    help="skill root (default: derived from this file's location, so "
                         "bare invocation works from any cwd)")
    ap.add_argument("--slow", action="store_true", help="include the 12 s hang case (L12)")
    ap.add_argument("--json")
    a = ap.parse_args()
    skill = Path(a.skill_dir).resolve()
    for req in ("scripts/build_player.py", "scripts/verify.py", "assets/player-template.html"):
        if not (skill / req).exists():
            print("ERROR: missing " + req, file=sys.stderr)
            return 2
    FIX.update(build_fixtures())
    srv, port = serve()
    cases = list(CASES)
    if a.slow:
        cases.append(("L12", ["720.av9.mp4"], ["--lfs-check"], 3, 1, ["27"],
                      {"720.av9.mp4": (None, "raw", ["LFS?", "720p"])}, ["720.av9.mp4"]))
    results, deviations, gaps = [], [], []
    try:
        for cid, names, flags, want_b, want_v, want_failed, want_files, want_unknown in cases:
            page = "lfs_%s.html" % cid
            b, rep, err, secs = run_build(skill, names, flags, page, port)
            obs = [("build exit", b == want_b, "%s (want %s)" % (b, want_b))]
            if Path(page).exists():
                side = page + ".inventory.json"
                v, failed = run_verify(skill, page, side)
                obs.append(("verify exit", v == want_v, "%s failed=%s" % (v, failed)))
                if want_failed is not None:
                    obs.append(("failed checks", failed == want_failed, str(failed)))
                sc = json.loads(Path(side).read_text(encoding="utf-8"))
                rw = rows(page)
                for n, (wl, wh, wt) in want_files.items():
                    f = next((x for x in sc["files"] if x["name"] == n), {})
                    pref = MBASE if wh == "media" else BASE
                    obs.append(("%s lfs" % n, f.get("lfs") is wl, repr(f.get("lfs"))))
                    obs.append(("%s host" % n, f.get("url", "").startswith(pref), wh))
                    obs.append(("%s tags" % n, rw.get(n, {}).get("tags") == wt, str(rw.get(n, {}).get("tags"))))
                obs.append(("lfs_probe_failed", rep.get("lfs_probe_failed") == want_unknown,
                            str(rep.get("lfs_probe_failed"))))
                if cid == "L10":
                    order = [x["name"] for x in sc["files"]]
                    obs.append(("natural order", order[:3] == ["1080.av1.mp4", "1080.av2.mp4", "1080.av10.mp4"],
                                str(order)))
                    obs.append(("README is ext", rw.get("README.md", {}).get("cls") == "ext", "ext"))
                if cid == "L13":
                    ph = Path(page).read_text(encoding="utf-8")
                    for n in ("space file (1).mp4", "torture !*'()@&=#?.mp4",
                              "Ünïcødé 中文.mp4"):
                        u = BASE + quote(n, safe="!*'()")
                        rec = next((x for x in sc["files"] if x["name"] == n), {})
                        obs.append(("enc url %s" % n[:14], rec.get("url") == u, str(rec.get("url"))))
                        obs.append(("enc href %s" % n[:14], html.escape(u, quote=True) in ph,
                                    html.escape(u, quote=True)))
                if cid in ("L1", "L5", "L8", "L10"):
                    vr, vf = run_verify(skill, page, "lfs_inv.json")
                    obs.append(("raw-inv red", vr == 1, "exit %s failed=%s" % (vr, vf)))
                if cid == "L8":
                    obs.append(("bounded read (<3s)", secs < 3.0, "%.2fs" % secs))
            bad = [o for o in obs if not o[1]]
            tag = "PASS"
            if bad and cid in XFAIL:
                tag, _ = "KNOWN-GAP", gaps.append(cid)
            elif bad:
                tag, _ = "FAIL", deviations.append(cid)
            print("%-4s %-9s %s" % (cid, tag, "; ".join("%s=%s" % (o[0], o[2]) for o in bad) or "all assertions ok"))
            results.append({"id": cid, "status": tag, "build_exit": b,
                            "assertions": [{"check": o[0], "ok": o[1], "observed": o[2]} for o in obs]})
    finally:
        srv.shutdown()
    Path("lfs_inv.json").write_text('{"message":"API rate limit exceeded"}', encoding="utf-8")
    m = load_builder(skill / "scripts" / "build_player.py")
    old = sys.argv
    sys.argv = ["build_player.py", "lfs_inv.json", "--repo", REPO, "--ref", REF, "--path", PATH,
                "--template", str(skill / "assets" / "player-template.html"), "--out", "lfs_L11.html"]
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        code = m.main()
    sys.argv = old
    ok11 = code == 2 and not Path("lfs_L11.html").exists()
    print("L11  %-9s error-object guard exit=%s" % ("PASS" if ok11 else "FAIL", code))
    if not ok11:
        deviations.append("L11")

    # L14 (v2.5.0 audit F3): builder-side encoding drift. If build_player's
    # JSSAFE stops matching verify.enc's "!*'()" set (the quote <->
    # encodeURIComponent parity), checks 03/25 cannot catch it — sidecar urls
    # and page hrefs drift together — but verify check 33 recomputes with
    # verify's OWN enc() and must fail. Patching JSSAFE simulates the drift.
    inv14 = [{"name": n, "path": PATH + "/" + n, "size": len(FIX[n][0]),
              "sha": hashlib.sha1(FIX[n][0]).hexdigest(), "type": "file"}
             for n in ("space file (1).mp4", "torture !*'()@&=#?.mp4")]
    Path("lfs_inv.json").write_text(json.dumps(inv14), encoding="utf-8")
    m14 = load_builder(skill / "scripts" / "build_player.py")
    install_shim(m14, port)
    m14.JSSAFE = ""            # the simulated drift: quote()'s default safe set
    old = sys.argv
    sys.argv = ["build_player.py", "lfs_inv.json", "--repo", REPO, "--ref", REF,
                "--path", PATH, "--template", str(skill / "assets" / "player-template.html"),
                "--out", "lfs_L14.html", "--date", "2026-12-05"]
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        code14 = m14.main()
    sys.argv = old
    if Path("lfs_L14.html").exists():
        v14, failed14 = run_verify(skill, "lfs_L14.html", "lfs_L14.html.inventory.json")
    else:
        v14, failed14 = 2, []
    ok14 = code14 == 0 and v14 == 1 and "33" in failed14
    print("L14  %-9s builder-encoding drift: build exit=%s verify=%s failed=%s"
          % ("PASS" if ok14 else "FAIL", code14, v14, ",".join(failed14) or "NONE"))
    if not ok14:
        deviations.append("L14")
    print("refused non-fixture URLs: %d (must be 0)" % len(REFUSED))
    if REFUSED:
        deviations.append("network-isolation")
    summary = {"cases": results, "deviations": deviations, "known_gaps": gaps,
               "xfail_notes": XFAIL, "refused_urls": REFUSED,
               "deferred": ["browser head() bounded read", "real GitHub LFS host behaviour"]}
    if a.json:
        Path(a.json).write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print("RESULT: %d deviation(s), %d known gap(s)" % (len(deviations), len(gaps)))
    return 1 if deviations else 0


if __name__ == "__main__":
    sys.exit(main())
