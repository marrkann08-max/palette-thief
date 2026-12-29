"""Property-based tests: rules that must hold for every input, checked on thousands of generated ones.

Hypothesis builds images of odd sizes and types (float, 8- and 16-bit, grey, with and without
transparency), lopsided palettes and random transport problems, and shrinks any failure to the
smallest example that breaks a rule.
"""
import json
import os
import re
from itertools import permutations

import numpy as np
import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from hypothesis.extra.numpy import arrays  # noqa: E402

from palette_thief import ciede2000, delta_e, export, lab_to_rgb, palette, posterise, rgb_to_lab, transfer  # noqa: E402
from palette_thief.core import transport_plan  # noqa: E402

# 60 examples per rule normally; HYPOTHESIS_PROFILE=thorough runs 1,000.
settings.register_profile("default", max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.register_profile("thorough", max_examples=1000, deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
FAST = settings()
unit = st.floats(0, 1, allow_nan=False, width=64)


@st.composite
def images(draw, min_side=1, max_side=24):
    """An image as palette-thief accepts it: float, uint8 or uint16; grey, RGB or RGBA."""
    h, w = draw(st.integers(min_side, max_side)), draw(st.integers(min_side, max_side))
    channels = draw(st.sampled_from([None, 3, 3, 4]))
    shape = (h, w) if channels is None else (h, w, channels)
    kind = draw(st.sampled_from(["float", "uint8", "uint16"]))
    if kind == "float":
        img = draw(arrays(np.float64, shape, elements=unit))
    else:
        top = 255 if kind == "uint8" else 65535
        img = draw(arrays(np.dtype(kind), shape, elements=st.integers(0, top)))
    if channels == 4:   # at least one pixel must be opaque for a palette
        img[0, 0, 3] = 1.0 if kind == "float" else np.iinfo(img.dtype).max
    return img


def colours(min_size=1, max_size=8):
    return st.integers(min_size, max_size).flatmap(lambda n: arrays(np.float64, (n, 3), elements=unit))


def rgb_of(img):
    """The image as float RGB in [0, 1], as the library sees it."""
    a = np.asarray(img)
    if a.dtype.kind in "ui":
        a = a / np.iinfo(a.dtype).max
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, -1)
    return a[..., :3]


# ---------- colour spaces ----------

@FAST
@given(arrays(np.float64, (50, 3), elements=unit))
def test_lab_round_trip_returns_every_rgb_colour(rgb):
    # sRGB's two curve pieces miss each other by 3e-8 at the 0.04045 knee (a quirk of the standard's rounded
    # constants), so a colour right there comes back that far off; everywhere else to about 1e-15.
    np.testing.assert_allclose(lab_to_rgb(rgb_to_lab(rgb)), rgb, atol=1e-7)


@FAST
@given(arrays(np.float64, (50, 3), elements=unit))
def test_lab_stays_in_its_range(rgb):
    lab = rgb_to_lab(rgb)
    assert lab[:, 0].min() >= -1e-9 and lab[:, 0].max() <= 100 + 1e-9
    assert np.abs(lab[:, 1:]).max() <= 130


@FAST
@given(arrays(np.float64, (20, 3), elements=unit), arrays(np.float64, (20, 3), elements=unit))
def test_ciede2000_is_a_symmetric_non_negative_difference(a, b):
    la, lb = rgb_to_lab(a), rgb_to_lab(b)
    d = ciede2000(la, lb)
    assert np.all(d >= 0)
    np.testing.assert_allclose(d, ciede2000(lb, la), atol=1e-9)
    np.testing.assert_allclose(ciede2000(la, la), 0, atol=1e-9)
    assert delta_e(a[None], a[None], "ciede2000") == pytest.approx(0, abs=1e-9)


# ---------- optimal transport ----------

masses = st.integers(1, 7).flatmap(
    lambda n: arrays(np.float64, n, elements=st.floats(0, 10, allow_nan=False)).filter(lambda m: m.sum() > 1e-6))


@FAST
@given(masses, masses, st.data())
def test_transport_plans_move_exactly_the_mass_given(a, b, data):
    cost = data.draw(arrays(np.float64, (len(a), len(b)), elements=st.floats(0, 1000, allow_nan=False)))
    plan = transport_plan(a, b, cost)
    assert plan.min() >= 0
    np.testing.assert_allclose(plan.sum(1), a / a.sum(), atol=1e-9)
    np.testing.assert_allclose(plan.sum(0), b / b.sum(), atol=1e-9)


@FAST
@given(st.integers(1, 5).flatmap(lambda n: arrays(np.float64, (n, n), elements=st.floats(0, 100, allow_nan=False))))
def test_transport_plans_are_optimal(cost):
    # With equal masses an optimal plan can be a permutation (Birkhoff), so the cheapest one is the optimum.
    n = len(cost)
    best = min(sum(cost[i, p[i]] for i in range(n)) for p in permutations(range(n))) / n
    assert (transport_plan(np.ones(n), np.ones(n), cost) * cost).sum() <= best + 1e-9


# ---------- palettes ----------

@FAST
@given(images(), st.integers(1, 8), st.sampled_from(["lab", "oklab", "rgb"]), st.sampled_from([0.0, 0.5, 1.0]))
def test_palettes_are_valid_for_any_image(img, k, space, vivid):
    cols, shares = palette(img, k, space=space, vivid=vivid)
    assert 1 <= len(cols) <= k and cols.shape[1] == 3
    assert np.all((cols >= 0) & (cols <= 1))
    assert shares.sum() == pytest.approx(1)
    assert np.all(np.diff(shares) <= 1e-12)   # most common first


@FAST
@given(images(max_side=12), st.integers(1, 8))
def test_few_colours_come_back_exactly(img, k):
    rgb = rgb_of(img).reshape(-1, 3)
    if img.ndim == 3 and img.shape[-1] == 4:
        alpha = rgb_of(img[..., 3:4].repeat(3, -1))[..., 0].reshape(-1) if img.dtype.kind in "ui" else img[..., 3].reshape(-1)
        rgb = rgb[alpha >= 0.5]
    distinct = np.unique(np.round(rgb * 255), axis=0)
    cols, _ = palette(img, k)
    if len(distinct) <= k:
        assert len(cols) == len(distinct)


# ---------- repainting ----------

@FAST
@given(images(min_side=1, max_side=20), colours(), st.floats(0, 1), st.floats(0, 1), st.sampled_from(["transport", "rank"]), st.booleans())
def test_transfer_returns_a_valid_image_of_the_same_shape(img, cols, strength, lightness, match, smooth):
    out = transfer(img, cols, strength=strength, lightness=lightness, match=match, smooth=smooth)
    channels = 4 if img.ndim == 3 and img.shape[-1] == 4 else 3
    assert out.shape == (*img.shape[:2], channels)
    assert np.all(np.isfinite(out)) and out.min() >= 0 and out.max() <= 1
    if channels == 4:   # transparency is kept exactly
        alpha = img[..., 3] / (np.iinfo(img.dtype).max if img.dtype.kind in "ui" else 1)
        np.testing.assert_allclose(out[..., 3], alpha)


@FAST
@given(images(min_side=2, max_side=20), colours(2, 6))
def test_transfer_at_strength_zero_leaves_the_picture_alone(img, cols):
    out = transfer(img, cols, strength=0)
    np.testing.assert_allclose(out[..., :3], rgb_of(img), atol=1e-4)


@FAST
@given(images(min_side=2, max_side=20), colours(2, 6))
def test_transfer_is_repeatable(img, cols):
    np.testing.assert_array_equal(transfer(img, cols, seed=3), transfer(img, cols, seed=3))


@FAST
@given(images(), colours())
def test_posterise_uses_only_palette_colours(img, cols):
    out = posterise(img, cols)[..., :3].reshape(-1, 3)
    assert np.all((out[:, None, :] == cols[None]).all(-1).any(1))


# ---------- export ----------

names = st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=12)


