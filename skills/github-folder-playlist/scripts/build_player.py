#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bake a GitHub folder inventory into one self-contained playlist HTML file.

Usage:
  python3 scripts/build_player.py inventory.json --repo OWNER/REPO --ref main --path media/clips
      [--template assets/player-template.html] [--out player.html] [--lfs-check]
      [--inventory-out FILE] [--title T] [--date YYYY-MM-DD] [--footer HTML]
      [--allow-empty] [--allow-unknown-lfs] [--allow-truncated]

inventory.json = raw Contents API array, or a Git Trees API object ({"tree": [...]}).
Also writes a resolved sidecar ({out}.inventory.json); run verify.py against that file.
Prints a JSON build report. Never writes credentials anywhere.
Exit 0 = ok | 2 = bad, empty or truncated inventory | 3 = unresolved LFS state
(unprobed suspects or failed probes; an unprobed suspect is lfs:null, never a guess).
"""
import argparse, base64, hashlib, html, json, re, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

JSSAFE = "!*'()"  # chars JS encodeURIComponent leaves unescaped
MEDIA = re.compile(r"\.(mp4|webm|ogv|mov|m4v|mp3|m4a|aac|ogg|opus|wav|flac)$", re.I)
LFS_SIG = b"version https://git-lfs.github.com/spec/v1"
RAW = "https://raw.githubusercontent.com/"
MED = "https://media.githubusercontent.com/media/"
BLOB = "https://github.com/"
DEFAULT_FOOTER = ("Source: <code>%s</code> &middot; branch <code>%s</code> &middot; media served by "
                  "<code>raw.githubusercontent.com</code>. Listing baked in on %s; "
                  "use &ldquo;Sync from GitHub&rdquo; to refresh it.")
RESOLVED = "github-folder-playlist/resolved-v1"
# v2.5.0 audit F4: the artifact self-identifies its builder. Lockstep: bump
# SKILL.md metadata.version, SKILL_VERSION here, the template's generator
# comment, verify check 34 and mutate.py's strip-generator target together.
SKILL_VERSION = "2.6.0"
GENERATOR = "github-folder-playlist " + SKILL_VERSION


def safe_name(n):
    """Minimal path-safety check. Lockstep with verify.safe_name and JS safe()."""
    return (isinstance(n, str) and n != "" and n not in (".", "..")
            and "/" not in n and "\\" not in n
            and not any(ord(c) < 32 or ord(c) == 127 for c in n))


def seg(path):
    """Percent-encode every path segment, preserving separators (refs may contain '/')."""
    return "/".join(quote(p, safe="") for p in path.split("/") if p != "")


def natkey(name):
    """Resolution group first, then natural order. Lockstep with JS nk()/cmp() in the template."""
    m = re.match(r"^([0-9]+)[._-]", name)
    group = -int(m.group(1)) if m else 0
    parts = tuple((0, int(t)) if re.fullmatch(r"[0-9]+", t) else (1, t.lower())
                  for t in re.split(r"([0-9]+)", name) if t != "")
    return (group, parts, name)


def normalise(data, path):
    """Contents array or Trees object -> (entries, meta). Raises ValueError on error payloads."""
    prefix = path.strip("/") + "/" if path.strip("/") else ""
    if isinstance(data, dict):
        if "tree" not in data:
            raise ValueError("inventory object has no 'tree' (API error payload?): %s"
                             % str(data.get("message", data))[:120])
        out = []
        for e in data["tree"]:
            p = e.get("path", "")
            if e.get("type") != "blob" or not p.startswith(prefix):
                continue
            rest = p[len(prefix):]
            if "/" in rest:
                continue
            out.append({"name": rest, "size": e.get("size", 0), "sha": e.get("sha")})
        return out, {"enumeration": "trees", "truncated": bool(data.get("truncated"))}
    if not isinstance(data, list):
        raise ValueError("inventory must be a Contents array or a Trees object")
    return ([{"name": e.get("name"), "size": e.get("size", 0), "sha": e.get("sha")}
             for e in data if isinstance(e, dict) and e.get("type") == "file"],
            {"enumeration": "contents", "truncated": False})


def probe_lfs(url):
    """True = LFS pointer, False = real bytes, None = unknown. Never guesses."""
    try:
        req = Request(url, headers={"Range": "bytes=0-127", "User-Agent": "playlist-build"})
        with urlopen(req, timeout=10) as r:
            return r.read(128).startswith(LFS_SIG)
    except Exception as exc:
        print("WARNING: LFS probe failed for %s (%s)" % (url, exc), file=sys.stderr)
        return None


def main():
    ap = argparse.ArgumentParser(description="Bake a GitHub folder inventory into a playlist HTML file.")
    ap.add_argument("inventory"); ap.add_argument("--repo", required=True)
    ap.add_argument("--ref", required=True); ap.add_argument("--path", default="")
    ap.add_argument("--template", default="assets/player-template.html")
    ap.add_argument("--out", default="player.html"); ap.add_argument("--lfs-check", action="store_true")
    ap.add_argument("--inventory-out")
    ap.add_argument("--title",
                    help="page <h1>/<title> text; the template appends a '\u00b7 playlist' "
                         "suffix after it - do not end your title with 'playlist' yourself "
                         "(a 'relax10 playlist' title renders as 'relax10 playlist \u00b7 playlist')")
    ap.add_argument("--date")
    ap.add_argument("--footer")
    for fl in ("allow-empty", "allow-unknown-lfs", "allow-truncated"):
        ap.add_argument("--" + fl, action="store_true")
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
    try:
        entries, meta = normalise(json.loads(Path(a.inventory).read_text(encoding="utf-8")), path)
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr); return 2
    if meta["truncated"] and not a.allow_truncated:
        print("ERROR: tree truncated; use scripts/fetch_inventory.py", file=sys.stderr); return 2
    files, skipped, unknown = [], [], []
    for e in entries:
        if not safe_name(e["name"]):
            skipped.append(str(e["name"])); continue
        e["media"] = bool(MEDIA.search(e["name"]))
        suspect = e["media"] and 0 < (e["size"] or 0) < 1024
        e["lfs"] = None if suspect else False   # unprobed suspect = unknown, not "real"
        if a.lfs_check and suspect:
            e["lfs"] = probe_lfs(cfg["raw"] + quote(e["name"], safe=JSSAFE))
        if e["lfs"] is None:
            unknown.append(e["name"])
        files.append(e)
    if not files and not a.allow_empty:
        print("ERROR: 0 usable files; refusing an empty player (--allow-empty)", file=sys.stderr)
        return 2
    files.sort(key=lambda f: natkey(f["name"]))
    rows = []
    for f in files:
        n = html.escape(f["name"], quote=True)
        url = html.escape((cfg["media"] if f["lfs"] else cfg["raw"]) + quote(f["name"], safe=JSSAFE), quote=True)
        cls = "play" if f["media"] else "ext"
        extra = "" if f["media"] else ' target="_blank" rel="noopener noreferrer"'
        tag = '<span class="tag">LFS</span>' if f["lfs"] is True else ""
        if f["lfs"] is None:
            tag += '<span class="tag">LFS?</span>'
        rm = re.match(r"^([0-9]{3,4})[._-]", f["name"])
        if rm:
            tag += '<span class="tag">%sp</span>' % rm.group(1)
        rows.append('<li class="item" data-name="%s" data-size="%d"><a class="%s" href="%s"%s>%s</a>%s'
                    '<span class="meta">%.1f MiB</span></li>'
                    % (n, f["size"], cls, url, extra, n, tag, f["size"] / 1048576))
    tpl = Path(a.template).read_text(encoding="utf-8")
    total = sum(f["size"] for f in files)
    date = a.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    title = html.escape(a.title or path.split("/")[-1] or repo)
    footer = a.footer or DEFAULT_FOOTER % (html.escape(a.repo), html.escape(a.ref), date)
    # v2.5.0 audit F7: media-count badge for mixed folders ("N media · M files
    # · X MiB"); a media-only folder keeps the historical "M files · X MiB".
    # Mirror of the template's count() — check 28 asserts the branch bytes.
    media_n = sum(1 for f in files if f["media"])
    count_label = "%d files &middot; %.1f MiB" % (len(files), total / 1048576)
    if media_n < len(files):
        count_label = "%d media &middot; %s" % (media_n, count_label)
    if "{{" in title or "{{" in footer or "{{" in date:
        print("ERROR: title/footer/date must not contain placeholder markers", file=sys.stderr); return 2
    # Hashes from the template's two inline scripts (neither holds placeholders); ROWS is
    # substituted LAST so a filename such as {{SCRIPT_SRC}}.mp4 can never be re-substituted.
    # The integrity sentinel gets its own CSP hash (v2.4.0 audit M2): the last-mile
    # runtime check needs BOTH inline scripts allow-listed, and verify check 11 asserts
    # every inline script's hash is present.
    script = tpl.split("<script>")[1].split("</script>")[0]
    sentm = re.search(r'<script id="integrity">(.*?)</script>', tpl, re.S)
    if not sentm:
        print("ERROR: template lacks the integrity sentinel script "
              "(<script id=\"integrity\">) - template/builder lockstep break", file=sys.stderr)
        return 2
    sentinel = sentm.group(1)
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode()
    sent_digest = base64.b64encode(hashlib.sha256(sentinel.encode("utf-8")).digest()).decode()
    doc = (tpl.replace("{{SCRIPT_SRC}}", "'sha256-%s' 'sha256-%s'" % (digest, sent_digest))
              .replace("{{TITLE}}", title)
              .replace("{{DATE}}", date).replace("{{FOOTER}}", footer)
              .replace("{{GENERATOR}}", SKILL_VERSION)
              .replace("{{COUNT}}", count_label)
              .replace("{{CONFIG}}", json.dumps(cfg, ensure_ascii=False)
                       .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
              .replace("{{ROWS}}", "\n".join(rows)))
    Path(a.out).write_text(doc, encoding="utf-8")
    artifact_sha = hashlib.sha256(doc.encode("utf-8")).hexdigest()
    inv_out = a.inventory_out or (a.out + ".inventory.json")
    Path(inv_out).write_text(json.dumps({
        "schema": RESOLVED, "generator": GENERATOR, "generated": date, "repo": a.repo, "ref": a.ref, "path": path,
        "enumeration": meta["enumeration"], "cfg": cfg, "skipped": skipped,
        "files": [{"name": f["name"], "size": f["size"], "sha": f["sha"], "media": f["media"],
                   "lfs": f["lfs"],
                   "url": (cfg["media"] if f["lfs"] else cfg["raw"]) + quote(f["name"], safe=JSSAFE)}
                  for f in files]}, indent=1, ensure_ascii=False), encoding="utf-8")
    shas = {}
    for f in files:
        shas.setdefault(f["sha"], []).append(f["name"])
    print(json.dumps({"out": a.out, "inventory": inv_out, "schema": RESOLVED,
                      "generator": GENERATOR,
                      "enumeration": meta["enumeration"], "generated": date,
                      "files": len(files), "media": sum(f["media"] for f in files),
                      "lfs": sum(1 for f in files if f["lfs"] is True),
                      "lfs_files": [f["name"] for f in files if f["lfs"] is True],
                      "lfs_probe_failed": unknown, "bytes": total, "skipped": skipped,
                      "duplicates": [v for v in shas.values() if len(v) > 1],
                      "script_sha256": digest, "sentinel_sha256": sent_digest,
                      "artifact_sha256": artifact_sha,
                      "artifact_bytes": len(doc.encode("utf-8"))}, indent=1))
    return 3 if unknown and not a.allow_unknown_lfs else 0


if __name__ == "__main__":
    sys.exit(main())
