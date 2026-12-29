"""Colour-difference formulas and picture measures (tests/test_reference.py checks them against colour-science and POT)."""
from __future__ import annotations

import numpy as np
import pytest

from palette_thief import (
    ciede2000,
    colour_difference,
    gamut_clipping,
    lab_to_cam16_ucs,
    picture_difference,
    posterise,
    quantisation_error,
    rgb_to_lab,
    sliced_wasserstein,
)
from palette_thief.metrics import FORMULAS, _w2_1d

rng = np.random.default_rng(94)
LAB1 = rgb_to_lab(rng.random((400, 3)))
LAB2 = rgb_to_lab(rng.random((400, 3)))


@pytest.mark.parametrize("formula", FORMULAS)
def test_every_formula_is_zero_for_equal_colours_and_positive_otherwise(formula):
    assert np.allclose(colour_difference(LAB1, LAB1, formula), 0, atol=1e-9)
    d = colour_difference(LAB1, LAB2, formula)
    assert d.shape == (400,) and np.all(d > 0) and np.all(np.isfinite(d))
    assert colour_difference(LAB1[0], LAB2[0], formula).shape == ()


def test_cie76_and_ciede2000_are_the_existing_ones():
    assert np.allclose(colour_difference(LAB1, LAB2, "cie76"), np.linalg.norm(LAB1 - LAB2, axis=-1))
    assert np.array_equal(colour_difference(LAB1, LAB2), ciede2000(LAB1, LAB2))


def test_cie94_by_hand():
    # reference L=50 a=20 b=0 (C=20); sample L=52 a=20 b=5: dL=-2, dC=C1-C2, dH from the rest
    a, b = np.array([50.0, 20, 0]), np.array([52.0, 20, 5])
    c2 = np.hypot(20, 5)
    dc = 20 - c2
    dh2 = 25 - dc ** 2
    want = np.sqrt(4 + (dc / (1 + 0.045 * 20)) ** 2 + dh2 / (1 + 0.015 * 20) ** 2)
    assert colour_difference(a, b, "cie94") == pytest.approx(want)
    want_t = np.sqrt((2 / 2) ** 2 + (dc / (1 + 0.048 * 20)) ** 2 + dh2 / (1 + 0.014 * 20) ** 2)
    assert colour_difference(a, b, "cie94-textiles") == pytest.approx(want_t)
    # not symmetric: weights come from the reference's chroma
    assert colour_difference(b, a, "cie94") != pytest.approx(float(colour_difference(a, b, "cie94")))


def test_cmc_by_hand_and_lightness_weight():
    a, b = np.array([10.0, 0, 0]), np.array([12.0, 0, 0])   # grey, L < 16: S_L = 0.511, only lightness differs
    assert colour_difference(a, b, "cmc-1:1") == pytest.approx(2 / 0.511)
    assert colour_difference(a, b, "cmc") == pytest.approx(2 / (2 * 0.511))
    c, d = np.array([60.0, 0, 0]), np.array([61.0, 0, 0])
    s_l = 0.040975 * 60 / (1 + 0.01765 * 60)
    assert colour_difference(c, d, "cmc-1:1") == pytest.approx(1 / s_l)
    assert colour_difference(c, d, "cmc-2:1") == pytest.approx(colour_difference(c, d, "cmc"))


def test_unknown_formula_and_bad_shapes():
    with pytest.raises(ValueError, match="unknown colour-difference"):
        colour_difference(LAB1, LAB2, "cie2050")
    with pytest.raises(ValueError, match="CIELAB"):
        colour_difference(np.zeros(4), np.zeros(4), "cie94")


def test_cam16_ucs_greys_and_order():
    j = lab_to_cam16_ucs(np.array([[0.0, 0, 0], [25, 0, 0], [50, 0, 0], [100, 0, 0]]))[:, 0]
    assert j[0] == pytest.approx(0, abs=1e-9) and j[-1] == pytest.approx(100)
    assert np.all(np.diff(j) > 0)
    # a saturated red is further from grey than a dull one
    grey, dull, vivid = rgb_to_lab(np.array([[0.5, 0.5, 0.5], [0.6, 0.45, 0.45], [0.9, 0.1, 0.1]]))
    assert colour_difference(grey, vivid, "cam16-ucs") > colour_difference(grey, dull, "cam16-ucs") > 0


def test_w2_1d_exact_cases():
    u = np.array([[0.0], [1.0]])
    assert _w2_1d(u, u + 3)[0] == pytest.approx(9)        # a shift by 3
    # one point against two: the point at 0 against points at -1 and 1 -> 1
    assert _w2_1d(np.array([[0.0]]), np.array([[-1.0], [1.0]]))[0] == pytest.approx(1)
    # n = 2 against m = 3: quantiles split at 1/3, 1/2, 2/3
    want = 1 / 3 * 0 + 1 / 6 * 1 + 1 / 6 * 0 + 1 / 3 * 1
    assert _w2_1d(np.array([[0.0], [1.0]]), np.array([[0.0], [1.0], [2.0]]))[0] == pytest.approx(want)


