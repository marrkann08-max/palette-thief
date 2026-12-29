"""Choose the benchmark's photo set from Wikimedia Commons, once, and freeze it in photo_set.json.

    python benchmarks/photo_set.py            # build photo_set.json (about 10 minutes, it pauses between requests)
    python benchmarks/photo_set.py --check    # download every photo in photo_set.json and check its SHA-256
    python benchmarks/photo_set.py --grow 1000  # add a held-out test set, up to 1,000 photos in all (about an hour)

Splits. The first 100 photos are the development set: every default in Palette Thief was tuned while looking
at results on them. The rest are the test set, added later and never used to tune anything; BENCHMARKS.md
reports the two separately, and the test set is the one to believe.

The candidates are Commons "Quality images" (photos the community has reviewed for sharpness,
exposure and noise) whose licence is public domain or CC0, so they can be downloaded and
reprocessed by anyone, with no attribution or share-alike terms on the results. Each file's
licence is read from Commons' own metadata, not from the search filter, and recorded with
the author and page link.

The pick is a random sample, so it covers whatever Commons has: landscapes, people, food,
buildings, animals, night scenes, objects. To keep one photographer or one photo shoot from
dominating, there are at most three photos per author, and black-and-white photos are left
out because a palette of greys says little about colour.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "photo_set.json"
# Where downloaded photos live. PALETTE_PHOTOS can name other folders (separated by os.pathsep, ";" on Windows),
# for example a copy shared between checkouts; photos are looked for in each, and new downloads go to the first.
PHOTO_DIRS = [Path(d) for d in os.environ.get("PALETTE_PHOTOS", "").split(os.pathsep) if d] or [HERE / ".photos"]
CACHE = PHOTO_DIRS[0] / "commons"
API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "palette-benchmark/0.2 (research script; contact via the project repository)"}
SEARCH = "haslicense:unrestricted filemime:image/jpeg incategory:Quality_images"
LICENCES = {"cc0": "CC0", "pd": "Public domain"}
WIDTH = 1280          # thumbnails this wide are downloaded; the benchmark scores them at 512 pixels across
WANT = 100
PER_AUTHOR = 3
PAUSE = 1.5           # seconds between requests to Commons


def get(url: str, params: dict | None = None, tries: int = 6) -> bytes:
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 15 * (attempt + 1)
            print(f"  Commons said {e.code}; waiting {wait} s", file=sys.stderr)
            time.sleep(wait)
    raise AssertionError("unreachable")


def api(**params) -> dict:
    params.update(action="query", format="json", formatversion=2)
    return json.loads(get(API, params))


def plain(text: str) -> str:
    """Commons metadata fields are HTML; keep the words."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def search_titles(n: int) -> list[str]:
    titles, offset = [], 0
    while len(titles) < n:
        d = api(list="search", srsearch=SEARCH, srnamespace=6, srlimit=500, sroffset=offset, srsort="random", srinfo="")
        batch = [hit["title"] for hit in d["query"]["search"]]
        if not batch:
            break
        titles += [t for t in batch if t not in titles]
        offset += len(batch)
    return titles[:n]


def details(titles: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(titles), 20):
        params = dict(titles="|".join(titles[i:i + 20]), prop="imageinfo", iiprop="url|size|extmetadata",
                      iiurlwidth=WIDTH, iiextmetadatafilter="License|LicenseShortName|Artist|ObjectName")
        pages: dict[str, dict] = {}
        while True:
            d = api(**params)
            for p in d["query"]["pages"]:
                if "imageinfo" in p:
                    pages[p["title"]] = p
            if "continue" not in d:
                break
            params.update(d["continue"])
        out += [pages[t] for t in titles[i:i + 20] if t in pages]
        print(f"  details for {len(out)} files", file=sys.stderr)
    return out


def colourful(path: Path) -> bool:
    img = Image.open(path).convert("RGB")
    img.thumbnail((128, 128))
    a = np.asarray(img, dtype=float)
    chroma = a.max(axis=2) - a.min(axis=2)
    return float(chroma.mean()) > 12


def cached(name: str, sub: str = "commons") -> Path:
    """The first copy of ``name`` in the photo folders, or where a download of it should go."""
    for d in PHOTO_DIRS:
        if (d / sub / name).exists():
            return d / sub / name
    return PHOTO_DIRS[0] / sub / name


def download(entry: dict) -> Path:
    path = cached(entry["file"])
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(get(entry["url"]))
    return path


