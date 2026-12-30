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


def _svg(text):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(text)
    ns = "{http://www.w3.org/2000/svg}"
    return root, ns


def test_gamut_svg_grid_axes_and_legend_sit_where_the_plot_is():
    from palette_thief.gamutplot import gamut_svg
    size, pad = 560.0, 48.0
    w, h = size, size * 0.9 / 0.8
    root, ns = _svg(gamut_svg(np.array([[1, 0, 0], [0, 1, 0]]), size=int(size)))
    assert float(root.get("width")) == w + 2 * pad and float(root.get("height")) == h + 2 * pad
    grid = [g for g in root.iter(ns + "line") if g.get("class") == "grid"]
    vertical = [g for g in grid if g.get("x1") == g.get("x2")]
    horizontal = [g for g in grid if g.get("y1") == g.get("y2")]
    assert len(vertical) == 9 and len(horizontal) == 10
    for g in vertical:   # each runs the plot's full height, top to bottom
        assert (float(g.get("y1")), float(g.get("y2"))) == pytest.approx((pad, pad + h))
    for g in horizontal:   # and its full width
        assert (float(g.get("x1")), float(g.get("x2"))) == pytest.approx((pad, pad + w))
    assert sorted(float(g.get("x1")) for g in vertical) == pytest.approx([pad + t / 0.8 * w for t in np.arange(0, 0.81, 0.1)])
    # The legend: each label starts 6 px past the end of its 24 px sample line.
    legend = [g for g in root.iter(ns + "line") if g.get("class") is None]
    labels = {t.text: t for t in root.iter(ns + "text") if t.text in ("sRGB", "Display P3")}
    assert len(legend) == 2 and set(labels) == {"sRGB", "Display P3"}
    for line, name in zip(sorted(legend, key=lambda g: float(g.get("y1"))), ("sRGB", "Display P3")):
        assert float(line.get("x2")) - float(line.get("x1")) == pytest.approx(24)
        assert float(labels[name].get("x")) == pytest.approx(float(line.get("x2")) + 6)
        assert float(line.get("x1")) == pytest.approx(pad + w - 130)


def test_hue_wheel_rings_and_band_are_drawn_to_scale():
    from palette_thief.gamutplot import hue_wheel_svg
    size, pad = 480, 30.0
    radius = size / 2 - pad
    root, ns = _svg(hue_wheel_svg(np.array([[1, 0, 0], [0, 0, 1]]), size=size))
    rings = [c for c in root.iter(ns + "circle") if c.get("class") == "ring"]
    assert [float(c.get("r")) for c in rings] == pytest.approx([c / 0.4 * radius for c in (0.1, 0.2, 0.3, 0.4)])
    assert all((float(c.get("cx")), float(c.get("cy"))) == (size / 2, size / 2) for c in rings)
    for poly in (p for p in root.iter(ns + "polygon") if p.get("class") == "hue-band"):
        pts = np.array([[float(v) for v in xy.split(",")] for xy in poly.get("points").split()])
        dist = np.hypot(pts[:, 0] - size / 2, pts[:, 1] - size / 2)
        # coordinates are written to 2 decimals
        assert dist.min() == pytest.approx(radius + 4, abs=0.01) and dist.max() == pytest.approx(radius + 14, abs=0.01)
        assert (pts >= 0).all() and (pts <= size).all()


