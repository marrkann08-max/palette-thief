"""The chromaticity diagram and hue wheel SVGs: well-formed, with every mark where it should be."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np
import pytest

from palette_thief import WideImage, chromaticity, from_display_p3, gamut_svg, hue_wheel_svg, rgb_to_oklab
from palette_thief.gamutplot import CMFS_1931, WAVELENGTHS, oklch, spectral_locus

NS = "{http://www.w3.org/2000/svg}"
PALETTE = np.array([[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0], [1.0, 1.0, 1.0], [0.8, 0.5, 0.2]])
SHARES = np.array([0.4, 0.3, 0.15, 0.1, 0.05])


def _parse(svg: str):
    root = ET.fromstring(svg)
    assert root.tag == NS + "svg"
    return root


def _by_class(root, cls):
    return [e for e in root.iter() if e.get("class") == cls]


def _poly(root, ident):
    el = next(e for e in root.iter(NS + "polygon") if e.get("id") == ident)
    return np.array([[float(v) for v in p.split(",")] for p in el.get("points").split()])


def test_locus_and_table():
    assert CMFS_1931.shape == (81, 3) and len(WAVELENGTHS) == 81
    assert CMFS_1931[:, 1].max() == 1.0 and WAVELENGTHS[CMFS_1931[:, 1].argmax()] == 555
    xy = spectral_locus()
    assert np.allclose(xy[WAVELENGTHS == 700], [0.7347, 0.2653], atol=1e-4)   # the textbook red end
    assert np.allclose(xy[WAVELENGTHS == 520], [0.0743, 0.8338], atol=1e-4)
    # every RGB primary lies inside the locus (well, the triangles do: checked by the y range)
    assert xy[:, 1].max() < 0.84


def test_chromaticity():
    assert np.allclose(chromaticity([1.0, 0, 0]), [0.64, 0.33], atol=1e-4)
    assert np.allclose(chromaticity([0, 1.0, 0]), [0.30, 0.60], atol=1e-4)
    assert np.allclose(chromaticity([0, 0, 1.0]), [0.15, 0.06], atol=1e-4)
    assert np.allclose(chromaticity([0.5, 0.5, 0.5]), [0.3127, 0.3290], atol=1e-4)
    assert np.allclose(chromaticity([0.0, 0, 0]), [0.3127, 0.3290])   # black: D65's, by convention
    assert np.allclose(chromaticity(from_display_p3(np.array([1.0, 0, 0]))), [0.68, 0.32], atol=1e-4)
    assert chromaticity(PALETTE).shape == (5, 2)


def test_gamut_svg_places_everything(tmp_path):
    img = np.random.default_rng(0).random((20, 20, 3))
    root = _parse(gamut_svg(PALETTE, SHARES, image=img, samples=50))
    swatches = _by_class(root, "swatch")
    assert len(swatches) == 5 and len(_by_class(root, "sample")) == 50
    srgb = _poly(root, "srgb")
    p3 = _poly(root, "display-p3")
    locus = _poly(root, "spectral-locus")
    assert len(locus) == 81 and len(srgb) == 3 and len(p3) == 3
    # the red, green and blue swatches sit on the sRGB triangle's corners; the grey one on D65
    by_hex = {e.get("data-hex"): (float(e.get("cx")), float(e.get("cy"))) for e in swatches}
    for hx, corner in zip(("#ff0000", "#00ff00", "#0000ff"), srgb):
        assert np.allclose(by_hex[hx], corner, atol=0.05)
    d65 = next(e for e in root.iter(NS + "circle") if e.get("id") == "d65")
    assert np.allclose(by_hex["#ffffff"], (float(d65.get("cx")), float(d65.get("cy"))), atol=0.05)
    # the mapping is linear: data-x, data-y -> cx, cy the same for every dot, with y upwards
    dots = swatches + _by_class(root, "sample")
    xy = np.array([[float(e.get("data-x")), float(e.get("data-y"))] for e in dots])
    pos = np.array([[float(e.get("cx")), float(e.get("cy"))] for e in dots])
    fit_x = np.polyfit(xy[:, 0], pos[:, 0], 1)
    fit_y = np.polyfit(xy[:, 1], pos[:, 1], 1)
    assert fit_x[0] > 0 and fit_y[0] < 0
    assert np.abs(np.polyval(fit_x, xy[:, 0]) - pos[:, 0]).max() < 0.02
    assert np.abs(np.polyval(fit_y, xy[:, 1]) - pos[:, 1]).max() < 0.02
    # the biggest share gets the biggest dot
    radii = {e.get("data-hex"): float(e.get("r")) for e in swatches}
    assert radii["#ff0000"] == max(radii.values())
    (tmp_path / "g.svg").write_text(gamut_svg(PALETTE), encoding="utf-8")
    ET.parse(tmp_path / "g.svg")


def test_wide_palettes_land_outside_srgb():
    p3_green = WideImage(from_display_p3(np.array([[0.0, 1.0, 0.0]])))
    root = _parse(gamut_svg(p3_green))
    (sw,) = _by_class(root, "swatch")
    assert float(sw.get("data-y")) > 0.6   # beyond sRGB's green at y = 0.60
    assert np.allclose([float(sw.get("data-x")), float(sw.get("data-y"))], [0.265, 0.69], atol=1e-3)


def test_hue_wheel():
    root = _parse(hue_wheel_svg(PALETTE, SHARES, image=np.random.default_rng(1).random((8, 8, 3)), samples=20))
    assert len(_by_class(root, "hue-band")) == 36 and len(_by_class(root, "sample")) == 20
    svg = root
    size = float(svg.get("width"))
    centre = size / 2
    for e in _by_class(root, "swatch"):
        c, h = float(e.get("data-c")), float(e.get("data-h"))
        x, y = float(e.get("cx")) - centre, centre - float(e.get("cy"))
        if c < 1e-3:
            assert abs(x) < 0.5 and abs(y) < 0.5   # white: the centre
            continue
        assert np.degrees(np.arctan2(y, x)) % 360 == pytest.approx(h, abs=0.05)
    red = next(e for e in _by_class(root, "swatch") if e.get("data-hex") == "#ff0000")
    ok = rgb_to_oklab(np.array([1.0, 0, 0]))
    assert float(red.get("data-c")) == pytest.approx(np.hypot(ok[1], ok[2]), abs=1e-4)
    assert np.allclose(oklch([1.0, 0, 0])[2], 29.23, atol=0.05)   # OKLCh hue of sRGB red


def test_bad_inputs():
    for bad in (np.zeros((0, 3)), np.zeros((2, 2)), np.array([[2.0, 0, 0]])):
        with pytest.raises(ValueError):
            gamut_svg(bad)
    with pytest.raises(ValueError, match="shares"):
        hue_wheel_svg(PALETTE, shares=[1, 2])
    with pytest.raises(ValueError, match="shares"):
        gamut_svg(PALETTE, shares=[-1, 0, 0, 0, 0])