def test_sliced_wasserstein():
    img = rng.random((30, 40, 3))
    assert sliced_wasserstein(img, img) == 0
    # the same colours in another layout (all pixels sampled): distance 0
    assert sliced_wasserstein(img, img[::-1, ::-1], sample=10 ** 6) == pytest.approx(0, abs=1e-9)
    darker = img * 0.6
    far = sliced_wasserstein(img, darker)
    near = sliced_wasserstein(img, img * 0.9)
    assert far > near > 0
    assert sliced_wasserstein(img, darker) == far   # seeded: repeats exactly
    # along one direction, it is the 1-D distance of lightness
    flat_a, flat_b = np.full((4, 4, 3), 0.2), np.full((4, 4, 3), 0.7)
    dl = rgb_to_lab([0.7, 0.7, 0.7])[0] - rgb_to_lab([0.2, 0.2, 0.2])[0]
    assert sliced_wasserstein(flat_a, flat_b, projections=np.array([[1.0, 0, 0]])) == pytest.approx(dl)
    with pytest.raises(ValueError):
        sliced_wasserstein(img, img, projections=0)
    with pytest.raises(ValueError):
        sliced_wasserstein(img, img, projections=np.zeros((2, 3)))
    with pytest.raises(ValueError):
        sliced_wasserstein(img, img, projections=np.ones((2, 2)))


def test_picture_difference():
    img = rng.random((20, 30, 3))
    assert picture_difference(img, img) == {"mean": 0.0, "p95": 0.0, "max": 0.0}
    other = img.copy()
    other[:2] = 1 - other[:2]          # a change confined to 10% of the picture
    d = picture_difference(img, other)
    assert d["max"] >= d["p95"] > d["mean"] > 0
    full = ciede2000(rgb_to_lab(img), rgb_to_lab(other))
    assert d["mean"] == pytest.approx(full.mean()) and d["p95"] == pytest.approx(np.percentile(full, 95))
    cie76 = np.linalg.norm(rgb_to_lab(img) - rgb_to_lab(other), axis=-1).mean()
    assert picture_difference(img, other, "cie76")["mean"] == pytest.approx(cie76)
    # transparency: pixels transparent in both are left out
    a = np.concatenate([img, np.ones((20, 30, 1))], -1)
    b = np.concatenate([other, np.ones((20, 30, 1))], -1)
    a[:2, ..., 3] = b[:2, ..., 3] = 0
    assert picture_difference(a, b)["max"] == 0
    with pytest.raises(ValueError, match="size"):
        picture_difference(img, img[:5])
    with pytest.raises(ValueError, match="opaque"):
        picture_difference(np.zeros((2, 2, 4)), np.zeros((2, 2, 4)))


def test_gamut_clipping():
    srgb = rgb_to_lab(rng.random((50, 50, 3)))
    assert gamut_clipping(srgb) == 0 and gamut_clipping(srgb, "p3") == 0
    from palette_thief import from_display_p3

    p3_red = rgb_to_lab(from_display_p3(np.array([1.0, 0, 0])))      # Display P3's red: beyond sRGB, inside P3
    beyond = np.array([50.0, -150, 100])                              # beyond both
    lab = np.array([srgb[0, 0], srgb[0, 1], p3_red, beyond])
    assert gamut_clipping(lab, "srgb") == pytest.approx(50)
    assert gamut_clipping(lab, "p3") == pytest.approx(25)
    with pytest.raises(ValueError):
        gamut_clipping(lab, "rec2020")
    with pytest.raises(ValueError):
        gamut_clipping(np.zeros((0, 3)))


def test_quantisation_error():
    pal = np.array([[0.9, 0.2, 0.1], [0.1, 0.3, 0.8], [0.95, 0.95, 0.9]])
    img = pal[rng.integers(0, 3, (10, 12))]
    assert quantisation_error(img, pal) == pytest.approx(0, abs=1e-6)
    noisy = np.clip(img + rng.normal(0, 0.05, img.shape), 0, 1)
    err = quantisation_error(noisy, pal)
    want = ciede2000(rgb_to_lab(noisy), rgb_to_lab(posterise(noisy, pal))).mean()
    assert err == pytest.approx(want)
    assert quantisation_error(noisy, pal[:1]) > err
    rgba = np.concatenate([noisy, np.zeros((10, 12, 1))], -1)
    rgba[0, 0, 3] = 1
    assert quantisation_error(rgba, pal) == pytest.approx(
        float(ciede2000(rgb_to_lab(noisy[0, 0]), rgb_to_lab(posterise(noisy[:1, :1], pal)[0, 0]))))
    with pytest.raises(ValueError, match="opaque"):
        quantisation_error(np.zeros((2, 2, 4)), pal)
