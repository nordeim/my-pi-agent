#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static verification harness for a generated GitHub folder playlist (34 checks).

Usage: python3 scripts/verify.py player.html player.html.inventory.json [--path P]
           [--allow-empty] [--allow-sinks]
Accepts the resolved sidecar (preferred), a raw Contents array, or a Trees object (--path).
Exit 0 = all pass | 1 = a check failed | 2 = unusable inventory. Standard library only.

--allow-sinks is a disclosed override for check 08 ONLY: the exit code becomes 0, but the
summary still names 08 as OVERRIDDEN (never a clean ALL PASS) — audit the inline script
by hand before shipping. Every other failing check still gates the exit code.
"""
import argparse, base64, hashlib, json, re, sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote

HOSTS = {"raw.githubusercontent.com", "media.githubusercontent.com", "api.github.com", "github.com"}
MEDIA = re.compile(r"[.](mp4|webm|ogv|mov|m4v|mp3|m4a|aac|ogg|opus|wav|flac)$", re.I)
RESOLVED = "github-folder-playlist/resolved-v1"
BADGE = r"^([0-9]{3,4})[._-]"
# HTML-injection sinks, property-scoped on purpose (v2.1.1 audit: an agent
# hand-inlining this regex dropped the (innerHTML|outerHTML) group and un-escaped
# the leading dot, which made it match ANY `x=` assignment such as `var C=JSON...`).
# The leading [.] requires a literal property access, so plain assignments cannot
# match — and do NOT "simplify" this to `\binnerHTML\s*=` style: that stops catching
# compound assignments (`innerHTML+=`, `innerHTML||=`) and bare insertAdjacentHTML(
# calls, which the sink-direct AND sink-compound mutation evals both require.
SINKS = re.compile(r"[.](innerHTML|outerHTML)\s*(?:[+\-*/&|^]|\|\||&&|\?\?)?="  # x.innerHTML = / += / ||= ...
                   r"|insertAdjacentHTML"                                     # any mention (assigned or called)
                   r"|document[.]write"                                       # document.write / writeln(
                   r"|\beval\(|\bFunction\(")                                    # direct eval / Function ctor
# The builder's own placeholder tokens. A filename may legitimately contain "{{"
# (e.g. a file literally named {{SCRIPT_SRC}}.mp4 — F14), so check #24 only looks
# for these tokens OUTSIDE the baked rows, where only the builder writes them.
TOKENS = re.compile(r"\{\{\s*(?:TITLE|COUNT|ROWS|CONFIG|SCRIPT_SRC|FOOTER|DATE|GENERATOR)\s*\}\}")


def enc(s):
    return quote(s, safe="!*'()")


def safe_name(n):
    """Lockstep with build_player.safe_name — keep both copies identical."""
    return (isinstance(n, str) and n != "" and n not in (".", "..")
            and "/" not in n and "\\" not in n
            and not any(ord(c) < 32 or ord(c) == 127 for c in n))


def load_inventory(p, path):
    """Resolved sidecar, Contents array or Trees object -> (files, resolved?)."""
    data = json.loads(Path(p).read_text(encoding="utf-8"))
    prefix = path.strip("/") + "/" if path.strip("/") else ""
    if isinstance(data, dict) and data.get("schema") == RESOLVED:
        return data["files"], True
    if isinstance(data, dict):
        if "tree" not in data:
            raise ValueError("inventory object has no 'tree' (API error payload?)")
        out = []
        for e in data["tree"]:
            q = e.get("path", "")
            if e.get("type") != "blob" or not q.startswith(prefix):
                continue
            rest = q[len(prefix):]
            if "/" in rest:
                continue
            out.append({"name": rest, "size": e.get("size", 0), "sha": e.get("sha")})
        return out, False
    if not isinstance(data, list):
        raise ValueError("inventory must be an array, a Trees object or a resolved sidecar")
    return [e for e in data if isinstance(e, dict) and e.get("type") == "file"], False


class P(HTMLParser):
    VOID = {"meta","link","br","hr","img","input","source","wbr","area","base","col","embed","param","track"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.bad=[]; self.ids=set()
        self.play=[]; self.ext=[]; self.links=[]; self.blank=[]; self.items=[]; self.video=[]
        self.cur=None; self.intag=False
    def handle_starttag(self, tag, attrs):
        d=dict(attrs); cl=(d.get("class") or "").split()
        if "id" in d: self.ids.add(d["id"])
        if tag=="a":
            if "play" in cl: self.play.append(d.get("href","")); self.links.append(d.get("href",""))
            elif "ext" in cl: self.ext.append(d.get("href","")); self.links.append(d.get("href",""))
            if d.get("target")=="_blank": self.blank.append(d.get("rel",""))
        if tag=="li" and "item" in cl:
            d["tags"]=[]; self.items.append(d); self.cur=d
        if tag=="span" and "tag" in cl: self.intag=True
        if tag=="video": self.video.append(d)
        if tag not in self.VOID: self.stack.append(tag)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID and self.stack and self.stack[-1]==tag: self.stack.pop()
    def handle_data(self, data):
        if self.intag and self.cur is not None: self.cur["tags"].append(data.strip())
    def handle_endtag(self, tag):
        if tag=="span": self.intag=False
        if tag=="li": self.cur=None
        if tag in self.VOID: return
        if self.stack and self.stack[-1]==tag: self.stack.pop()
        else: self.bad.append(tag)


def main():
    ap = argparse.ArgumentParser(description="Static verification for a generated playlist page.")
    ap.add_argument("page"); ap.add_argument("inventory")
    ap.add_argument("--path", default=""); ap.add_argument("--allow-empty", action="store_true")
    ap.add_argument("--allow-sinks", action="store_true",
                    help="disclosed override: check 08 no longer gates the exit code, "
                         "but the summary must still name it as OVERRIDDEN")
    a = ap.parse_args()
    page = Path(a.page).read_text(encoding="utf-8")
    try:
        files, resolved = load_inventory(a.inventory, a.path)
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr); return 2
    usable = [f for f in files if safe_name(f.get("name"))]
    p = P(); p.feed(page)
    blocks = re.findall(r"<script(?![^>]*application/json)[^>]*>(.*?)</script>", page, re.S)
    js = "\n".join(blocks)
    cfgm = re.search(r'<script type="application/json" id="cfg">(.*?)</script>', page, re.S)
    cfg = json.loads(cfgm.group(1)) if cfgm else {}
    want = set()
    for f in usable:
        if resolved:
            want.add(f["url"])
        else:
            want.add((cfg.get("media","") if f.get("lfs") else cfg.get("raw","")) + enc(f["name"]))
    got = set(p.play) | set(p.ext)
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', page)
    csp = csp.group(1) if csp else ""
    hashes = re.findall(r"sha256-([A-Za-z0-9+/=]+)", csp)
    # Every inline script's hash must be allow-listed (check 11, strengthened for the
    # v2.4.0 audit's two-script page): a drifted sentinel is as fatal as a drifted
    # main script, and one intact script must not vouch for the other.
    ok_hash = bool(hashes) and all(
        base64.b64encode(hashlib.sha256(b.encode("utf-8")).digest()).decode() in hashes
        for b in blocks)
    ids_used = set(re.findall(r"getElementById\(['\"]([^'\"]+)['\"]\)", js))
    loads = re.findall(r"(?:href|src)=\"(https://[^\"]+)\"", page) + re.findall(r"https://[a-z0-9.-]+", csp)
    hosts = set(re.findall(r"https://([a-z0-9.-]+)", " ".join(loads)))
    i0, i1 = js.find("L.addEventListener"), js.find("loadedmetadata")
    click = js[i0:i1] if 0 <= i0 < i1 else ""
    suspects = [f["name"] for f in usable if MEDIA.search(f["name"]) and 0 < (f.get("size") or 0) < 1024]
    lfs_ok = all(f.get("lfs") is not None for f in usable) if resolved else not suspects
    badge_ok = BADGE in js
    for i in p.items:
        m = re.match(BADGE, i.get("data-name") or "")
        if m and ("%sp" % m.group(1)) not in i.get("tags", []):
            badge_ok = False
    # v2.5.0 audit F4: resolved sidecars carry a "generator" field matching the
    # page's <!-- built with ... --> comment, so an artifact self-identifies its
    # builder; against a raw inventory (no generator field) the comment must
    # still be present.
    gen = ""
    if resolved:
        try:
            gen = json.loads(Path(a.inventory).read_text(encoding="utf-8")).get("generator", "")
        except (OSError, ValueError):
            gen = ""
    # v2.5.0 audit F3: the quote(safe="!*'()") <-> encodeURIComponent parity is
    # gated from both sides now. Check 23 pins the template row() URL bytes;
    # this check recomputes every resolved-sidecar url with verify's OWN enc(),
    # so a builder whose JSSAFE set drifts cannot pass (03/25 derive from the
    # same builder and cannot catch it — fixture L14 proves this fails).
    enc_ok = all((cfg.get("media") if f.get("lfs") else cfg.get("raw")) + enc(f["name"]) == f.get("url")
                 for f in usable) if resolved else True
    # F14: row markup may contain "{{" in a legitimate filename; only the builder's
    # own tokens outside the rows count as unfilled placeholders.
    outside_rows = re.sub(r'<li class="item".*?</li>', "", page, flags=re.S)
    checks = {
      "01 tag balance": not p.bad and not p.stack,
      "02 every inventory file has a row": len(p.items) == len(usable),
      "03 href set == expected URL set": got == want,
      "04 no duplicate hrefs": len(p.play) + len(p.ext) == len(got),
      "05 media rows classified correctly": len(p.play) == sum(1 for f in usable if MEDIA.search(f["name"])),
      "06 li has data-name + numeric data-size": all(
          i.get("data-name") and (i.get("data-size") or "").isdigit() for i in p.items),
      "07 getElementById targets exist": ids_used <= p.ids,
      "08 no HTML-injection sinks": not SINKS.search(js),
      "09 CSP present": bool(csp),
      "10 script-src hashed, no unsafe-inline": "sha256-" in csp and "script-src 'unsafe-inline'" not in csp,
      "11 CSP hash matches inline script": ok_hash,
      "12 host allow-list": hosts <= HOSTS,
      "13 play() rejections handled": all(k in js for k in ("AbortError","NotAllowedError","NotSupportedError")),
      "14 MediaError 2/3/4 mapped": all(("%d:" % c) in js for c in (2,3,4)),
      "15 sync validates name + type": ("safe(f.name)" in js and "f.type!=='file'" in js
          and "indexOf('/')<0" in js and r"indexOf('\\')<0" in js),
      "16 sync/probe have abort timeout": "AbortController" in js and ".abort()" in js,
      "17 noopener noreferrer on _blank": all("noopener" in r and "noreferrer" in r for r in p.blank),
      "18 preventDefault before play in click path": "preventDefault" in click and "play(li)" in click,
      "19 playsinline on video": all("playsinline" in v for v in p.video) and bool(p.video),
      "20 noscript fallback": "<noscript>" in page,
      "21 live status region": 'role="status"' in page,
      "22 config JSON cannot break out": cfgm is not None and "<" not in cfgm.group(1),
      "23 encodeURIComponent used for names": "encodeURIComponent(" in js
          and "encodeURI(" not in js
          and "a.href=(f.lfs?C.media:C.raw)+encodeURIComponent(f.name);" in js,
      "24 no unfilled placeholders": not TOKENS.search(outside_rows),
      "25 name matches href": [i.get("data-name") for i in p.items] == [unquote(u.rsplit("/", 1)[-1]) for u in p.links],
      "26 sync applies natural sort": "function nk(" in js and "ok.sort(" in js,
      "27 LFS resolution complete": lfs_ok,
      "28 baked/synced row parity": badge_ok
          and "if(med<items.length)txt=med+' media \\u00b7 '+txt;" in js,
      "29 probe reads a bounded range": "206" in js and "getReader" in js and ".cancel(" in js,
      "30 non-empty listing": bool(p.items) or a.allow_empty,
      "31 sync refuses 1,000-entry cap": "d.length>=1000" in js
          and "1,000-entry cap" in js,
      "32 integrity sentinel present": (len(blocks) > 1
          and "window.__gfp=1" in blocks[0] and "window.__gfp||" in blocks[-1]
          and "Script failed integrity" in blocks[-1]),
      "33 url encoding parity": enc_ok,
      "34 artifact generator present": (("built with %s -->" % gen) in page) if gen
          else ("built with github-folder-playlist" in page),
    }
    print(json.dumps(checks, indent=1))
    bad = [k for k, v in checks.items() if not v]
    overridden = [k for k in bad if k.startswith("08")] if a.allow_sinks else []
    if not bad:
        print("ALL PASS")
        return 0
    if overridden and set(bad) <= set(overridden):
        # --allow-sinks: exit 0, but the failure is named, never silently green.
        print("OVERRIDDEN: " + ", ".join(overridden)
              + " (--allow-sinks; manual audit of the inline script required before shipping)")
        return 0
    print("FAILED: " + ", ".join(bad))
    return 1


if __name__ == "__main__":
    sys.exit(main())
