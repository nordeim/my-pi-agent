#!/usr/bin/env python3
"""Bake a GitHub folder inventory into one self-contained playlist HTML file.

Usage:
  python scripts/build_player.py inventory.json --repo OWNER/REPO --ref main --path media/clips
      [--template assets/player-template.html] [--out player.html] [--lfs-check]

inventory.json = raw Contents API array, or a Git Trees API object ({"tree": [...]}).
Prints a JSON build report to stdout. Never writes credentials anywhere.
"""
import argparse, base64, hashlib, html, json, re, sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

JSSAFE = "!*'()"  # chars JS encodeURIComponent leaves unescaped
MEDIA = re.compile(r"\.(mp4|webm|ogv|mov|m4v|mp3|m4a|aac|ogg|opus|wav|flac)$", re.I)
LFS_SIG = b"version https://git-lfs.github.com/spec/v1"
RAW = "https://raw.githubusercontent.com/"
MED = "https://media.githubusercontent.com/media/"
BLOB = "https://github.com/"


def safe_name(n):
    """Minimal path-safety check. Allows Unicode/punctuation; rejects traversal and control chars."""
    return (isinstance(n, str) and n != "" and n not in (".", "..")
            and "/" not in n and "\\" not in n
            and not any(ord(c) < 32 or ord(c) == 127 for c in n))


def seg(path):
    """Percent-encode every path segment, preserving separators (refs may contain '/')."""
    return "/".join(quote(p, safe="") for p in path.split("/") if p != "")


def natkey(name):
    """Resolution group (leading number) first, then natural digit-aware order."""
    m = re.match(r"^(\d+)[._-]", name)
    group = -int(m.group(1)) if m else 0
    parts = tuple((0, int(t)) if t.isdigit() else (1, t.lower())
                  for t in re.split(r"(\d+)", name) if t != "")
    return (group, parts, name)


def normalise(data, path):
    """Accept a Contents API array or a Trees API object; return [{name,size,sha}]."""
    if isinstance(data, dict) and "tree" in data:
        prefix = path.strip("/") + "/" if path.strip("/") else ""
        out = []
        for e in data["tree"]:
            p = e.get("path", "")
            if e.get("type") != "blob" or not p.startswith(prefix):
                continue
            rest = p[len(prefix):]
            if "/" in rest:
                continue
            out.append({"name": rest, "size": e.get("size", 0), "sha": e.get("sha")})
        if data.get("truncated"):
            print("WARNING: tree response truncated; fetch subtrees individually", file=sys.stderr)
        return out
    return [{"name": e.get("name"), "size": e.get("size", 0), "sha": e.get("sha")}
            for e in data if isinstance(e, dict) and e.get("type") == "file"]


def is_lfs(url):
    try:
        req = Request(url, headers={"Range": "bytes=0-127", "User-Agent": "playlist-build"})
        with urlopen(req, timeout=10) as r:
            return r.read(128).startswith(LFS_SIG)
    except Exception as exc:
        print("WARNING: LFS check failed for %s (%s)" % (url, exc), file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser(description="Bake a GitHub folder inventory into a playlist HTML file.")
    ap.add_argument("inventory"); ap.add_argument("--repo", required=True)
    ap.add_argument("--ref", required=True); ap.add_argument("--path", default="")
    ap.add_argument("--template", default="assets/player-template.html")
    ap.add_argument("--out", default="player.html"); ap.add_argument("--lfs-check", action="store_true")
    a = ap.parse_args()
    owner, repo = a.repo.split("/", 1)
    path = a.path.strip("/")
    base = "%s/%s/%s/" % (quote(owner, safe=""), quote(repo, safe=""), seg(a.ref))
    tail = (seg(path) + "/") if path else ""
    cfg = {"raw": RAW + base + tail, "media": MED + base + tail,
           "blob": BLOB + owner + "/" + repo + "/blob/" + seg(a.ref) + "/" + tail,
           "folder": BLOB + owner + "/" + repo + "/tree/" + seg(a.ref) + "/" + tail,
           "api": "https://api.github.com/repos/%s/%s/contents/%s?ref=%s"
                  % (quote(owner, safe=""), quote(repo, safe=""), seg(path), quote(a.ref, safe=""))}
    files, skipped = [], []
    for e in normalise(json.loads(Path(a.inventory).read_text(encoding="utf-8")), path):
        if not safe_name(e["name"]):
            skipped.append(str(e["name"])); continue
        e["media"] = bool(MEDIA.search(e["name"])); e["lfs"] = False
        if a.lfs_check and e["media"] and 0 < e["size"] < 1024:
            e["lfs"] = is_lfs(cfg["raw"] + quote(e["name"], safe=JSSAFE))
        files.append(e)
    files.sort(key=lambda f: natkey(f["name"]))
    rows = []
    for f in files:
        n = html.escape(f["name"], quote=True)
        url = html.escape((cfg["media"] if f["lfs"] else cfg["raw"]) + quote(f["name"], safe=JSSAFE), quote=True)
        cls = "play" if f["media"] else "ext"
        extra = "" if f["media"] else ' target="_blank" rel="noopener noreferrer"'
        tag = '<span class="tag">LFS</span>' if f["lfs"] else ""
        rows.append('<li class="item" data-name="%s" data-size="%d"><a class="%s" href="%s"%s>%s</a>%s'
                    '<span class="meta">%.1f MB</span></li>'
                    % (n, f["size"], cls, url, extra, n, tag, f["size"] / 1048576))
    tpl = Path(a.template).read_text(encoding="utf-8")
    total = sum(f["size"] for f in files)
    doc = (tpl.replace("{{TITLE}}", html.escape(path.split("/")[-1] or repo))
              .replace("{{COUNT}}", "%d files &middot; %.1f MB" % (len(files), total / 1048576))
              .replace("{{ROWS}}", "\n".join(rows))
              .replace("{{CONFIG}}", json.dumps(cfg, ensure_ascii=False)
                       .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")))
    script = doc.split("<script>")[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode()
    doc = doc.replace("{{SCRIPT_SRC}}", "'sha256-%s'" % digest)
    Path(a.out).write_text(doc, encoding="utf-8")
    shas = {}
    for f in files:
        shas.setdefault(f["sha"], []).append(f["name"])
    print(json.dumps({"out": a.out, "files": len(files), "media": sum(f["media"] for f in files),
                      "lfs": sum(f["lfs"] for f in files), "bytes": total, "skipped": skipped,
                      "duplicates": [v for v in shas.values() if len(v) > 1],
                      "script_sha256": digest}, indent=1))


if __name__ == "__main__":
    main()
