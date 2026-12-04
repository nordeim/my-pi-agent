#!/usr/bin/env python3
"""Static verification harness for a generated GitHub folder playlist.

Usage: python scripts/verify.py player.html inventory.json
Exit 0 = all checks pass; exit 1 = any failure. Standard library only.
"""
import json, re, sys, base64, hashlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote

HOSTS = {"raw.githubusercontent.com", "media.githubusercontent.com", "api.github.com", "github.com"}
MEDIA = re.compile(r"[.](mp4|webm|ogv|mov|m4v|mp3|m4a|aac|ogg|opus|wav|flac)$", re.I)

def enc(s):
    return quote(s, safe="!*'()")

class P(HTMLParser):
    VOID = {"meta","link","br","hr","img","input","source","wbr","area","base","col","embed","param","track"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.bad=[]; self.ids=set()
        self.play=[]; self.ext=[]; self.links=[]; self.blank=[]; self.items=[]; self.video=[]
    def handle_starttag(self, tag, attrs):
        d=dict(attrs)
        if "id" in d: self.ids.add(d["id"])
        if tag=="a":
            cl=(d.get("class") or "").split()
            if "play" in cl: self.play.append(d.get("href","")); self.links.append(d.get("href",""))
            elif "ext" in cl: self.ext.append(d.get("href","")); self.links.append(d.get("href",""))
            if d.get("target")=="_blank": self.blank.append(d.get("rel",""))
        if tag=="li": self.items.append(d)
        if tag=="video": self.video.append(d)
        if tag not in self.VOID: self.stack.append(tag)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID and self.stack and self.stack[-1]==tag: self.stack.pop()
    def handle_endtag(self, tag):
        if tag in self.VOID: return
        if self.stack and self.stack[-1]==tag: self.stack.pop()
        else: self.bad.append(tag)

def main():
    page = Path(sys.argv[1]).read_text(encoding="utf-8")
    inv = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    if isinstance(inv, dict): inv = inv.get("tree", [])
    files = [f for f in inv if isinstance(f, dict) and f.get("type") in ("file", "blob")]
    names = [f.get("name") or (f.get("path","").split("/")[-1]) for f in files]
    usable = [n for n in names if n and "/" not in n and "\\" not in n and n not in (".", "..")]
    p = P(); p.feed(page)
    blocks = re.findall(r"<script(?![^>]*application/json)[^>]*>(.*?)</script>", page, re.S)
    js = "\n".join(blocks)
    cfgm = re.search(r'<script type="application/json" id="cfg">(.*?)</script>', page, re.S)
    cfg = json.loads(cfgm.group(1)) if cfgm else {}
    want = set()
    for f, n in zip(files, names):
        if not n or "/" in n or "\\" in n or n in (".",".."): continue
        base = cfg.get("media","") if f.get("lfs") else cfg.get("raw","")
        want.add(base + enc(n))
    got = set(p.play) | set(p.ext)
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', page)
    csp = csp.group(1) if csp else ""
    hashes = re.findall(r"sha256-([A-Za-z0-9+/=]+)", csp)
    ok_hash = bool(hashes) and any(
        base64.b64encode(hashlib.sha256(b.encode("utf-8")).digest()).decode() in hashes for b in blocks)
    ids_used = set(re.findall(r"getElementById\(['\"]([^'\"]+)['\"]\)", js))
    loads = re.findall(r"(?:href|src)=\"(https://[^\"]+)\"", page) + re.findall(r"https://[a-z0-9.-]+", csp)
    hosts = set(re.findall(r"https://([a-z0-9.-]+)", " ".join(loads)))
    click = js[js.find("L.addEventListener"):js.find("loadedmetadata")]
    checks = {
      "01 tag balance": not p.bad and not p.stack,
      "02 every inventory file has a row": len(p.items) == len(want),
      "03 href set == expected URL set": got == want,
      "04 no duplicate hrefs": len(p.play) + len(p.ext) == len(got),
      "05 media rows classified correctly": len(p.play) == sum(1 for n in usable if MEDIA.search(n)),
      "06 li has data-name + numeric data-size": all(
          i.get("data-name") and (i.get("data-size") or "").isdigit() for i in p.items),
      "07 getElementById targets exist": ids_used <= p.ids,
      "08 no HTML-injection sinks": not re.search(r"[.](innerHTML|outerHTML)\s*=|insertAdjacentHTML|document[.]write|\beval\(", js),
      "09 CSP present": bool(csp),
      "10 script-src hashed, no unsafe-inline": "sha256-" in csp and "script-src 'unsafe-inline'" not in csp,
      "11 CSP hash matches inline script": ok_hash,
      "12 host allow-list": hosts <= HOSTS,
      "13 play() rejections handled": all(k in js for k in ("AbortError","NotAllowedError","NotSupportedError")),
      "14 MediaError 2/3/4 mapped": all(("%d:" % c) in js for c in (2,3,4)),
      "15 sync validates name + type": "safe(f.name)" in js and "f.type!=='file'" in js,
      "16 sync/probe have abort timeout": "AbortController" in js and ".abort()" in js,
      "17 noopener noreferrer on _blank": all("noopener" in r and "noreferrer" in r for r in p.blank),
      "18 preventDefault before play in click path": "preventDefault" in click and "play(li)" in click,
      "19 playsinline on video": all("playsinline" in v for v in p.video) and bool(p.video),
      "20 noscript fallback": "<noscript>" in page,
      "21 live status region": 'role="status"' in page,
      "22 config JSON cannot break out": cfgm is not None and "<" not in cfgm.group(1),
      "23 encodeURIComponent used for names": "encodeURIComponent(" in js and "encodeURI(" not in js,
      "24 no unfilled placeholders": "{{" not in page,
      "25 name matches href": [i.get("data-name") for i in p.items] == [unquote(u.rsplit("/", 1)[-1]) for u in p.links],
    }
    print(json.dumps(checks, indent=1))
    bad = [k for k, v in checks.items() if not v]
    print("ALL PASS" if not bad else "FAILED: " + ", ".join(bad))
    sys.exit(0 if not bad else 1)

if __name__ == "__main__":
    main()
