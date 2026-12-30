"""Shared reference fixtures: inputs and the Python package's answers, checked by both languages' tests.

    python tools/make_fixtures.py            # rewrite tests/fixtures/parity.json (after an intended change in results)

tests/test_fixtures.py checks the Python package against the file, so an accidental change in any result fails
even when both ports change together; js/parity.mjs (part of `npm test`) checks js/src/palette.js against the same
file, so the JavaScript can be tested without Python installed.

Cases are "exact" (both sides must agree to within rounding: conversions, transport plans, contrast, exports, and
transfers of pictures whose clusters are unambiguous) or "perceptual" (the two sides draw different random
numbers, so palettes and transfers of photo-like pictures must agree to within a CIEDE2000 tolerance).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from palette_thief import colour_mask, contrast_ratio, export, harmonies, palette, posterise, readable, to_ase, transfer
from palette_thief.core import _box, lab_to_rgb, rgb_to_lab, transport_plan
from palette_thief.export import FORMATS
from palette_thief.scenes import SCENES

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "parity.json"


def few() -> np.ndarray:
    """12 x 12, three flat colours and a transparent corner hiding a fourth: clusters both sides must find exactly."""
    img = np.zeros((12, 12, 4))
    img[..., 3] = 1
    img[:6, :, :3] = [0.9, 0.2, 0.1]
    img[6:, :6, :3] = [0.1, 0.3, 0.8]
    img[6:, 6:, :3] = [0.95, 0.9, 0.3]
    img[:3, :3] = [0.0, 1.0, 0.0, 0.0]
    return img


def build() -> dict:
    rng = np.random.default_rng(2026)
    rgb = rng.random((200, 3))
    wild = rng.random((200, 3)) * [120, 300, 300] - [10, 150, 150]
    colours, shares = palette(SCENES["neon"](), 5)
    image = np.round(SCENES["sunset"]()[::8, ::8] * 255) / 255   # small and 8-bit, like a real picture: both test suites read it
    u8 = np.round(image * 255).astype(int).tolist()
    f = few()
    pairs = rng.random((30, 2, 3))
    box = rng.random((7, 9, 3))
    plans = [(rng.random(n), rng.random(m), rng.random((n, m)) * 100) for n, m in [(1, 3), (4, 4), (7, 3), (10, 12)]]
    mask = np.linspace(0, 1, 144).reshape(12, 12)
    exact = {
        "rgbToLab": {"rgb": rgb.tolist(), "lab": rgb_to_lab(rgb).tolist(), "tol": 1e-9},
        "labToRgb": {"lab": wild.tolist(), "clip": lab_to_rgb(wild).tolist(), "map": lab_to_rgb(wild, gamut="map").tolist(), "tol": 1e-9},
        "contrast": {"pairs": pairs.tolist(), "ratio": [float(contrast_ratio(a, b)) for a, b in pairs],
                     "readableAA": [readable(a, b, 4.5).tolist() for a, b in pairs], "tol": 1e-9},
        "harmonies": {"colours": colours.tolist(), "out": [{k: np.asarray(v).tolist() for k, v in harmonies(c).items()} for c in colours],
                      "tol": 1e-9},
        "transportPlan": {"cases": [{"a": a.tolist(), "b": b.tolist(), "cost": c.tolist(), "plan": transport_plan(a, b, c).tolist()}
                                    for a, b, c in plans], "tol": 1e-10},
        # The same algorithm in both languages, iterating to the same tolerance; the rounding makes sums exact.
        "sinkhorn": {"cases": [{"a": a.tolist(), "b": b.tolist(), "cost": c.tolist(), "reg": reg,
                                "plan": transport_plan(a, b, c, method="sinkhorn", reg=reg).tolist()}
                               for a, b, c in plans for reg in (0.05, 0.01)], "tol": 1e-6},
        "boxMean": {"a": box.tolist(), "r": 2, "out": _box(box, 2).tolist(), "tol": 1e-12},
        # The result is made of palette colours, so it is stored as each pixel's index into them.
        "posterise": {"image8": u8, "colours": colours.tolist(), "tol": 1e-12,
                      "index": [[int(np.argmin(np.abs(colours - px).sum(1))) for px in row] for row in posterise(image, colours)]},
        "fewPalette": {"rgba": f.tolist(), "k": 6, "colours": palette(f, 6)[0].tolist(), "shares": palette(f, 6)[1].tolist(), "tol": 1e-9},
        "fewTransfer": {"rgba": f.tolist(), "colours": colours.tolist(), "shares": shares.tolist(), "tol": 1e-6, "cases": [
            {"match": match, "lightness": light, "out": transfer(f, colours, source_shares=shares, match=match, lightness=light,
                                                                  smooth=False)[..., :3].tolist()}
            for match in ("transport", "sinkhorn", "rank") for light in (0, 0.5, 1)]},
        "maskedTransfer": {"rgba": f.tolist(), "colours": colours.tolist(), "shares": shares.tolist(), "mask": mask.tolist(),
                           "out": transfer(f, colours, source_shares=shares, smooth=False, mask=mask)[..., :3].tolist(), "tol": 1e-6},
        "colourMask": {"rgb": rgb.tolist(), "colour": colours[0].tolist(), "tolerance": 12, "softness": 8,
                       "out": colour_mask(rgb.reshape(-1, 1, 3), colours[0], 12, 8).reshape(-1).tolist(), "tol": 1e-5},
        "exports": {"colours": colours.tolist(), "shares": shares.tolist(), "name": "test",
                    "out": {fmt: export(colours, shares, fmt, name="test") for fmt in FORMATS}},
        "ase": {"colours": colours.tolist(), "name": "test", "hex": to_ase(colours, "test").hex()},
    }
    perceptual = {
        # Pictures in 8-bit integers (divide by 255): the tolerance is far above one 8-bit step.
        "palette": {"image8": u8, "k": 5, "colours": palette(image, 5)[0].tolist(), "maxDeltaE": 1.5},
        "transfer": {"image8": u8, "colours": colours.tolist(), "maxDeltaE": 1.5, "cases": [
            {"options": {"smooth": s, "strength": st},
             "out8": np.round(transfer(image, colours, smooth=s, strength=st) * 255).astype(int).tolist()}
            for s, st in [(True, 1), (False, 1), (True, 0.5)]]},
    }
    return {"about": "Inputs and Palette Thief's answers; written by tools/make_fixtures.py, checked by tests/test_fixtures.py "
                     "and js/parity.mjs.", "exact": exact, "perceptual": perceptual}


def _round(x):
    if isinstance(x, float):
        return float(f"{x:.15g}")
    if isinstance(x, list):
        return [_round(v) for v in x]
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    return x


if __name__ == "__main__":
    OUT.write_text(json.dumps(_round(build()), separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KiB)")
