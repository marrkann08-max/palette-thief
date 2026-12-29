"""How well does palette(k="auto") find the number of colours in a picture?

    python benchmarks/auto_k.py

Test pictures are made with a known number of colours (2 to 10), each pair at least 12 apart by
CIEDE2000 (clearly different to a person), in patches of random sizes, with sensor-like noise
(RGB standard deviation 0.02 or 0.03); half the sets lean dark, where CIELAB exaggerates noise.
Three ways of choosing k are scored on how often they find the true count:

- the knee of the palette's error curve (Kneedle, Satopää et al. 2011), the usual "elbow method";
- the elbow by gain: stop when one more colour cuts the error by less than 15%;
- Palette Thief's choose_k: cluster into 12 and merge colours closer than 0.06 in OKLab.

It also reports what choose_k picks on the 100 benchmark photos. Writes the README block
<!-- photos:auto-k -->.
"""
from __future__ import annotations

import numpy as np
import photos
from photo_set import load_set

from palette_thief.core import _sq_dists, choose_k, ciede2000, kmeans, rgb_to_lab, sample_pixels

TRIALS = 6


def knee(ks, errs):
    x = (ks - ks[0]) / (ks[-1] - ks[0])
    y = (errs - errs[-1]) / max(errs[0] - errs[-1], 1e-9)
    return int(ks[np.argmax((1 - x) - y)])


def error_curve(img, k_max=12):
    x = rgb_to_lab(sample_pixels(img, 6000))
    ks = np.arange(1, k_max + 1)
    return ks, np.array([np.sqrt(_sq_dists(x, kmeans(x, k)[0]).min(1)).mean() for k in ks])


def by_gain(ks, errs, ratio=0.85):
    for k, e, e_next in zip(ks, errs, errs[1:]):
        if e_next > ratio * e:
            return int(k)
    return int(ks[-1])


def make(rng, true_k, noise):
    while True:
        cols = rng.random((true_k, 3)) ** rng.choice([1, 2])
        lab = rgb_to_lab(cols)
        d = ciede2000(lab[:, None], lab[None])
        np.fill_diagonal(d, 99)
        if d.min() > 12:
            break
    labels = rng.choice(true_k, size=(12, 12), p=rng.dirichlet(np.ones(true_k) * 3))
    labels.flat[:true_k] = np.arange(true_k)
    return np.clip(cols[np.kron(labels, np.ones((8, 8), int))] + rng.normal(0, noise, (96, 96, 3)), 0, 1)


def main():
    rng = np.random.default_rng(0)
    cases = [(k, make(rng, k, noise)) for noise in (0.02, 0.03) for k in range(2, 11) for _ in range(TRIALS)]
    truth = np.array([k for k, _ in cases])
    found = {"Knee of the error curve (Kneedle)": [], "Elbow by gain (< 15% better)": [], "**Palette Thief `choose_k`**": []}
    for i, (_, img) in enumerate(cases):
        ks, errs = error_curve(img)
        found["Knee of the error curve (Kneedle)"].append(knee(ks, errs))
        found["Elbow by gain (< 15% better)"].append(by_gain(ks, errs))
        found["**Palette Thief `choose_k`**"].append(choose_k(img))
        print(f"{i + 1}/{len(cases)}", end="\r", flush=True)
    rows = ["| Method | Exact count | Within one | Mean error (colours) |", "| --- | --- | --- | --- |"]
    for name, ks in found.items():
        err = np.abs(np.array(ks) - truth)
        rows.append(f"| {name} | {np.mean(err == 0):.0%} | {np.mean(err <= 1):.0%} | {err.mean():.2f} |")
    photos.SIDE = 512
    chosen = [choose_k(photos.read(path)) for _, path in load_set("dev")]
    counts = np.bincount(chosen, minlength=13)
    spread = ", ".join(f"{k}: {counts[k]}" for k in range(1, 13) if counts[k])
    rows += ["", f"On {len(cases)} test pictures ({TRIALS} for each true count from 2 to 10, at two noise levels). "
             f"On the 100 benchmark photos, `choose_k` picks a median of {int(np.median(chosen))} colours "
             f"(photos per count: {spread})."]
    print("\n".join(rows))
    photos.fill_readme({"auto-k": rows})


if __name__ == "__main__":
    main()
