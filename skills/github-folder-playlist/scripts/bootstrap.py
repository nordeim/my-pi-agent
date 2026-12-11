#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch the skill tree byte-exact from a pinned ref — the scripted Phase 0.

Operationalizes SKILL.md §8 "Fetch integrity" (v2.3.1 audit F1) the way
run_pipeline.py operationalizes §4: the toolchain fetch stops being prose
and becomes an exit-coded gate. Manifest-first — checksums.sha256 IS the
covered-file list. Resumable — a file whose local sha256 already matches the
remote manifest is never re-fetched, so a wiped or half-crashed tree heals
in place on re-run (an agent under a flaky channel fetches only SKILL.md and
this script by hand, then runs this for the rest). Raw-first — raw fetches
cost 0 API requests; the Contents API (base64 body + git blob-SHA
cross-check) is the sanctioned fallback for split-egress environments where
raw is blocked or resetting; --prefer-api inverts the order. Per-request
timeouts are bounded, and a final pass re-hashes every covered file.

Usage:
  python3 scripts/bootstrap.py --repo OWNER/REPO --ref COMMIT_SHA_OR_BRANCH
      [--skill-path skills/github-folder-playlist] [--dest DIR] [--token-env NAME]
      [--timeout SECONDS] [--prefer-api] [--force]

--ref accepts a commit SHA (pin it: caching layers can serve stale refs) or a
branch/tag name — a loud warning is printed whenever --ref is not a 40-hex
commit SHA (the stale-mirror risk the skill documents). --dest defaults to
this script's own skill root, so the usual invocation verifies and heals the
tree you are standing in — including
bootstrap.py itself, which the manifest covers like every other file; point
--dest at an empty directory to land a fresh copy. --prefer-api goes straight
to the Contents API; it spends 1 API request per file (~14 for this skill)
of the 60/hour anonymous per-IP budget, while the raw route spends 0 — see
the route-budget note in SKILL.md §8. Standard library only; sends no
credentials unless --token-env names a runtime environment variable (sent as
an Authorization header, never written anywhere).

