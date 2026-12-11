"""Rebuild the Sonic Browser's data from the Sonic Memorial archive, which survives as
collection 266 of the September 11 Digital Archive (github.com/chnm/911digitalarchive).

The browser (public/sm_browser.swf, Flash 6, run in Ruffle) asked the original server for
init.jsp (the list of sounds) and su2xml.jsp?su_id=N (one sound's details). This writes
static stand-ins for both, plus local copies of the audio and photos:

  public/sonic-data/sounds.xml      <sounds><su id uri duration rel_sounds keywords><title/></su>…
  public/sonic-data/su/<id>.xml     <su><description/><associated_asset …/>…</su>
  public/sonic-media/<id>.mp3, <id>-<n>.jpg

Only items the archive marks "Is Browsable" (the browser's own pool) are used, minus
radio-only permissions.
usage: uv run --with pyyaml python scripts/sonicmemorial_sonic_browser.py <911digitalarchive checkout> sonicmemorial
"""
import os, re, subprocess, sys, urllib.request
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
        dur = f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}" if secs else seconds_to_hms(media / f'{s["id"]}.mp3')
        rows.append(f'<su id="{s["id"]}" uri="sonic-media/{s["id"]}.mp3" duration="{dur}" '
                    f'rel_sounds="{",".join(map(str, related(s, sounds)))}" keywords={quoteattr(",".join(s["keywords"]))}>'
                    f'<title>{escape(s["title"])}</title></su>')
        assets = "".join(f'<associated_asset id="{n}" asset_type="image" asset_uri="/sonic-media/{s["id"]}-{n}.jpg"/>'
                         for n in range(1, len(s["photos"]) + 1))
        (data / "su" / f'{s["id"]}.xml').write_text(
            f'<su id="{s["id"]}"><description>{escape(s["description"])}</description>{assets}</su>', encoding="utf-8")
    (data / "sounds.xml").write_text("<sounds>" + "".join(rows) + "</sounds>", encoding="utf-8")
    return sounds

if __name__ == "__main__":
    s = build(*sys.argv[1:3])
    assert all("," not in k for x in s for k in x["keywords"]), "a keyword contains a comma"
    assert all(Path(sys.argv[2], "public/sonic-media", f'{x["id"]}.mp3').stat().st_size for x in s)
    print(len(s), "sounds,", sum(len(x["photos"]) for x in s), "photos")
