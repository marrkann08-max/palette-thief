"""Build the blind preference study in docs/study/ from the benchmark photos.

    python benchmarks/make_study.py

For 16 photo pairs (drawn with their own seed, separate from the benchmark's) it saves the source,
the target, and the target repainted by Palette Thief and by three established methods, each at
the setting that keeps about as much structure as Palette Thief's default (see BENCHMARKS.md's
trade-off chart). docs/study/study.json lists them with the photos' credits. People then compare
two repaints at a time in docs/study/index.html without knowing which method made which;
benchmarks/study.py scores their answers.
"""
from __future__ import annotations

import json

import numpy as np
import photos
from photo_set import load_set
from PIL import Image

PAIRS, SIDE = 16, 480
METHODS = {
    "palette-thief": photos.ours(),
    "reinhard-50": photos.blend(photos.reinhard, 0.5),
    "histogram-50": photos.blend(photos.histogram_match, 0.5),
    "mkl-50": photos.blend(photos.mkl, 0.5),
}


def save(img, path):
    Image.fromarray(photos.u8(img)).save(path, quality=86)


def main():
    out = photos.ROOT / "docs" / "study"
    out.mkdir(parents=True, exist_ok=True)
    photos.SIDE = SIDE
    entries = load_set("dev")
    imgs = [photos.read(path) for _, path in entries]
    rng = np.random.default_rng(2027)
    pairs = []
    while len(pairs) < PAIRS:
        s, t = (int(x) for x in rng.choice(len(imgs), 2, replace=False))
        # Skip near-identical colour schemes: there is nothing to judge.
        if (s, t) not in pairs and photos.sliced_wasserstein(imgs[t], imgs[s]) > 8:
            pairs.append((s, t))
    items = []
    for i, (s, t) in enumerate(pairs):
        save(imgs[s], out / f"{i:02d}-source.jpg")
        save(imgs[t], out / f"{i:02d}-target.jpg")
        files = {}
        for name, fn in METHODS.items():
            save(fn(imgs[t], imgs[s]), out / f"{i:02d}-{name}.jpg")
            files[name] = f"{i:02d}-{name}.jpg"
        credit = lambda e: f"{e['title'].removeprefix('File:').rsplit('.', 1)[0]} by {e['author']} ({e['licence']})"  # noqa: E731
        items.append({"id": i, "source": f"{i:02d}-source.jpg", "target": f"{i:02d}-target.jpg", "results": files,
                      "credits": [credit(entries[s][0]), credit(entries[t][0])],
                      "pages": [entries[s][0]["page"], entries[t][0]["page"]]})
        print(f"{i + 1}/{PAIRS}", flush=True)
    (out / "study.json").write_text(json.dumps({"version": 1, "methods": list(METHODS), "items": items}, indent=1),
                                    encoding="utf-8")


if __name__ == "__main__":
    main()