Exit 0 = every manifest-covered file present and sha256-verified |
1 = a file failed both routes, or a final verification mismatched |
2 = usage or manifest error. Never "repair" a mismatched file by hand —
re-run bootstrap.py or re-clone the repo at the pinned ref.
"""
import sys

# v2.5.0 audit F1: `python` may be Python 2 on PATH (2.7 dies on this file's
# em-dashes with an opaque "SyntaxError: Non-ASCII character" before any
# guard could run). The coding declaration above plus this ASCII-only guard
# (placed before the imports, and the file kept Python-2-parseable) makes
# that failure legible instead; every documented invocation uses python3.
if sys.version_info < (3, 8):
    sys.stderr.write("ERROR: bootstrap.py requires Python 3.8+ (this interpreter"
                     " is %d.%d.%d). Re-run with: python3 scripts/bootstrap.py"
                     " --repo OWNER/REPO --ref REF\n" % sys.version_info[:3])
    sys.exit(1)

import argparse, base64, hashlib, json, os, re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

RAW = "https://raw.githubusercontent.com/"
API = "https://api.github.com/repos/"
UA = {"User-Agent": "playlist-bootstrap"}


def seg(p):
    """Percent-encode every path segment, preserving the '/' separators."""
    return "/".join(quote(x, safe="") for x in p.split("/") if x)


def safe_rel(p):
    """A manifest line is untrusted data: nested-or-flat relative path only."""
    if not p or p.startswith("/") or "\\" in p or "\x00" in p:
        return False
    return all(x not in ("", ".", "..") for x in p.split("/"))


def parse_manifest(data):
    """checksums.sha256 bytes -> {relative path: sha256 hex}."""
    out = {}
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or len(parts[0]) != 64 or any(
                c not in "0123456789abcdef" for c in parts[0].lower()):
            raise ValueError("bad manifest line: %r" % line[:60])
        path = parts[1].strip()
        if path.startswith("*"):            # sha256sum binary-mode marker
            path = path[1:].strip()
        if not safe_rel(path):
            raise ValueError("unsafe manifest path: %r" % path[:60])
        out[path] = parts[0].lower()
    if not out:
        raise ValueError("empty manifest")
    return out


def http(url, timeout, headers=None):
    req = Request(url, headers=dict(UA, **(headers or {})))
    with urlopen(req, timeout=timeout) as r:
        return r.read()


def blob_sha(data):
    """Git blob SHA-1 of exact content — the Contents-API cross-check."""
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


class Router:
    """raw -> Contents-API fetcher with per-route error capture."""

    def __init__(self, repo, ref, skill_path, timeout, token, prefer_api):
        self.repo, self.ref, self.skill_path = repo, ref, skill_path
        self.timeout, self.token, self.prefer_api = timeout, token, prefer_api
        self.api_requests = 0

    def _raw(self, path):
        url = "%s%s/%s/%s/%s" % (RAW, seg(self.repo), seg(self.ref),
                                 seg(self.skill_path), seg(path))
        return http(url, self.timeout)

    def _api(self, path):
        url = "%s%s/contents/%s?ref=%s" % (
            API, seg(self.repo), seg(self.skill_path + "/" + path),
            quote(self.ref, safe="/"))
        headers = {"Accept": "application/vnd.github+json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        self.api_requests += 1
        data = json.loads(http(url, self.timeout, headers).decode("utf-8"))
        if (not isinstance(data, dict) or data.get("encoding") != "base64"
                or "content" not in data):
            raise ValueError("API returned no base64 content: %s"
                             % str(data.get("message", data))[:100])
        content = base64.b64decode("".join(data["content"].split()))
        if data.get("sha") and data["sha"] != blob_sha(content):
            raise ValueError("git blob-SHA mismatch for %s" % path)
        if data.get("size") is not None and data["size"] != len(content):
            raise ValueError("size mismatch for %s" % path)
        return content

    def fetch(self, path):
        """Return (bytes, route). Tries raw then API (or the reverse order)."""
        routes = ("api", "raw") if self.prefer_api else ("raw", "api")
        errors = []
        for route in routes:
            try:
                return getattr(self, "_" + route)(path), route
            except Exception as exc:      # capture per-route error, try the next
                errors.append("%s: %s" % (route, exc))
        raise RuntimeError("both routes failed for %s [%s]"
                           % (path, "; ".join(str(e) for e in errors)))


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(
        description="Fetch + verify the skill tree byte-exact (the Phase 0 gate).")
    ap.add_argument("--repo", required=True, help="OWNER/REPO hosting the skill")
    ap.add_argument("--ref", required=True, help="commit SHA (pin it) or branch/tag")
    ap.add_argument("--skill-path", default="skills/github-folder-playlist")
    ap.add_argument("--dest", help="destination skill root (default: this "
                                   "script's own skill root — heal in place)")
    ap.add_argument("--token-env", metavar="NAME",
                    help="read a GitHub API token from this environment "
                         "variable at runtime only (Authorization header, "
                         "never written anywhere)")
    ap.add_argument("--timeout", type=int, default=20,
                    help="per-request timeout in seconds (default 20)")
    ap.add_argument("--prefer-api", action="store_true",
                    help="Contents API first (raw blocked/reset egress); "
                         "spends 1 API request per file")
    ap.add_argument("--force", action="store_true",
                    help="re-fetch even files whose local sha256 already "
                         "matches the manifest")
    a = ap.parse_args()
    dest = Path(a.dest).resolve() if a.dest else Path(__file__).resolve().parent.parent
    token = None
    if a.token_env:
        token = os.environ.get(a.token_env)
        if not token:
            sys.stderr.write("ERROR: --token-env %s is unset or empty\n" % a.token_env)
            return 2
    router = Router(a.repo, a.ref, a.skill_path, a.timeout, token, a.prefer_api)

    # v2.4.0 audit L3: an unpinned ref can be served stale by caching layers —
    # warn loudly instead of refusing, so CI workflows tracking a branch still run.
    if not re.fullmatch(r"[0-9a-fA-F]{40}", a.ref):
        sys.stderr.write("WARNING: --ref %r is not a 40-hex commit SHA. Branch/tag"
                         " refs can be served stale by caching layers; pin the exact"
                         " commit SHA for byte-reproducible fetches.\n" % a.ref)

    # Phase A: the manifest itself (raw -> API fallback), then parse it.
    try:
        raw_manifest, _ = router.fetch("checksums.sha256")
        manifest = parse_manifest(raw_manifest)
    except Exception as exc:
        sys.stderr.write("ERROR: cannot fetch/parse checksums.sha256 at %s@%s: %s\n"
                         % (a.repo, a.ref, exc))
        return 1

    # Phase B: per covered file — cached (already verifies) or fetched.
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "checksums.sha256").write_bytes(raw_manifest)   # byte-exact refresh
    cached = fetched = 0
    failures = []
    files = sorted(manifest)
    for i, path in enumerate(files, 1):
        local = dest / path
        if not a.force:
            try:
                if local.is_file() and sha256_file(local) == manifest[path]:
                    print("[%d/%d] %-30s cached (sha256 verified)" % (i, len(files), path))
                    cached += 1
                    continue
            except OSError:
                pass                    # unreadable -> fall through and fetch
        try:
            data, route = router.fetch(path)
            got = hashlib.sha256(data).hexdigest()
            if got != manifest[path]:
                raise ValueError("fetched bytes fail the manifest (sha256 "
                                 "%s != %s)" % (got[:12], manifest[path][:12]))
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(data)
            print("[%d/%d] %-30s fetched via %s (sha256 + manifest verified)"
                  % (i, len(files), path, route))
            fetched += 1
        except Exception as exc:
            sys.stderr.write("      ERROR %s: %s\n" % (path, exc))
            failures.append(path)

    # Phase C: final gate — re-hash every covered file from disk.
    mismatch = [p for p in files
                if not (dest / p).is_file() or sha256_file(dest / p) != manifest[p]]
    report = {"repo": a.repo, "ref": a.ref, "dest": str(dest),
              "manifest_files": len(files), "cached": cached, "fetched": fetched,
              "api_requests": router.api_requests,
              "failed": failures, "mismatch": mismatch,
              "verified": not failures and not mismatch}
    print(json.dumps(report, indent=1))
    if report["verified"]:
        print("BOOTSTRAP OK: %d/%d files verified against the manifest "
              "(%d cached, %d fetched, %d API request(s) spent — the raw "
              "route spends 0)" % (len(files), len(files), cached, fetched,
                                   router.api_requests))
        return 0
    sys.stderr.write("BOOTSTRAP FAILED: %s\n" % ", ".join(failures + mismatch))
    return 1


if __name__ == "__main__":
    sys.exit(main())