def test_every_dot_is_placed_and_sized_by_its_own_colour_and_share():
    from palette_thief.gamutplot import gamut_svg, hue_wheel_svg
    rng = np.random.default_rng(3)
    colours = np.array([[0.9, 0.1, 0.1], [0.1, 0.7, 0.2], [0.2, 0.3, 0.9], [0.95, 0.9, 0.85]])
    shares = np.array([0.1, 0.4, 0.3, 0.2])
    image = rng.random((20, 30, 3))
    # The chromaticity diagram: x right, y up, 0.8 x 0.9 over the plot; swatch radius 4 + 8 sqrt(share / largest).
    size, pad = 560.0, 48.0
    w, h = size, size * 0.9 / 0.8
    root, ns = _svg(gamut_svg(colours, shares, image=image, samples=50, size=int(size)))
    dots = [c for c in root.iter(ns + "circle") if c.get("class") in ("swatch", "sample")]
    assert sum(c.get("class") == "sample" for c in dots) == 50
    for c in dots:
        x, y = float(c.get("data-x")), float(c.get("data-y"))
        assert float(c.get("cx")) == pytest.approx(pad + x / 0.8 * w, abs=0.01)
        assert float(c.get("cy")) == pytest.approx(pad + (0.9 - y) / 0.9 * h, abs=0.01)
    swatches = [c for c in dots if c.get("class") == "swatch"]
    expected = [4 + 8 * np.sqrt(s / 0.4) for s in sorted(shares, reverse=True)]
    assert [float(c.get("r")) for c in swatches] == pytest.approx(expected, abs=0.01)
    # The wheel: hue counter-clockwise from +a, chroma out to 0.4 at the rim (dots stop just past it, at 0.42);
    # swatch radius 5 + 9 sqrt(share / largest).
    size, pad = 480, 30.0
    radius = size / 2 - pad
    from palette_thief.wide import WideImage
    vivid = WideImage(np.vstack([colours, [[2.0, -1.0, 2.0]]]))   # extended range: chroma past the rim, drawn at 0.42
    root, ns = _svg(hue_wheel_svg(vivid, np.append(shares, 0.05), image=image, samples=50, size=size))
    dots = [c for c in root.iter(ns + "circle") if c.get("class") in ("swatch", "sample")]
    for c in dots:
        chroma, hue = min(float(c.get("data-c")), 0.42), np.radians(float(c.get("data-h")))
        # data-c and data-h are rounded, so allow a few hundredths of a pixel
        assert float(c.get("cx")) == pytest.approx(size / 2 + chroma / 0.4 * radius * np.cos(hue), abs=0.06)
        assert float(c.get("cy")) == pytest.approx(size / 2 - chroma / 0.4 * radius * np.sin(hue), abs=0.06)
    swatches = [c for c in dots if c.get("class") == "swatch"]
    assert any(float(c.get("data-c")) > 0.42 for c in swatches)   # the clamp was used
    order = sorted(np.append(shares, 0.05), reverse=True)
    assert [float(c.get("r")) for c in swatches] == pytest.approx([5 + 9 * np.sqrt(s / 0.4) for s in order], abs=0.01)


def test_all_zero_shares_still_draw_every_colour_at_the_smallest_size():
    from palette_thief.gamutplot import gamut_svg, hue_wheel_svg
    colours = np.array([[0.9, 0.1, 0.1], [0.1, 0.7, 0.2]])
    for svg, smallest in ((gamut_svg, 4), (hue_wheel_svg, 5)):
        root, ns = _svg(svg(colours, np.zeros(2)))
        radii = [float(c.get("r")) for c in root.iter(ns + "circle") if c.get("class") == "swatch"]
        assert radii == pytest.approx([smallest, smallest])


def test_hue_wheel_spokes_and_ring_labels():
    from palette_thief.gamutplot import hue_wheel_svg
    size, pad = 480, 30.0
    radius, c0 = size / 2 - pad, size / 2
    root, ns = _svg(hue_wheel_svg(np.array([[1, 0, 0]]), size=size))
    spokes = [g for g in root.iter(ns + "line") if g.get("class") == "spoke"]
    assert len(spokes) == 12   # every 30 degrees, centre to rim
    for k, g in enumerate(spokes):
        a = np.radians(30 * k)
        assert (float(g.get("x1")), float(g.get("y1"))) == (c0, c0)
        assert float(g.get("x2")) == pytest.approx(c0 + radius * np.cos(a), abs=0.01)
        assert float(g.get("y2")) == pytest.approx(c0 - radius * np.sin(a), abs=0.01)
    labels = {t.text: t for t in root.iter(ns + "text") if t.text in ("0.1", "0.2", "0.3", "0.4")}
    assert len(labels) == 4
    for c, t in labels.items():   # just inside the top of its ring, a little right of the centre line
        assert float(t.get("x")) == pytest.approx(c0 + 3)
        assert float(t.get("y")) == pytest.approx(c0 - float(c) / 0.4 * radius + 11, abs=0.01)


def test_gamut_svg_axis_labels_name_their_grid_lines():
    from palette_thief.gamutplot import gamut_svg
    size, pad = 560.0, 48.0
    w, h = size, size * 0.9 / 0.8
    root, ns = _svg(gamut_svg(np.array([[1, 0, 0]]), size=int(size)))
    texts = list(root.iter(ns + "text"))
    below = {t.text: t for t in texts if t.get("text-anchor") == "middle" and t.text not in ("x", "y")}
    left = {t.text: t for t in texts if t.get("text-anchor") == "end"}
    for v in np.round(np.arange(0, 0.81, 0.1), 1):   # x ticks: under the plot, centred on their line
        t = below[f"{v:g}"]
        assert (float(t.get("x")), float(t.get("y"))) == pytest.approx((pad + v / 0.8 * w, pad + h + 16), abs=0.01)
    for v in np.round(np.arange(0, 0.91, 0.1), 1):   # y ticks: left of the plot, level with their line
        t = left[f"{v:g}"]
        assert (float(t.get("x")), float(t.get("y"))) == pytest.approx((pad - 8, pad + (0.9 - v) / 0.9 * h + 4), abs=0.01)
