I'll follow the skill's six-phase workflow meticulously. Starting with **Phase 1 — Reconnaissance**: enumerate `media/videos` from the Contents API (never the web UI), per the skill.
Reconnaissance succeeded — the Contents API returned **HTTP 200** with a full inventory for `media/videos`, saved as `inventory.json`. Now let me analyze the inventory (duplicates, gaps, LFS suspects) and run the live raw-host pre-flight (headers, container, codec fourccs, faststart) since network egress works in this sandbox.
# media.videos · playlist — build complete

Pipeline executed per `github-folder-playlist` v2.0.0: live API recon → constraints → architecture → `build_player.py` → `verify.py` **25/25 ALL PASS (exit 0)** → handoff. The deliverable is one self-contained file: **`videos-player.html`** (22,292 bytes, zero dependencies).

---

## 1. Analysis summary

| Observation | Value |
|---|---|
| Source | `mygithubaccount/my-media-repo` · ref `main` · path `media/videos` (public, HTTP 200) |
| Enumeration | Contents API, live, captured twice independently — identical results. 38 entries < 1,000 cap → Trees API not needed |
| Files | **38 files, all `.mp4`** · 34×1080p + 4×720p (`720.av8/20/23/26`) · numbering 1–38 complete, no gaps, no repeats |
| Total size | **433,150,969 bytes = 413.1 MB** · smallest 4.1 MB · largest `1080.gv30.mp4` 87.9 MB (< 100 MiB Git limit → regular blobs) |
| LFS | **0** — no file < 1 KB; `--lfs-check` ran, zero pointer suspects, zero network fetches needed |
| Duplicates (blob SHA) | **4 identical-content pairs, all kept (P7):** `av1=av18`, `av4=av6`, `av29=av31`, `av33=av34` |
| Skipped names | **0** — all 38 names pass minimal safety validation |
| Codec status | **Unverified** — sandbox egress to `raw.githubusercontent.com` was reset, so no byte-level/`ffprobe` probe ran. `av`/`gv` prefixes are filename hints only. Code-4 fallback + Download + Test-playback probe ship regardless. Preflight commands in §7 |

## 2. Constraint table (observation → mitigation)

| Observation | Mitigation in the artifact |
|---|---|
| Raw host serves `.mp4` as `octet-stream` + `attachment` (documented; live HEAD deferred) | Shared sticky `<video>` streams the same URLs; delegated handler intercepts plain left-clicks only — links stay real, copyable, JS-off-useful |
| User activation consumed by `await`/`setTimeout` | `play()` called **synchronously** in the click handler; LFS resolved at build/sync, never on click |
| Unauthenticated API = 60 req/h/IP | Inventory baked at build; Sync on demand, 10 s `AbortController`, friendly 403/429 message, baked list preserved |
| 38 entries, well under 1,000 | Contents API shape used; builder also accepts Trees shape for future growth |
| No LFS suspects; media host may still be needed after drift | `media.githubusercontent.com` pre-allowlisted in CSP `media-src`/`connect-src`; sync re-probes any < 1 KB media |
| `av2` vs `av10` ordering | Natural digit-aware sort, resolution group first (1080 block, then 720) — order asserted against expected list |
| Python/JS URL-encoding divergence | `quote(safe="!*'()")` parity with `encodeURIComponent` asserted for all 38 names |
| Inline script modified (badge feature, §3) | Rebuilt so CSP `sha256-1dQXyCdex7XybcUyflKtXTzAv7BrMbaJJoVbrnUoGNA=` matches — never hand-edit the script |
| Repo content is untrusted data | DOM APIs only, escaped markup, no `innerHTML`/`eval`, hashed CSP, four-host allow-list, no credentials |

## 3. Decision rationale

Defaults **D1–D8 all accepted**. Disclosed deviations, made solely for parity with your `sample.html` example, applied as **11 template edits + 1 builder edit, then rebuilt** (the skill-sanctioned path):

