"""Cross-platform determinism: the same inputs give the same answers on every OS and CPU.

tests/fixtures/compat/determinism.json holds the answers computed on one machine (Windows, x86-64). CI on Linux, macOS
and ARM compares its own answers with them. Answers are compared as arrays (not hashes), within tolerances that allow
last-bit differences between maths libraries but not a different result:

- float64 paths (conversions, transport plans, unsmoothed transfers, palette colours): 1e-9 absolute (values are
  stored to 12 significant digits, within 1e-10 of the float64 answers, which are all below 1000);
- CIEDE2000: 1e-7, because its hue and chroma terms (atan2, square roots of chroma near zero) magnify the maths
  libraries' last-bit differences about a millionfold near neutral colours (8.9e-9 seen between Windows and Linux);
- the smoothed transfer, which works in float32: 1e-5;
- discrete answers (palette sizes, which palette colour each posterised pixel took): exactly.

A palette or a transfer that differs by more did something different (k-means took another turn), which is what
this test is for. After an intended change in results, rewrite the file: python tools/make_determinism.py.
"""
import json
import platform
from pathlib import Path

import numpy as np
import pytest

from palette_thief import (
    ciede2000,
    harmonies,
    lab_to_rgb,
    oklab_to_rgb,
    palette,
    posterise,
    readable,
    rgb_to_lab,
    rgb_to_oklab,
    transfer,
    transport_plan,
)

COMPAT = Path(__file__).resolve().parent / "fixtures" / "compat"
FILE = COMPAT / "determinism.json"
TOL = {"float64": 1e-9, "metric": 1e-7, "float32": 1e-5, "exact": 0.0}


def _inputs():
    """Inputs made from stored data and whole numbers only (no maths library calls), so they are the same everywhere."""
    picture = np.load(COMPAT / "picture.npy")                    # 20 x 24 RGBA float64
    levels = np.arange(9) * 255 // 8 / 255
    grid = np.stack(np.meshgrid(levels, levels, levels, indexing="ij"), -1).reshape(-1, 3)
    lin = np.arange(60, dtype=float)
    wild = np.stack([(lin * 37) % 121 - 10, (lin * 53) % 301 - 150, (lin * 71) % 301 - 150], -1)
    ok = np.stack([(lin % 11) / 10, ((lin * 7) % 21 - 10) / 25, ((lin * 13) % 21 - 10) / 25], -1)
    colours = np.array([[0.894, 0.341, 0.180], [0.5, 0.5, 0.5], [0.0, 0.2, 1.0], [0.95, 0.85, 0.3], [0.12, 0.125, 0.13]])
    shares = np.array([0.4, 0.25, 0.2, 0.1, 0.05])
    a = (np.arange(7) * 5 % 7 + 1) / 28
    b = (np.arange(5) * 3 % 5 + 1) / 15
    cost = ((np.arange(35).reshape(7, 5) * 17) % 23).astype(float)
    return picture, grid, wild, ok, colours, shares, (a, b, cost)


def outputs() -> dict:
    """Every answer checked, as {name: (tolerance kind, array)}."""
    picture, grid, wild, ok, colours, shares, (a, b, cost) = _inputs()
    out = {
        "rgb_to_lab": ("float64", rgb_to_lab(grid)),
        "lab_to_rgb_clip": ("float64", lab_to_rgb(wild)),
        "lab_to_rgb_map": ("float64", lab_to_rgb(wild, gamut="map")),
        "rgb_to_oklab": ("float64", rgb_to_oklab(grid)),
        "oklab_to_rgb": ("float64", oklab_to_rgb(ok)),
        "ciede2000": ("metric", ciede2000(rgb_to_lab(grid[:-1]), rgb_to_lab(grid[1:]))),
        "plan_exact": ("float64", transport_plan(a, b, cost)),
        "plan_sinkhorn": ("float64", transport_plan(a, b, cost, method="sinkhorn", reg=0.05)),
        "plan_unbalanced": ("float64", transport_plan(a, b, cost, method="unbalanced", reg=0.05, reg_m=0.5)),
        "plan_partial": ("float64", transport_plan(a, b, cost, method="partial", mass=0.6)),
        "readable": ("float64", np.array([readable(c, bg, r) for c in colours for bg in colours[::2] for r in (3.0, 4.5, 7.0)])),
        "harmonies": ("float64", np.concatenate([np.concatenate(list(harmonies(c).values())) for c in colours])),
    }
    for space in ("lab", "oklab"):
        for k in (3, 6, "auto"):
            c, s = palette(picture, k, space=space, seed=1)
            out[f"palette_{space}_{k}_size"] = ("exact", np.array([len(c)]))
            out[f"palette_{space}_{k}_colours"] = ("float64", c)
            out[f"palette_{space}_{k}_shares"] = ("float64", s)
    for match in ("transport", "sinkhorn", "rank", "unbalanced", "partial"):
        out[f"transfer_{match}"] = ("float64", transfer(picture, colours, source_shares=shares, match=match, smooth=False))
    out["transfer_spatial"] = ("float64", transfer(picture, colours, source_shares=shares, spatial=1.0, smooth=False))
    out["transfer_smooth"] = ("float32", transfer(picture, colours, source_shares=shares))
    out["transfer_clip"] = ("float64", transfer(picture, colours, source_shares=shares, smooth=False, gamut="clip", strength=0.7))
    for dither in (None, "floyd-steinberg", "bayer"):
        poster = posterise(picture, colours, dither=dither)[..., :3].reshape(-1, 3)
        index = np.abs(poster[:, None, :] - colours[None]).sum(-1).argmin(1)
        out[f"posterise_{dither}"] = ("exact", index)
    return out


def _digits12(v) -> list[float]:
    return [float(f"{x:.12g}") for x in np.asarray(v, dtype=float).reshape(-1)]


def write() -> None:
    doc = {"about": "Answers to fixed inputs, for cross-platform comparison; written by tools/make_determinism.py and checked "
                    "by tests/test_determinism.py. Rewrite only after an intended change in results.",
           "machine": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, NumPy {np.__version__}",
           "tolerances": TOL,
           "answers": {name: {"tol": kind, "shape": list(np.shape(v)), "values": _digits12(v)}
                       for name, (kind, v) in outputs().items()}}
    FILE.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")


STORED = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else None
GOT = None


def _got():
    global GOT
    if GOT is None:
        GOT = outputs()
    return GOT


@pytest.mark.skipif(STORED is None, reason="no determinism.json: run python tools/make_determinism.py")
@pytest.mark.parametrize("name", sorted(STORED["answers"]) if STORED else [])
def test_answers_match_the_recorded_ones(name):
    want = STORED["answers"][name]
    got = _got()
    assert name in got, f"{name} is recorded but no longer computed"
    kind, value = got[name]
    assert kind == want["tol"]
    value = np.asarray(value, dtype=float)
    assert list(value.shape) == want["shape"], f"{name}: shape {value.shape}, recorded {want['shape']} on {STORED['machine']}"
    np.testing.assert_allclose(value.reshape(-1), want["values"], rtol=0, atol=TOL[kind],
                               err_msg=f"{name} differs from the answer recorded on {STORED['machine']}")


def test_every_answer_is_recorded():
    if STORED is None:
        pytest.skip("no determinism.json")
    assert set(_got()) == set(STORED["answers"])
