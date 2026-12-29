"""Build the blind preference study in docs/study/ from the benchmark's held-out test photos.

    python benchmarks/make_study.py

For 16 photo pairs it saves the source, the target, and the target repainted by Palette Thief and by
three established methods, each at the setting that keeps about as much structure as Palette Thief's
default (see BENCHMARKS.md's trade-off chart). docs/study/study.json lists them with the photos' credits.
People then compare two repaints at a time in docs/study/index.html without knowing which method made
which; benchmarks/study.py scores their answers (docs/study/PROTOCOL.md has the plan).

Stimuli come only from the test split of photo_set.json (photos never used to tune any default), drawn
with a fixed seed of their own, so the set is reproducible and independent of the benchmark's own draws.
Only the photos that are drawn are downloaded.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import photos
from photo_set import MANIFEST, download
from PIL import Image

PAIRS, SIDE, SEED, SPLIT = 16, 480, 2027, "test"
VERSION = 2   # bump whenever the stimuli change; answers record it, and the analysis refuses a mix
METHODS = {
    "palette-thief": photos.ours(),
    "reinhard-50": photos.blend(photos.reinhard, 0.5),
    "histogram-50": photos.blend(photos.histogram_match, 0.5),
    "mkl-50": photos.blend(photos.mkl, 0.5),
}


def save(img, path):
    Image.fromarray(photos.u8(img)).save(path, quality=86)


def test_photos() -> list[dict]:
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["photos"]
    return [e for e in entries if e.get("split", "dev") == SPLIT]


def load(entry: dict) -> np.ndarray:
    path = download(entry)
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise SystemExit(f"{path.name} does not match its recorded SHA-256; delete it and run again")
    return photos.read(path)


def draw_pairs(entries: list[dict], rng: np.random.Generator) -> list[tuple[int, int]]:
    """PAIRS (source, target) pairs of distinct photos; no photo is used twice in the whole study."""
    cache: dict[int, np.ndarray] = {}
    used: set[int] = set()
    pairs = []
    while len(pairs) < PAIRS:
        s, t = (int(x) for x in rng.choice(len(entries), 2, replace=False))
        if s in used or t in used:
            continue
        for i in (s, t):
            if i not in cache:
                cache[i] = load(entries[i])
        # Skip near-identical colour schemes: there is nothing to judge.
        if photos.sliced_wasserstein(cache[t], cache[s]) > 8:
            pairs.append((s, t))
            used |= {s, t}
    return pairs


def main():
    out = photos.ROOT / "docs" / "study"
    out.mkdir(parents=True, exist_ok=True)
    photos.SIDE = SIDE
    entries = test_photos()
    if len(entries) < 2 * PAIRS:
        raise SystemExit(f"photo_set.json has {len(entries)} {SPLIT} photos; the study needs {2 * PAIRS}")
    pairs = draw_pairs(entries, np.random.default_rng(SEED))
    for old in out.glob("[0-9][0-9]-*.jpg"):
        old.unlink()
    items = []
    for i, (s, t) in enumerate(pairs):
        src, tgt = load(entries[s]), load(entries[t])
        save(src, out / f"{i:02d}-source.jpg")
        save(tgt, out / f"{i:02d}-target.jpg")
        files = {}
        for name, fn in METHODS.items():
            save(fn(tgt, src), out / f"{i:02d}-{name}.jpg")
            files[name] = f"{i:02d}-{name}.jpg"
        credit = lambda e: f"{e['title'].removeprefix('File:').rsplit('.', 1)[0]} by {e['author']} ({e['licence']})"  # noqa: E731
        items.append({"id": i, "source": f"{i:02d}-source.jpg", "target": f"{i:02d}-target.jpg", "results": files,
                      "credits": [credit(entries[s]), credit(entries[t])],
                      "pages": [entries[s]["page"], entries[t]["page"]]})
        print(f"{i + 1}/{PAIRS}", flush=True)
    meta = {"version": VERSION, "split": SPLIT, "seed": SEED, "methods": list(METHODS), "items": items}
    (out / "study.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
