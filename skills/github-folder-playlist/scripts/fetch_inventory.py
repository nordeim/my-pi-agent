#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Enumerate a public GitHub folder into inventory.json (Contents API, Trees fallback).

Usage:
  python3 scripts/fetch_inventory.py --repo OWNER/REPO --ref main --path media/clips
      [--out inventory.json] [--trees] [--token-env NAME]

Sends no credentials unless --token-env NAMES an environment variable (a
runtime-only opt-in for CI, e.g. GITHUB_TOKEN); the token is sent as an
Authorization header and never written anywhere. Validates the response shape
before writing: an API error object is never saved as an inventory. The Trees
path walks NON-recursively to the folder, so `truncated` cannot silently drop
entries. Prints a recon summary.
Exit 0 = ok | 2 = network, shape or path failure.
"""
import argparse, json, os, re, sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

API = "https://api.github.com/repos/"
MEDIA = re.compile(r"\.(mp4|webm|ogv|mov|m4v|mp3|m4a|aac|ogg|opus|wav|flac)$", re.I)
# v2.5.0 audit F6: every get() is one API request against the shared 60/hour
# budget; the summary reports the exact spend (run_pipeline.py aggregates it).
API_REQUESTS = 0


def get(url, token=None):
    global API_REQUESTS
    API_REQUESTS += 1
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "playlist-recon"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(url, headers=headers)
    with urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def seg(p):
    return "/".join(quote(x, safe="") for x in p.split("/") if x)


def contents(owner, repo, ref, path, token=None):
    return get(API + "%s/%s/contents/%s?ref=%s"
               % (quote(owner), quote(repo), seg(path), quote(ref, safe="/")), token)


def tree_folder(owner, repo, ref, path, token=None):
    """Resolve ref -> root tree, then walk one level per path segment. Truncation-immune."""
    base = API + "%s/%s/git/trees/" % (quote(owner), quote(repo))
    head = get(API + "%s/%s/commits/%s" % (quote(owner), quote(repo), quote(ref, safe="/")), token)
    node = get(base + head["commit"]["tree"]["sha"], token)
    for part in [x for x in path.split("/") if x]:
        hit = [e for e in node.get("tree", []) if e.get("type") == "tree" and e.get("path") == part]
        if not hit:
            raise ValueError("folder segment not found: " + part)
        node = get(base + hit[0]["sha"], token)
    if node.get("truncated"):
        raise ValueError("folder tree truncated; split the folder")
    prefix = (path.strip("/") + "/") if path.strip("/") else ""
    return {"tree": [{"path": prefix + e.get("path", ""), "type": e.get("type"),
                      "size": e.get("size", 0), "sha": e.get("sha")}
                     for e in node.get("tree", [])]}


def main():
    ap = argparse.ArgumentParser(description="Fetch a public GitHub folder listing.")
    ap.add_argument("--repo", required=True); ap.add_argument("--ref", required=True)
    ap.add_argument("--path", default=""); ap.add_argument("--out", default="inventory.json")
    ap.add_argument("--trees", action="store_true")
    ap.add_argument("--token-env", metavar="NAME",
                    help="read a GitHub API token from this environment variable at "
                         "runtime only (e.g. GITHUB_TOKEN in CI); sent as an "
                         "Authorization header, never written anywhere. Default: anonymous.")
    a = ap.parse_args()
    owner, repo = a.repo.split("/", 1)
    path = a.path.strip("/")
    token = os.environ.get(a.token_env) if a.token_env else None
    if a.token_env and not token:
        print("ERROR: --token-env %s is unset or empty" % a.token_env, file=sys.stderr)
        return 2
    try:
        if a.trees:
            data, how = tree_folder(owner, repo, a.ref, path, token), "trees"
        else:
            data = contents(owner, repo, a.ref, path, token)
            if not isinstance(data, list):
                raise ValueError("Contents returned an object, not a listing: %s"
                                 % str(data.get("message", "file or submodule"))[:120])
            how = "contents"
            if len(data) >= 1000:
                print("NOTE: 1,000-entry cap reached; switching to Trees", file=sys.stderr)
                data, how = tree_folder(owner, repo, a.ref, path, token), "trees"
    except HTTPError as exc:
        why = "rate limit (60/hour/IP)" if exc.code in (403, 429) else "HTTP %d" % exc.code
        print("ERROR: %s - %s" % (why, exc.url), file=sys.stderr); return 2
    except (URLError, ValueError, KeyError, TypeError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr); return 2
    entries = (data["tree"] if how == "trees" else data)
    kind = "blob" if how == "trees" else "file"
    files = [e for e in entries if isinstance(e, dict) and e.get("type") == kind]
    names = [(e.get("name") or e.get("path", "").rsplit("/", 1)[-1]) for e in files]
    sizes = [int(e.get("size") or 0) for e in files]
    shas = {}
    for e, n in zip(files, names):
        shas.setdefault(e.get("sha"), []).append(n)
    nums = sorted(int(m.group(1)) for m in (re.search(r"(\d+)\.[A-Za-z0-9]+$", n) for n in names) if m)
    gaps = sorted(set(range(1, max(nums) + 1)) - set(nums)) if nums else []
    # v2.4.0 audit F8: union gaps read oddly for mixed-resolution folders (a
    # 1..N-complete union can hide long per-family gaps, and a complementing pair
    # of families reports no gaps at all) - also report gaps within each prefix
    # family's own span ("1080.av*" vs "720.av*").
    fams = {}
    for n in names:
        m = re.search(r"(\d+)\.[A-Za-z0-9]+$", n)
        if m:
            fams.setdefault(n[:m.start()], []).append(int(m.group(1)))
    fam_gaps = {k: sorted(set(range(min(v), max(v) + 1)) - set(v))
                for k, v in sorted(fams.items()) if len(v) > 1}
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"out": a.out, "enumeration": how, "files": len(files),
                      "api_requests": API_REQUESTS,
                      "subdirs": sum(1 for e in entries if e.get("type") in ("dir", "tree")),
                      "bytes": sum(sizes), "min": min(sizes) if sizes else 0,
                      "max": max(sizes) if sizes else 0,
                      "duplicates": [v for v in shas.values() if len(v) > 1],
                      "numbering_gaps": gaps,
                      "numbering_gaps_by_family": {k: g for k, g in fam_gaps.items() if g},
                      "lfs_suspects": [n for n, s in zip(names, sizes) if 0 < s < 1024 and MEDIA.search(n)]},
                     indent=1))
    if not files:
        print("WARNING: folder contains 0 files", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
