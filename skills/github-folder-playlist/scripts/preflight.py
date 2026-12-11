#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Optional build-time network pre-flight for one or more media URLs.

The Python sibling of the page's JS "Test playback" probe (v2.2 audit S6):
it executes the automatable half of the manual browser matrix — response
headers, a bounded Range request and a container sniff — and emits JSON
evidence, converting "deferred" matrix rows into executed ones in agent
contexts with egress. Build-time tooling only: the generated page itself
stays zero-dependency.

Usage:
  python3 scripts/preflight.py URL [URL ...] [--bytes N]

Each URL gets: HTTP status, the four playback-relevant headers, whether the
host honoured Range (206) or ignored it (200 — the read stays bounded either
way, mirroring probe_lfs), the sniffed container (lfs/html/mp4/webm/audio/
unknown — same signatures as the template's kind()) and human notes.
Exit 0 = every URL probed | 1 = at least one probe failed | 2 = usage error.
Standard library only; sends no credentials.
"""
import argparse, json, sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

LFS_SIG = "version https://git-lfs.github.com/spec/v1"

NOTES = {
    "lfs": "Git LFS pointer, not media — the row must use the media host URL.",
    "html": "Got HTML, not media — file missing or wrong ref/branch.",
    "mp4": "MP4 container reachable. If playback fails, the codec is unsupported "
           "on the target device (ffprobe / the browser matrix settles it).",
    "webm": "WebM container reachable. If playback fails, the codec is unsupported "
            "on the target device.",
    "audio": "Audio container reachable.",
    "unknown": "Reachable but unrecognised container — codec may be unsupported.",
}


def kind(b):
    """Container sniff, lockstep with the template's kind()."""
    s = b[:64].decode("latin-1")
    if s.startswith(LFS_SIG):
        return "lfs"
    if s.lstrip()[:1] == "<":
        return "html"
    if s[4:8] == "ftyp":
        return "mp4"
    if b[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if s[:3] == "ID3" or s[:4] in ("OggS", "RIFF", "fLaC"):
        return "audio"
    return "unknown"


def probe(url, n):
    req = Request(url, headers={"Range": "bytes=0-%d" % (n - 1),
                                "User-Agent": "playlist-preflight"})
    try:
        with urlopen(req, timeout=15) as r:
            body = r.read(n)   # bounded even when the host ignores Range (200)
            rec = {"url": url, "status": r.status, "bytes_read": len(body),
                   "range_honoured": r.status == 206,
                   "content_type": r.headers.get("Content-Type", ""),
                   "content_disposition": r.headers.get("Content-Disposition", ""),
                   "accept_ranges": r.headers.get("Accept-Ranges", ""),
                   "x_content_type_options": r.headers.get("X-Content-Type-Options", ""),
                   "container": kind(body)}
    except HTTPError as exc:
        return {"url": url, "error": "HTTP %d" % exc.code,
                "hint": "genuine HTTP failure — file missing, wrong ref/branch, "
                        "or wrong path. This is not a deferrable check."}
    except (URLError, OSError) as exc:
        return {"url": url, "error": str(exc),
                "hint": "host unreachable from THIS environment — split egress "
                        "is normal: defer only this host's header/Range/container "
                        "checks (run them in a browser via the page's Test "
                        "playback button, or the pre-flight commands); the built "
                        "page itself remains valid."}
    notes = [NOTES[rec["container"]]]
    if "attachment" in rec["content_disposition"].lower():
        notes.append("Content-Disposition: attachment — top-level link clicks download; "
                     "in-page <video> is unaffected (media elements sniff the container).")
    if rec["range_honoured"]:
        notes.append("Range honoured (206) — seeking works.")
    else:
        notes.append("Host ignored Range (status %s) — the JS probe falls back to one "
                     "bounded chunk; seeking may be unavailable." % rec["status"])
    rec["notes"] = notes
    return rec


def main():
    ap = argparse.ArgumentParser(description="Bounded network pre-flight for media URLs.")
    ap.add_argument("urls", nargs="+", metavar="URL")
    ap.add_argument("--bytes", type=int, default=1024,
                    help="bounded read size (default 1024; the read never exceeds it)")
    a = ap.parse_args()
    if a.bytes < 16:
        print("ERROR: --bytes must be >= 16 (container sniff needs the header)", file=sys.stderr)
        return 2
    results = [probe(u, a.bytes) for u in a.urls]
    print(json.dumps(results, indent=1))
    failed = [r["url"] for r in results if "error" in r]
    if failed:
        print("PREFLIGHT: %d/%d probe(s) failed: %s" % (len(failed), len(results),
              ", ".join(failed)), file=sys.stderr)
        print("Split-egress guidance (SKILL.md Phase 1): name the unreachable "
              "host, defer ONLY its header/Range/container checks — never the "
              "whole verification — and hand those rows to the browser matrix. "
              "A build whose other gates passed remains valid.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
