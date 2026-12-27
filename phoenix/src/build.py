#!/usr/bin/env python3
"""Build PHOENIX RC from OMEGA parity base (live d9a8f81 lineage; rebase to
e9e496c before any publish). Injects feature-flagged overlay; writes
docs/index.html + StockScope-Safari.html parity, manifest, SW. Never pushes."""
import hashlib, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
base = (ROOT / "base-omega.html").read_text()
css = (ROOT / "src/phoenix.css").read_text()
pure = (ROOT / "src/phoenix-pure.js").read_text()
app = (ROOT / "src/phoenix-app.js").read_text()
assert "PHOENIX app layer" not in base and "</body>" in base
html = base.replace("</style>", css + "\n</style>", 1)
html = html.replace("</body>", "<script>\n" + pure + "\n" + app + "\n</script>\n</body>", 1)
html = html.replace("<title>StockScope OMEGA", "<title>StockScope PHOENIX (Experimental/Paper)", 1)
docs = ROOT / "docs"; docs.mkdir(exist_ok=True)
(docs / "index.html").write_text(html)
(ROOT / "StockScope-Safari.html").write_text(html)
print(f"parity {len(html.encode())} bytes sha256={hashlib.sha256(html.encode()).hexdigest()}")
print("parity equal:", (docs/"index.html").read_bytes() == (ROOT/"StockScope-Safari.html").read_bytes())
manifest = {"name": "StockScope PHOENIX (Experimental/Paper)", "short_name": "StockScope",
  "description": "Experimental paper-only stock research. Original engine failed validation; not advice.",
  "id": "./", "start_url": "./", "scope": "./", "display": "standalone", "orientation": "portrait",
  "background_color": "#0b100f", "theme_color": "#0b100f", "categories": ["finance", "productivity"],
  "icons": [{"src": f"icons/{n}", "sizes": s, "type": "image/png", "purpose": p} for n, s, p in
    [("icon-192.png","192x192","any"),("icon-512.png","512x512","any"),
     ("icon-maskable-512.png","512x512","maskable"),("apple-touch-icon.png","180x180","any")]]}
(docs / "manifest.webmanifest").write_text(json.dumps(manifest, indent=2) + "\n")
(docs / "sw.js").write_text('''/* PHOENIX SW: offline shell, network-first nav, relay data never cached. */
const CACHE="stockscope-phoenix-rc1";
const SHELL=["./","./index.html","./manifest.webmanifest","./icons/icon-192.png","./icons/icon-512.png","./icons/icon-maskable-512.png","./icons/apple-touch-icon.png"];
self.addEventListener("install",e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting()));});
self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener("fetch",e=>{const u=new URL(e.request.url);
 if(e.request.method!=="GET"||u.origin!==self.location.origin)return;
 if(e.request.mode==="navigate"){e.respondWith(fetch(e.request).then(r=>{const c=r.clone();caches.open(CACHE).then(x=>x.put("./index.html",c));return r;}).catch(()=>caches.match("./index.html",{ignoreSearch:true})));return;}
 e.respondWith(caches.match(e.request,{ignoreSearch:true}).then(h=>h||fetch(e.request).then(r=>{if(r.ok){const c=r.clone();caches.open(CACHE).then(x=>x.put(e.request,c));}return r;})));});
''')
print("manifest + sw.js written")