@FAST
@given(colours(), names)
def test_every_export_lists_every_colour(cols, name):
    shares = np.full(len(cols), 1 / len(cols))
    hexes = ["#" + "".join(f"{round(float(v) * 255):02x}" for v in c) for c in cols]
    for fmt in ("hex", "css", "scss", "tailwind", "json", "gpl", "svg"):
        text = export(cols, shares, fmt, name=name)
        assert all(h in text.lower() for h in hexes), fmt
    data = json.loads(export(cols, shares, "json", name=name))
    assert [c["hex"] for c in data["colours"]] == hexes
    assert len(re.findall(r"#[0-9a-f]{6}", export(cols, shares, "hex"))) == len(cols)


def test_white_and_greys_are_exactly_neutral():
    # The white point is the sRGB matrix's own image of white, so greys carry no tint at all.
    lab = rgb_to_lab(np.array([[1.0, 1.0, 1.0], [0.5, 0.5, 0.5], [0.2, 0.2, 0.2]]))
    assert lab[0, 0] == pytest.approx(100, abs=1e-12)
    np.testing.assert_allclose(lab[:, 1:], 0, atol=1e-12)


@FAST
@given(st.floats(-10, 110), st.floats(-200, 200), st.floats(-200, 200))
def test_gamut_mapping_lands_on_screen_and_keeps_lightness(L, a, b):
    from palette_thief.core import _lab_to_linear, _linear_to_oklab, rgb_to_oklab
    lab = np.array([[L, a, b]])
    out = lab_to_rgb(lab, gamut="map")
    assert out.min() >= 0 and out.max() <= 1
    want = _linear_to_oklab(_lab_to_linear(lab))[0, 0]
    if 0 < want < 1:   # beyond white or black there is no colour of that lightness to keep
        assert abs(rgb_to_oklab(out)[0, 0] - want) < 0.021
