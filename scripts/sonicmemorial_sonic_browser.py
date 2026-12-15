"""Rebuild the Sonic Browser's data from the Sonic Memorial archive, which survives as
collection 266 of the September 11 Digital Archive (github.com/chnm/911digitalarchive).

The browser (public/sm_browser.swf, Flash 6, run in Ruffle) asked the original server for
init.jsp (the list of sounds) and su2xml.jsp?su_id=N (one sound's details). This writes
static stand-ins for both, plus local copies of the audio and photos:

  public/sonic-data/sounds.xml      <sounds><su id uri duration rel_sounds keywords><title/></su>…
  public/sonic-data/su/<id>.xml     <su><description/><associated_asset …/>…</su>
  public/sonic-media/<id>.mp3, <id>-<n>.jpg
  public/sm_recordings.html         the same recordings as an ordinary page: the accessible
                                    alternative to the browser, which is mouse-only

Photo alt text in sm_recordings.html is kept across rebuilds (the archive has none; fill it
with utils/alt-text).

Only items the archive marks "Is Browsable" (the browser's own pool) are used, minus
radio-only permissions.
usage: uv run --with pyyaml python scripts/sonicmemorial_sonic_browser.py <911digitalarchive checkout> sonicmemorial
"""
import html, os, re, subprocess, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import yaml

ARCHIVE = "https://911digitalarchive.org"

def field(meta, name):  # values of one 'Sonic Memorial: …' or Dublin Core field
    vals = (meta.get("item_type_metadata") or {}).get(f"Sonic Memorial: {name}") or (meta.get("dublin_core") or {}).get(name) or []
    return [str(v["text"]).strip() for v in vals]

def files(meta):
    for f in meta.get("files") or []:
        if f.get("url"): yield f["url"], (f.get("original_filename") or "").strip()

def items(repo):
    for d in sorted(Path(repo, "content", "items").iterdir()):
        p = d / "index.md"
        if not p.exists(): continue
        meta = yaml.safe_load(re.match(r"---\n(.*?)\n---\n", p.read_text(encoding="utf-8"), re.S).group(1))
        if "266" not in map(str, meta.get("collections") or []) or field(meta, "Is Browsable") != ["t"] or field(meta, "Permission") == ["radio"]:
            continue
        fs = list(files(meta))
        # The 2014 import marks every file audio/mpeg; photos are told apart by name, and
        # every non-photo file is an MP3 whatever its name says (checked by magic bytes).
        audio = [u for u, n in fs if not n.lower().endswith((".jpg", ".jpeg"))]
        yield dict(id=int(d.name), title=field(meta, "Title")[0], description=" ".join(" ".join(field(meta, "Description")).split()),
                   duration=(field(meta, "Duration") or ["00:00:00"])[0], keywords=field(meta, "Keyword"),
                   source=(field(meta, "Source Type") or [""])[0],
                   audio=audio[0], photos=[u for u, n in fs if n.lower().endswith((".jpg", ".jpeg"))][:3])

def fetch(job):
    url, dest = job
    if dest.exists() and dest.stat().st_size: return
    with urllib.request.urlopen(ARCHIVE + url, timeout=120) as r: data = r.read()
    dest.with_suffix(".part").write_bytes(data); dest.with_suffix(".part").replace(dest)

def seconds_to_hms(path):
    out = subprocess.run(["afinfo", str(path)], capture_output=True, text=True).stdout
    s = round(float(re.search(r"estimated duration: ([\d.]+)", out).group(1)))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"

def related(x, sounds):  # the four sounds sharing the most keywords
    score = lambda y: len(set(x["keywords"]) & set(y["keywords"]))
    others = sorted((y for y in sounds if y is not x and score(y)), key=lambda y: (-score(y), y["id"]))
    return [y["id"] for y in others[:4]]

def build(repo, site):
    pub = Path(site, "public"); media = pub / "sonic-media"; data = pub / "sonic-data"
    for d in (media, data / "su"): d.mkdir(parents=True, exist_ok=True)
    sounds = list(items(repo))
    jobs = [(s["audio"], media / f'{s["id"]}.mp3') for s in sounds]
    jobs += [(u, media / f'{s["id"]}-{n}.jpg') for s in sounds for n, u in enumerate(s["photos"], 1)]
    with ThreadPoolExecutor(6) as ex: list(ex.map(fetch, jobs))
    rows = []
    for s in sounds:
        d = s["duration"]  # PyYAML reads unquoted 00:01:02 as base-60 seconds (62)
        secs = int(d) if d.isdigit() else sum(int(x) * 60 ** i for i, x in enumerate(reversed(d.split(":"))))
        dur = s["dur"] = f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}" if secs else seconds_to_hms(media / f'{s["id"]}.mp3')
        rows.append(f'<su id="{s["id"]}" uri="sonic-media/{s["id"]}.mp3" duration="{dur}" '
                    f'rel_sounds="{",".join(map(str, related(s, sounds)))}" keywords={quoteattr(",".join(s["keywords"]))}>'
                    f'<title>{escape(s["title"])}</title></su>')
        assets = "".join(f'<associated_asset id="{n}" asset_type="image" asset_uri="/sonic-media/{s["id"]}-{n}.jpg"/>'
                         for n in range(1, len(s["photos"]) + 1))
        (data / "su" / f'{s["id"]}.xml').write_text(
            f'<su id="{s["id"]}"><description>{escape(s["description"])}</description>{assets}</su>', encoding="utf-8")
    (data / "sounds.xml").write_text("<sounds>" + "".join(rows) + "</sounds>", encoding="utf-8")
    listing(sounds, pub / "sm_recordings.html")
    return sounds