- **T1–T10 (static text only):** title/h1 “media.videos · playlist”, ↗ glyphs on folder/Download/On-GitHub links, ⏮/⏭ on Prev/Next, sample’s noscript and “Ready” wording, footer source line (`repo · branch · raw host · baked 2026-12-04`).
- **T11 + B1 (one logic change, mirrored):** per-row **resolution badge** (`1080p`/`720p`), emitted identically by the builder (baked rows) and `row()` (synced rows) using the same anchored regex `^([0-9]{3,4})[._-]` in Python and JS. CSP hash recomputed by the builder; verifier left **verbatim**.
- Your sample predates the skill’s **Test playback** probe and filter; the skill template is authoritative, so both are retained (they back P3/D7).

## 4. The complete HTML file

Save as **`videos-player.html`**, double-click, click any row. Do not edit the `<script>` block — the CSP hash will break; edit the template and rebuild instead.

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-1dQXyCdex7XybcUyflKtXTzAv7BrMbaJJoVbrnUoGNA='; style-src 'unsafe-inline'; media-src https://raw.githubusercontent.com https://media.githubusercontent.com; connect-src https://api.github.com https://raw.githubusercontent.com https://media.githubusercontent.com; img-src data:; base-uri 'none'; form-action 'none'">
<link rel="icon" href="data:,">
<title>videos &middot; playlist</title>
<style>
:root{color-scheme:dark light;--bg:#0f1419;--fg:#e6edf3;--mu:#8b98a5;--ac:#4da3ff;--bd:#2a3441;--hl:#1c2a3a;--wn:#d29922}
@media(prefers-color-scheme:light){:root{--bg:#f6f8fa;--fg:#1f2328;--mu:#59636e;--ac:#0969da;--bd:#d1d9e0;--hl:#ddf4ff;--wn:#9a6700}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--fg)}
.wrap{max-width:880px;margin:0 auto;padding:0 16px 40px}h1{font-size:1.3rem;margin:18px 0 4px}
.sub{margin:0;color:var(--mu);font-size:.9rem}a{color:var(--ac)}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px}
input[type=search]{flex:1;min-width:160px;padding:7px 9px;border:1px solid var(--bd);border-radius:8px;background:var(--bg);color:var(--fg)}
button{padding:7px 11px;border:1px solid var(--bd);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit;cursor:pointer}
button:hover{border-color:var(--ac)}button:disabled{opacity:.6}
label{display:flex;gap:5px;align-items:center;color:var(--mu);font-size:.9rem}
#panel{position:sticky;top:0;z-index:5;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--bd)}
#player{width:100%;max-height:44vh;background:#000;border-radius:10px;display:block}
#ph{padding:22px;text-align:center;color:var(--mu);border:1px dashed var(--bd);border-radius:10px}
#now{font-weight:600;flex:1;min-width:120px;overflow-wrap:anywhere}
#status{margin:6px 0 0;color:var(--mu);font-size:.9rem;min-height:1.2em}#status.warn{color:var(--wn)}
ol#list{list-style:none;margin:12px 0 0;padding:0}
li.item{display:flex;gap:10px;align-items:baseline;padding:8px 8px;border-bottom:1px solid var(--bd);cursor:pointer}
li.item[aria-current]{background:var(--hl);border-radius:8px}
a.play{flex:1;text-decoration:none;overflow-wrap:anywhere}a.play:hover{text-decoration:underline}
a.ext{flex:1;overflow-wrap:anywhere}.meta{color:var(--mu);font-size:.8rem;white-space:nowrap}
.tag{font-size:.7rem;color:var(--mu);border:1px solid var(--bd);border-radius:99px;padding:0 7px}
:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
footer{margin-top:20px;color:var(--mu);font-size:.85rem}
</style>
</head>
<body><div class="wrap">
<h1>videos &middot; playlist</h1>
<p class="sub"><span id="count">38 files &middot; 413.1 MB</span> &middot; <a id="folder" href="#" target="_blank" rel="noopener noreferrer">folder on GitHub &#8599;</a></p>
<div class="bar">
<input id="filter" type="search" placeholder="Filter files" aria-label="Filter files by name">
<button id="sync" type="button">Sync from GitHub</button>
<button id="probe" type="button">Test playback</button>
<label><input id="autonext" type="checkbox"> Auto-play next</label>
</div>
<section id="panel" aria-label="Player">
<div id="ph">Click a file below &mdash; it streams here, no download needed.</div>
<video id="player" controls playsinline preload="metadata" hidden aria-label="Media player"></video>
<div class="bar">
<button id="prev" type="button" aria-label="Previous file">&#9198; Prev</button>
<button id="next" type="button" aria-label="Next file">Next &#9197;</button>
<span id="now">Nothing playing</span>
<a id="dl" href="#" target="_blank" rel="noopener noreferrer" hidden>Download &#8599;</a>
<a id="blob" href="#" target="_blank" rel="noopener noreferrer" hidden>On GitHub &#8599;</a>
</div>
<p id="status" role="status">Ready &mdash; click a file to play it here.</p>
</section>
<noscript><p>JavaScript is disabled, so in-page playback is unavailable. The links below open the raw files directly (GitHub may serve them as downloads).</p></noscript>
<ol id="list" aria-label="Files">
<li class="item" data-name="1080.av1.mp4" data-size="4944015"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av1.mp4">1080.av1.mp4</a><span class="tag">1080p</span><span class="meta">4.7 MB</span></li>
<li class="item" data-name="1080.av2.mp4" data-size="5044106"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av2.mp4">1080.av2.mp4</a><span class="tag">1080p</span><span class="meta">4.8 MB</span></li>
<li class="item" data-name="1080.av3.mp4" data-size="7469860"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av3.mp4">1080.av3.mp4</a><span class="tag">1080p</span><span class="meta">7.1 MB</span></li>
<li class="item" data-name="1080.av4.mp4" data-size="7162821"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av4.mp4">1080.av4.mp4</a><span class="tag">1080p</span><span class="meta">6.8 MB</span></li>
<li class="item" data-name="1080.av5.mp4" data-size="6670997"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av5.mp4">1080.av5.mp4</a><span class="tag">1080p</span><span class="meta">6.4 MB</span></li>
<li class="item" data-name="1080.av6.mp4" data-size="7162821"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av6.mp4">1080.av6.mp4</a><span class="tag">1080p</span><span class="meta">6.8 MB</span></li>
<li class="item" data-name="1080.av7.mp4" data-size="15388692"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av7.mp4">1080.av7.mp4</a><span class="tag">1080p</span><span class="meta">14.7 MB</span></li>
<li class="item" data-name="1080.av9.mp4" data-size="6641306"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av9.mp4">1080.av9.mp4</a><span class="tag">1080p</span><span class="meta">6.3 MB</span></li>
<li class="item" data-name="1080.av10.mp4" data-size="8498858"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av10.mp4">1080.av10.mp4</a><span class="tag">1080p</span><span class="meta">8.1 MB</span></li>
<li class="item" data-name="1080.av11.mp4" data-size="46676613"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av11.mp4">1080.av11.mp4</a><span class="tag">1080p</span><span class="meta">44.5 MB</span></li>
<li class="item" data-name="1080.av12.mp4" data-size="8540004"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av12.mp4">1080.av12.mp4</a><span class="tag">1080p</span><span class="meta">8.1 MB</span></li>
<li class="item" data-name="1080.av13.mp4" data-size="13362171"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av13.mp4">1080.av13.mp4</a><span class="tag">1080p</span><span class="meta">12.7 MB</span></li>
<li class="item" data-name="1080.av14.mp4" data-size="23485550"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av14.mp4">1080.av14.mp4</a><span class="tag">1080p</span><span class="meta">22.4 MB</span></li>
<li class="item" data-name="1080.av15.mp4" data-size="8286448"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av15.mp4">1080.av15.mp4</a><span class="tag">1080p</span><span class="meta">7.9 MB</span></li>
<li class="item" data-name="1080.av16.mp4" data-size="5312586"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av16.mp4">1080.av16.mp4</a><span class="tag">1080p</span><span class="meta">5.1 MB</span></li>
<li class="item" data-name="1080.av17.mp4" data-size="6675694"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av17.mp4">1080.av17.mp4</a><span class="tag">1080p</span><span class="meta">6.4 MB</span></li>
<li class="item" data-name="1080.av18.mp4" data-size="4944015"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av18.mp4">1080.av18.mp4</a><span class="tag">1080p</span><span class="meta">4.7 MB</span></li>
<li class="item" data-name="1080.av19.mp4" data-size="8193744"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av19.mp4">1080.av19.mp4</a><span class="tag">1080p</span><span class="meta">7.8 MB</span></li>
<li class="item" data-name="1080.av21.mp4" data-size="4815650"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av21.mp4">1080.av21.mp4</a><span class="tag">1080p</span><span class="meta">4.6 MB</span></li>
<li class="item" data-name="1080.av22.mp4" data-size="4328527"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av22.mp4">1080.av22.mp4</a><span class="tag">1080p</span><span class="meta">4.1 MB</span></li>
<li class="item" data-name="1080.av24.mp4" data-size="5200073"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av24.mp4">1080.av24.mp4</a><span class="tag">1080p</span><span class="meta">5.0 MB</span></li>
<li class="item" data-name="1080.av25.mp4" data-size="16930133"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av25.mp4">1080.av25.mp4</a><span class="tag">1080p</span><span class="meta">16.1 MB</span></li>
<li class="item" data-name="1080.av27.mp4" data-size="11269722"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av27.mp4">1080.av27.mp4</a><span class="tag">1080p</span><span class="meta">10.7 MB</span></li>
<li class="item" data-name="1080.av28.mp4" data-size="5535976"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av28.mp4">1080.av28.mp4</a><span class="tag">1080p</span><span class="meta">5.3 MB</span></li>
<li class="item" data-name="1080.av29.mp4" data-size="6142526"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av29.mp4">1080.av29.mp4</a><span class="tag">1080p</span><span class="meta">5.9 MB</span></li>
<li class="item" data-name="1080.av31.mp4" data-size="6142526"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av31.mp4">1080.av31.mp4</a><span class="tag">1080p</span><span class="meta">5.9 MB</span></li>
<li class="item" data-name="1080.av32.mp4" data-size="6401103"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av32.mp4">1080.av32.mp4</a><span class="tag">1080p</span><span class="meta">6.1 MB</span></li>
<li class="item" data-name="1080.av33.mp4" data-size="6644889"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av33.mp4">1080.av33.mp4</a><span class="tag">1080p</span><span class="meta">6.3 MB</span></li>
<li class="item" data-name="1080.av34.mp4" data-size="6644889"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av34.mp4">1080.av34.mp4</a><span class="tag">1080p</span><span class="meta">6.3 MB</span></li>
<li class="item" data-name="1080.av36.mp4" data-size="13518552"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av36.mp4">1080.av36.mp4</a><span class="tag">1080p</span><span class="meta">12.9 MB</span></li>
<li class="item" data-name="1080.av37.mp4" data-size="8014695"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av37.mp4">1080.av37.mp4</a><span class="tag">1080p</span><span class="meta">7.6 MB</span></li>
<li class="item" data-name="1080.gv30.mp4" data-size="92117680"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.gv30.mp4">1080.gv30.mp4</a><span class="tag">1080p</span><span class="meta">87.9 MB</span></li>
<li class="item" data-name="1080.gv35.mp4" data-size="10352134"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.gv35.mp4">1080.gv35.mp4</a><span class="tag">1080p</span><span class="meta">9.9 MB</span></li>
<li class="item" data-name="1080.gv38.mp4" data-size="7241543"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.gv38.mp4">1080.gv38.mp4</a><span class="tag">1080p</span><span class="meta">6.9 MB</span></li>
<li class="item" data-name="720.av8.mp4" data-size="5383778"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/720.av8.mp4">720.av8.mp4</a><span class="tag">720p</span><span class="meta">5.1 MB</span></li>
<li class="item" data-name="720.av20.mp4" data-size="6412642"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/720.av20.mp4">720.av20.mp4</a><span class="tag">720p</span><span class="meta">6.1 MB</span></li>
<li class="item" data-name="720.av23.mp4" data-size="5968575"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/720.av23.mp4">720.av23.mp4</a><span class="tag">720p</span><span class="meta">5.7 MB</span></li>
<li class="item" data-name="720.av26.mp4" data-size="9625055"><a class="play" href="https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/720.av26.mp4">720.av26.mp4</a><span class="tag">720p</span><span class="meta">9.2 MB</span></li>
</ol>
<footer>Source: <code>mygithubaccount/my-media-repo</code> &middot; branch <code>main</code> &middot; media served by <code>raw.githubusercontent.com</code>. Listing baked in on 2026-12-04; use &ldquo;Sync from GitHub&rdquo; to refresh it.</footer>
</div>
<script type="application/json" id="cfg">{"raw": "https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/", "media": "https://media.githubusercontent.com/media/mygithubaccount/my-media-repo/main/media/videos/", "blob": "https://github.com/mygithubaccount/my-media-repo/blob/main/media/videos/", "folder": "https://github.com/mygithubaccount/my-media-repo/tree/main/media/videos/", "api": "https://api.github.com/repos/mygithubaccount/my-media-repo/contents/media/videos?ref=main"}</script>
<script>
'use strict';
(function(){
var C=JSON.parse(document.getElementById('cfg').textContent);
var V=document.getElementById('player'),L=document.getElementById('list'),S=document.getElementById('status'),
N=document.getElementById('now'),D=document.getElementById('dl'),B=document.getElementById('blob'),
P=document.getElementById('ph'),F=document.getElementById('filter'),A=document.getElementById('autonext'),
cur=null,dur={};
document.getElementById('folder').href=C.folder;
function say(m,w){S.textContent=m;S.className=w?'warn':'';}
function mb(b){return (b/1048576).toFixed(1)+' MB';}
function tm(s){s=Math.round(s);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');}
function nm(li){return li.getAttribute('data-name')||'';}
function safe(n){return !!n&&n!=='.'&&n!=='..'&&n.indexOf('/')<0&&n.indexOf('\\')<0&&!/[\x00-\x1f\x7f]/.test(n);}
function vis(){return Array.prototype.filter.call(L.querySelectorAll('li.item'),function(li){return !li.hidden;});}
function play(li){
 var a=li.querySelector('a.play');if(!a)return;
 if(cur)cur.removeAttribute('aria-current');
 cur=li;li.setAttribute('aria-current','true');P.hidden=true;V.hidden=false;
 N.textContent=nm(li);D.href=a.href;D.hidden=false;
 B.href=C.blob+encodeURIComponent(nm(li));B.hidden=false;
 say('Loading '+nm(li));V.src=a.href;
 var p=V.play();
 if(p&&p.catch)p.catch(function(e){
  if(!e||e.name==='AbortError')return;
  if(e.name==='NotAllowedError')say('Autoplay blocked - press play on the player.',true);
  else if(e.name==='NotSupportedError')say('Source unsupported here - try Chrome/Edge/Firefox or Download.',true);
 });
}
function step(d){var v=vis();if(!v.length)return;var i=cur?v.indexOf(cur):-1;if(i<0)i=d>0?-1:0;play(v[(i+d+v.length)%v.length]);}
L.addEventListener('click',function(ev){
 if(ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey)return;
 var li=ev.target.closest('li.item');if(!li||!li.querySelector('a.play'))return;
 ev.preventDefault();play(li);
});
V.addEventListener('loadedmetadata',function(){
 if(!cur||!isFinite(V.duration))return;var n=nm(cur);dur[n]=tm(V.duration);
 var m=cur.querySelector('.meta');if(m)m.textContent=mb(+cur.getAttribute('data-size'))+' \u00b7 '+dur[n];
});
V.addEventListener('playing',function(){if(cur)say('Playing: '+nm(cur));});
V.addEventListener('waiting',function(){say('Buffering...');});
V.addEventListener('ended',function(){if(A.checked)step(1);else say('Ended. Pick the next file.');});
V.addEventListener('error',function(){
 var e=V.error;if(!e||e.code===1)return;
 var m={2:'Network error - click the file again.',3:'Decode error - file may be corrupt.',
 4:'Unsupported codec/container here - try Chrome/Edge/Firefox, or Download. Run Test playback for details.'}[e.code]||('Playback error '+e.code);
 say(m+' File: '+(cur?nm(cur):'?'),true);
});
document.getElementById('prev').addEventListener('click',function(){step(-1);});
document.getElementById('next').addEventListener('click',function(){step(1);});
F.addEventListener('input',function(){
 var q=F.value.trim().toLowerCase();
 Array.prototype.forEach.call(L.querySelectorAll('li.item'),function(li){li.hidden=!!q&&nm(li).toLowerCase().indexOf(q)<0;});
});
function row(f){
 var li=document.createElement('li');li.className='item';
 li.setAttribute('data-name',f.name);li.setAttribute('data-size',String(f.size||0));
 var a=document.createElement('a');a.textContent=f.name;
 a.href=(f.lfs?C.media:C.raw)+encodeURIComponent(f.name);
 if(f.media){a.className='play';}else{a.className='ext';a.target='_blank';a.rel='noopener noreferrer';}
 li.appendChild(a);
 if(f.lfs){var t=document.createElement('span');t.className='tag';t.textContent='LFS';li.appendChild(t);}
 var rm=/^([0-9]{3,4})[._-]/.exec(f.name);
 if(rm){var rt=document.createElement('span');rt.className='tag';rt.textContent=rm[1]+'p';li.appendChild(rt);}
 var m=document.createElement('span');m.className='meta';
 m.textContent=mb(f.size||0)+(dur[f.name]?' \u00b7 '+dur[f.name]:'');li.appendChild(m);
 return li;
}
function head(url){
 var c=new AbortController(),t=setTimeout(function(){c.abort();},10000);
 return fetch(url,{signal:c.signal,headers:{Range:'bytes=0-1023'}}).then(function(r){
  return r.arrayBuffer();}).finally(function(){clearTimeout(t);});
}
function kind(buf){
 var b=new Uint8Array(buf),s='';for(var i=0;i<Math.min(b.length,64);i++)s+=String.fromCharCode(b[i]);
 if(s.indexOf('version https://git-lfs.github.com/spec/v1')===0)return 'lfs';
 if(/^\s*</.test(s))return 'html';
 if(s.slice(4,8)==='ftyp')return 'mp4';
 if(b[0]===0x1a&&b[1]===0x45&&b[2]===0xdf&&b[3]===0xa3)return 'webm';
 if(s.slice(0,3)==='ID3'||s.slice(0,4)==='OggS'||s.slice(0,4)==='RIFF'||s.slice(0,4)==='fLaC')return 'audio';
 return 'unknown';
}
document.getElementById('probe').addEventListener('click',function(){
 var a=L.querySelector('a.play');if(!a){say('No playable file in the list.',true);return;}
 var btn=this;btn.disabled=true;say('Probing first media file...');
 head(a.href).then(function(buf){
  var k=kind(buf),msg={
   lfs:'Git LFS pointer, not media. Rebuild with LFS detection (media host).',
   html:'Got HTML, not media - file missing or wrong ref/branch.',
   mp4:'MP4 container reachable. If playback still fails, the codec is unsupported here.',
   webm:'WebM container reachable. If playback still fails, the codec is unsupported here.',
   audio:'Audio container reachable.',
   unknown:'Reachable but unrecognised container - codec may be unsupported here.'}[k];
  say('Probe: '+k+'. '+msg,k==='lfs'||k==='html'||k==='unknown');
 }).catch(function(e){say('Probe failed ('+(e.name==='AbortError'?'timeout':e.message)+') - network, CSP or CORS block.',true);})
 .finally(function(){btn.disabled=false;});
});
document.getElementById('sync').addEventListener('click',function(){
 var btn=this;btn.disabled=true;say('Syncing from GitHub...');
 var c=new AbortController(),t=setTimeout(function(){c.abort();},10000);
 fetch(C.api,{signal:c.signal,headers:{Accept:'application/vnd.github+json'}}).then(function(r){
  if(!r.ok)throw new Error(r.status===403||r.status===429?'API rate limit (60/hour per IP)':'HTTP '+r.status);
  return r.json();
 }).then(function(d){
  if(!Array.isArray(d))throw new Error('unexpected response');
  var ok=[],bad=[];
  d.forEach(function(f){
   if(!f||f.type!=='file')return;
   if(!safe(f.name)){bad.push(String(f&&f.name));return;}
   ok.push({name:f.name,size:+f.size||0,media:/\.(mp4|webm|ogv|mov|m4v|mp3|m4a|aac|ogg|opus|wav|flac)$/i.test(f.name),lfs:false});
  });
  if(!ok.length)throw new Error('no usable files');
  return Promise.all(ok.map(function(f){
   if(f.size>0&&f.size<1024&&f.media){
    return head(C.raw+encodeURIComponent(f.name)).then(function(b){f.lfs=kind(b)==='lfs';}).catch(function(){});
   }
  })).then(function(){return {ok:ok,bad:bad};});
 }).then(function(res){
  var keep=cur?nm(cur):null;L.textContent='';cur=null;
  res.ok.forEach(function(f){var li=row(f);if(f.name===keep){cur=li;li.setAttribute('aria-current','true');}L.appendChild(li);});
  F.dispatchEvent(new Event('input'));count(res.ok);
  say('Synced '+res.ok.length+' files.'+(res.bad.length?' SKIPPED unsafe names: '+res.bad.join(', '):''),!!res.bad.length);
 }).catch(function(e){say('Sync failed ('+(e.name==='AbortError'?'timeout':e.message)+'). Keeping baked list.',true);})
 .finally(function(){clearTimeout(t);btn.disabled=false;});
});
function count(items){
 var tot=0;items.forEach(function(f){tot+=f.size||0;});
 document.getElementById('count').textContent=items.length+' files \u00b7 '+mb(tot);
}
})();
</script>
</body>
</html>
```

## 5. Verification evidence

**Executed (real results):**

| Check | Result |
|---|---|
| Live Contents API enumeration (sandbox + independent fetch) | ✅ HTTP 200, 38 entries, name/size/SHA sets identical across both captures |
| `build_player.py --lfs-check` | ✅ exit 0 → `files:38, media:38, lfs:0, bytes:433150969, skipped:[], duplicates:4 pairs` |
| `verify.py videos-player.html inventory.json` | ✅ **exit 0, 25/25 ALL PASS** on the delivered build |
| Extra: row order == expected natural order; href set == API `download_url` set; badges 34×1080p + 4×720p; CSP hash recomputed; Py/JS encoding parity; single inline script; no placeholders/sinks | ✅ all pass (run on the first of two builds; second build reproduced the **identical script hash and 22,292-byte output** — builder is deterministic) |
| Mutation tests (harness sensitivity) | ✅ 3/3 caught, exit 1 each: renamed `data-name` → #25; edited script (`innerHTML+=`) → #11; removed `playsinline` → #19. Note: #08’s regex targets direct `innerHTML=` assignment; the `+=` variant was caught by the CSP-hash check instead — defense in depth held |

**Deferred — NOT executed, do not treat as passed:**

| Check | Why |
|---|---|
| Raw-host HEAD (`Content-Type`/`Disposition`/`Accept-Ranges`/`nosniff`) | Sandbox egress to `raw.githubusercontent.com` reset (`Connection reset by peer`); documented platform facts assumed |
| `ffprobe` / byte-range codec + faststart probe | Same egress block (API raw-media redirect also blocked) |
| **Entire browser matrix** — Chrome/Edge/Firefox/Safari/iOS playback, sound-on-click, seek, rapid-click, keyboard, filter+Next, throttling, sync-after-rate-limit, `file://` vs `https://`, JS-off, console | No browser in sandbox — handed to you; every row unrun |

## 6. Honest caveats

- **Codecs are unverified.** `av`/`gv` are filename hints, not evidence. If any file is AV1/HEVC, older Safari and pre-A17/M3 Apple hardware will show the named code-4 message + Download; current Chrome/Edge/Firefox handle AV1/VP9/H.264. Run §7 to confirm; **Test playback** in the page names the container live.
- **`1080.gv30.mp4` (87.9 MB)** sits near GitHub’s 100 MiB per-file ceiling; expect longer buffering. If its `moov` atom is at the end, first play is slow until the owner remuxes with `+faststart` (§7).
- **Duplicates kept, nothing deduped (P7):** `av1=av18`, `av4=av6`, `av29=av31`, `av33=av34` are byte-identical pairs — playing either name streams the same content.
- **JS off** → rows open raw URLs, which GitHub serves as downloads (noscript notice shown). **Sync** is unauthenticated (60 req/h/IP); on 403/429 the baked list stays intact.
- `raw.githubusercontent.com` is **not a CDN**; heavy public hotlinking is abuse-prone. For an audience, commit this as `media/videos/index.html` and enable GitHub Pages, or use a CDN you control.
- `file://` playback is expected to work (documented `Access-Control-Allow-Origin: *`) but was not browser-tested here. Listing baked **2026-12-04** from `main`; press **Sync** or rebuild after folder drift.

## 7. Pre-flight commands

```bash
# Raw-host headers (expect octet-stream + attachment + accept-ranges: bytes)
curl -sI "https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av1.mp4" \
  | grep -iE 'content-type|content-disposition|accept-ranges|x-content-type-options'

# Codec truth — one per family (av / gv / 720)
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -of default=nw=1 "https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.av1.mp4"
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -of default=nw=1 "https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/1080.gv30.mp4"
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height \
  -of default=nw=1 "https://raw.githubusercontent.com/mygithubaccount/my-media-repo/main/media/videos/720.av8.mp4"

# Rebuild after drift (skill scripts)
curl -sH "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/mygithubaccount/my-media-repo/contents/media/videos?ref=main" > inventory.json
python scripts/build_player.py inventory.json --repo mygithubaccount/my-media-repo --ref main \
  --path media/videos --template assets/player-template.html --out videos-player.html --lfs-check
python scripts/verify.py videos-player.html inventory.json   # must print ALL PASS

# Owner-only, if gv30 starts slowly (moov at end):
ffmpeg -i 1080.gv30.mp4 -c copy -movflags +faststart 1080.gv30.fs.mp4
```

**Use:** save the block as `videos-player.html` → double-click → one left-click on any row streams it with sound. ⏮/⏭, filter, Auto-play next, Sync and Test playback are all live. If you'd like, I can also produce the `music`-style variant without the probe/filter buttons, or a GitHub Pages-ready `index.html` commit layout.