def build() -> None:
    titles = search_titles(600)
    print(f"{len(titles)} candidates", file=sys.stderr)
    chosen, authors = [], Counter()
    for p in details(titles):
        ii = p["imageinfo"][0]
        meta = ii.get("extmetadata", {})
        licence = meta.get("License", {}).get("value", "")
        author = plain(meta.get("Artist", {}).get("value", "")) or "unknown"
        if licence not in LICENCES or authors[author] >= PER_AUTHOR:
            continue
        if min(ii["width"], ii["height"]) < 800 or not 0.4 <= ii["width"] / ii["height"] <= 2.5:
            continue
        entry = {
            "file": re.sub(r"[^A-Za-z0-9._-]+", "_", p["title"].removeprefix("File:"))[-90:],
            "title": p["title"],
            "page": ii["descriptionurl"],
            "url": ii["thumburl"],
            "author": author[:120],
            "licence": LICENCES[licence],
        }
        path = download(entry)
        try:
            ok = colourful(path)
        except OSError:
            ok = False
        if not ok:
            path.unlink(missing_ok=True)
            continue
        entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        chosen.append(entry)
        authors[author] += 1
        print(f"  {len(chosen):3d}  {entry['title'][:70]}", file=sys.stderr)
        if len(chosen) == WANT:
            break
    chosen.sort(key=lambda e: e["title"])
    MANIFEST.write_text(json.dumps({"source": "Wikimedia Commons, Quality images, public domain or CC0", "search": SEARCH,
                                    "thumbnail_width": WIDTH, "photos": chosen}, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(f"wrote {len(chosen)} photos to {MANIFEST}", file=sys.stderr)


def grow(total: int, width: int = 960) -> None:
    """Add photos, marked as the held-out test set, until the manifest has `total`. Existing entries are kept."""
    global WIDTH
    WIDTH = width  # the test set is downloaded smaller: it is scored at 512 pixels across, like the rest
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    photos = manifest["photos"]
    for e in photos:
        e.setdefault("split", "dev")
    seen = {e["title"] for e in photos}
    authors = Counter(e["author"] for e in photos)
    want = total - len(photos)
    titles = [t for t in search_titles(want * 20 + 2000) if t not in seen]
    print(f"{len(titles)} new candidates for {want} photos", file=sys.stderr)
    added = 0
    for i in range(0, len(titles), 100):
        for p in details(titles[i:i + 100]):
            ii = p["imageinfo"][0]
            meta = ii.get("extmetadata", {})
            licence = meta.get("License", {}).get("value", "")
            author = plain(meta.get("Artist", {}).get("value", "")) or "unknown"
            if licence not in LICENCES or authors[author[:120]] >= PER_AUTHOR or "thumburl" not in ii:
                continue
            if min(ii["width"], ii["height"]) < 800 or not 0.4 <= ii["width"] / ii["height"] <= 2.5:
                continue
            entry = {"file": re.sub(r"[^A-Za-z0-9._-]+", "_", p["title"].removeprefix("File:"))[-90:], "title": p["title"],
                     "page": ii["descriptionurl"], "url": ii["thumburl"], "author": author[:120],
                     "licence": LICENCES[licence], "split": "test"}
            if any(e["file"].lower() == entry["file"].lower() for e in photos):
                continue   # file systems that ignore case would serve the other photo under this name
            try:
                path = download(entry)
                ok = colourful(path)
            except (OSError, urllib.error.HTTPError):
                ok = False
                path = cached(entry["file"])
            if not ok:
                path.unlink(missing_ok=True)
                continue
            entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            photos.append(entry)
            authors[entry["author"]] += 1
            added += 1
            if added % 25 == 0:
                print(f"  {len(photos)} photos", file=sys.stderr)
                save(manifest)
            if added == want:
                break
        if added == want:
            break
    save(manifest)
    print(f"{len(photos)} photos: {sum(e['split'] == 'dev' for e in photos)} development, {sum(e['split'] == 'test' for e in photos)} test",
          file=sys.stderr)


def save(manifest: dict) -> None:
    manifest["photos"].sort(key=lambda e: (e.get("split", "dev") != "dev", e["title"]))
    manifest["splits"] = {"dev": "the first 100; defaults were tuned on these", "test": "held out; never used for tuning"}
    MANIFEST.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def load_set(split: str | None = None) -> list[tuple[dict, Path]]:
    """Every photo in photo_set.json, downloaded if needed and checked against its SHA-256."""
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["photos"]
    for key, fold in (("file", str.lower), ("sha256", str)):
        seen = Counter(fold(e[key]) for e in entries)
        if dupes := [k for k, v in seen.items() if v > 1]:
            raise SystemExit(f"photo_set.json lists the same {key} more than once: {dupes}")
    out = []
    for e in entries:
        if split and e.get("split", "dev") != split:
            continue
        path = download(e)
        if hashlib.sha256(path.read_bytes()).hexdigest() != e["sha256"]:
            raise SystemExit(f"{path.name} does not match its recorded SHA-256. Delete it and run again; if it still does not "
                             f"match, Commons has re-rendered the thumbnail and photo_set.json needs rebuilding.")
        out.append((e, path))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="download and check the photos already in photo_set.json")
    ap.add_argument("--grow", type=int, metavar="N", help="add held-out test photos until there are N in all")
    args = ap.parse_args()
    if args.check:
        print(f"{len(load_set())} photos, all match", file=sys.stderr)
    elif args.grow:
        grow(args.grow)
    else:
        build()