SOURCES = [("vmail", "Voicemails"), ("interview", "Interviews"), ("archival", "Archival recordings"),
           ("radio", "Radio"), ("music", "Music")]

def listing(sounds, page):
    e = lambda s: html.escape(s, quote=True)
    old = page.read_text(encoding="utf-8") if page.exists() else ""
    alts = {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'<img src="([^"]+)" alt="([^"]*)"', old)}
    slug = lambda k: "topic-" + re.sub(r"[^a-z0-9]+", "-", k.lower()).strip("-")
    short = lambda d: re.sub(r"^0:0?", "", d) if d.startswith("0:") else d
    topics = sorted({k for s in sounds for k in s["keywords"]}, key=str.lower)
    out = []
    for k in topics:
        hits = sorted((s for s in sounds if k in s["keywords"]), key=lambda s: s["title"].lower())
        out.append(f'<details id="{slug(k)}"><summary>{e(k)} ({len(hits)})</summary><ul>'
                   + "".join(f'<li><a href="#su-{s["id"]}">{e(s["title"])}</a></li>' for s in hits) + "</ul></details>")
    groups = SOURCES + [(x, x.title() or "Other") for x in sorted({s["source"] for s in sounds} - {k for k, _ in SOURCES})]
    for key, label in groups:
        group = sorted((s for s in sounds if s["source"] == key), key=lambda s: s["title"].lower())
        if not group: continue
        out.append(f'<h2 id="{key or "other"}">{label} ({len(group)})</h2>')
        for s in group:
            photos = "".join(f'<img src="sonic-media/{s["id"]}-{n}.jpg" alt="{e(alts.get(f"sonic-media/{s["id"]}-{n}.jpg", ""))}" loading="lazy">'
                             for n in range(1, len(s["photos"]) + 1))
            out.append(f'<article class="sb-item" id="su-{s["id"]}"><h3>{e(s["title"])}</h3>'
                       f'<audio controls preload="none" src="sonic-media/{s["id"]}.mp3" aria-label="{e(s["title"])} [{short(s["dur"])}]"></audio>'
                       f'<p>{e(s["description"])}</p>'
                       + (f'<div class="sb-photos">{photos}</div>' if photos else "")
                       + f'<p class="sb-meta">{short(s["dur"])} · Topics: {e(", ".join(s["keywords"]))} · '
                       f'<a href="{ARCHIVE}/items/{s["id"]}/">In the September 11 Digital Archive</a></p></article>')
    body = "\n".join(out)
    page.write_text(TEMPLATE.replace("{count}", str(len(sounds))).replace("{topics}", str(len(topics))).replace("{body}", body), encoding="utf-8")

TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sonic Browser Recordings | The Sonic Memorial Project</title>
<link rel="stylesheet" href="../styles.css" type="text/css">
<link rel="stylesheet" href="../a11y.css" type="text/css">
<style>
  .sb-list { max-width: 720px; font: 15px/1.5 Arial, Helvetica, sans-serif; }
  .sb-list h2 { margin-top: 2em; }
  .sb-item { border-top: 1px solid #3a5aa8; padding: 1em 0; }
  .sb-item h3 { margin: 0 0 .5em; font-size: 17px; }
  .sb-item audio { display: block; width: 100%; max-width: 420px; }
  .sb-photos { display: flex; flex-wrap: wrap; gap: 8px; }
  .sb-photos img { max-width: 230px; height: auto; }
  .sb-meta { font-size: 13px; color: #d7def2; }
  .sb-list details { margin: .25em 0; }
  .sb-list summary { cursor: pointer; }
</style>
</head>
<body bgcolor="#012666" text="#FFFFFF" link="#FF9933" vlink="#FF9933">
<a class="skip-link" href="#content">Skip to content</a>
<div class="notice" style="font-size: 12px; display: flex; align-items: center; background-color: #f8f8f8; padding: 10px; border: 1px solid #ddd; margin-bottom: 0;">
    <a href="https://rrchnm.org" target="_blank" rel="noopener"><img src="../images/nav/rrchnm_logo.png" alt="RRCHNM Logo" style="height: 30px; margin-right: 15px;"/></a>
    <div>This is a static copy of the final website maintained by the <a href="https://rrchnm.org" target="_blank" rel="noopener">Roy Rosenzweig Center for History and New Media</a>.</div>
</div>
<div class="sm-page sb-list">
<p><a href="../index.html"><img src="../images/sub_logo.gif" width="291" height="21" alt="The Sonic Memorial Project home"></a></p>
<h1 id="content" tabindex="-1">Sonic Browser Recordings</h1>
<p>These are the {count} recordings in the <a href="sm_browser.html">Sonic Browser</a>, listed here so they can be
played without a mouse. They come from the Sonic Memorial archive in the
<a href="https://911digitalarchive.org/collections/266/">September 11 Digital Archive</a>, which holds the full
descriptions and contributor details. None has a transcript.</p>
<h2>Topics</h2>
<p>The {topics} topics the project gave the recordings. Open one to see its recordings.</p>
{body}
<p><a href="../index.html">Back to the Sonic Memorial home page</a></p>
</div>
</body>
</html>
"""

if __name__ == "__main__":
    s = build(*sys.argv[1:3])
    assert all("," not in k for x in s for k in x["keywords"]), "a keyword contains a comma"
    assert all(Path(sys.argv[2], "public/sonic-media", f'{x["id"]}.mp3').stat().st_size for x in s)
    print(len(s), "sounds,", sum(len(x["photos"]) for x in s), "photos")
