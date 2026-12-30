"""Gamut mapping against clipping, on the colours recolouring actually pushes off screen.

    python benchmarks/gamut.py

Repaints 100 pairs of the development photos (the pairs photos.py used before the test split), catches each repaint's colours just
before they are turned back into RGB, and keeps those a screen can't show. Each is then brought
into range twice, by clipping each channel and by CSS Color 4's gamut mapping, and compared with
the colour that was asked for: how far its hue moved (CIELAB's ΔH*, which weighs a turn by how
colourful the colour is, so a near-grey's meaningless angle doesn't count), how far its lightness
moved (ΔL*), and its overall difference (CIEDE2000). Writes the table into BENCHMARKS.md between the
<!-- photos:gamut --> markers.
"""
from __future__ import annotations

import sys

import numpy as np
import photos
from photo_set import load_set

import palette_thief.core as core
import palette_thief.core.recolour as recolour
from palette_thief import palette


def ci(values, reps=2000):
    v = np.asarray(values, dtype=float)
    means = v[np.random.default_rng(1).integers(0, len(v), (reps, len(v)))].mean(1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return v.mean(), (hi - lo) / 2


def asked_for(target, colours, shares, lightness):
    """The Lab colours transfer wants to show, before any clipping or mapping."""
    caught, real = [], core.lab_to_rgb

    def spy(lab, gamut="clip"):
        caught.append(np.array(lab, dtype=np.float64).reshape(-1, 3))
        return real(lab, gamut)

    recolour.lab_to_rgb = spy   # where transfer looks it up
    try:
        core.transfer(target, colours, source_shares=shares, lightness=lightness)
    finally:
        recolour.lab_to_rgb = real
    return np.concatenate(caught)


def hue_difference(lab1, lab2):
    """CIELAB ΔH*: the part of the difference that is hue, in the same units as ΔE."""
    c1, c2 = np.hypot(lab1[:, 1], lab1[:, 2]), np.hypot(lab2[:, 1], lab2[:, 2])
    return np.sqrt(np.maximum(((lab1 - lab2) ** 2).sum(1) - (lab1[:, 0] - lab2[:, 0]) ** 2 - (c1 - c2) ** 2, 0))


def scores(lab):
    """Share off screen, and per method the mean ΔH*, ΔL* and CIEDE2000 over the out-of-gamut colours."""
    lin = core._lab_to_linear(lab)
    off = np.any((lin < -1e-7) | (lin > 1 + 1e-7), 1)
    lab, lin = lab[off], lin[off]
    lab[:, 0] = np.clip(lab[:, 0], 0, 100)
    out = {}
    for name, got in (("clip", np.clip(lin, 0, 1)), ("map", core._map_into_gamut(lin))):
        got_lab = core.rgb_to_lab(core._encode(got.copy()))
        out[name] = (hue_difference(lab, got_lab).mean(), np.abs(got_lab[:, 0] - lab[:, 0]).mean(),
                     core.ciede2000(lab, got_lab).mean())
    return off.mean(), out


def main():
    photos_ = [photos.read(path) for _, path in load_set("dev")]
    n = len(photos_)
    pairs, rng = [], np.random.default_rng(0)   # the pairs photos.py used on the 100 development photos
    while len(pairs) < 100:
        s, t = (int(x) for x in rng.choice(n, 2, replace=False))
        if (s, t) not in pairs:
            pairs.append((s, t))
    rows = []
    for lightness in (0.5, 1.0):
        share, res = [], {"clip": [], "map": []}
        for i, (s, t) in enumerate(pairs):
            colours, shares = palette(photos_[s], 6)
            frac, sc = scores(asked_for(photos_[t], colours, shares, lightness))
            share.append(frac)
            if frac > 0:
                for m in res:
                    res[m].append(sc[m])
            print(f"lightness {lightness}: pair {i + 1}/100, {frac:.1%} off screen", file=sys.stderr)
        sm, sh = ci(share)
        clip, mapped = np.array(res["clip"]), np.array(res["map"])
        for m, label, v in (("clip", "Clip each channel (0.1)", clip), ("map", "**Gamut mapping (CSS Color 4, the default)**", mapped)):
            cells = [f"{a:.2f} ± {b:.2f}" for a, b in (ci(v[:, j]) for j in range(3))]
            wins = [f"{(mapped[:, j] < clip[:, j]).mean():.0%}" if m == "map" else "" for j in range(3)]
            cells = [f"{c} ({w} of pairs better)" if w else c for c, w in zip(cells, wins)]
            rows.append(f"| {lightness:g} | {sm:.1%} ± {sh:.1%} | {label} | " + " | ".join(cells) + " |")
    table = ["| Lightness | Pixels off screen | Method | Hue moved, ΔH* ↓ | Lightness moved, ΔL* ↓ | CIEDE2000 ↓ |",
             "| --- | --- | --- | --- | --- | --- |", *rows]
    print("\n".join(table))
    photos.fill_readme({"gamut": table})


if __name__ == "__main__":
    main()
