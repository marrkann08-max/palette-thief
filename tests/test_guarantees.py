"""The mathematical guarantees the package documents, checked on random pictures, palettes and options.

Each test is one promise from a docstring or the README: strength 0 changes nothing, a mask of 0 leaves a
pixel alone, transparency is kept, transport plans have the masses asked for and cost no more than any other
plan with those masses, the same seed gives the same bytes, exports carry every hex code, and so on.

Pictures come in every form the package accepts: float64 and float32, 8- and 16-bit, grey, grey with alpha,
RGB, RGBA, a single pixel, a single row or column, and wide-gamut ``WideImage`` pictures.

The default run takes a few seconds (``GUARANTEE_EXAMPLES`` examples per test); ``HYPOTHESIS_PROFILE=fuzz``
(the nightly job) or ``thorough`` scales that up.
"""
from __future__ import annotations

import json
import os
import re
import struct

import numpy as np
import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from hypothesis.extra.numpy import arrays  # noqa: E402

from palette_thief import (  # noqa: E402
    WideImage,
    ciede2000,
    delta_e,
    export,
    lab_to_rgb,
    oklab_to_rgb,
    palette,
    plan_transfer,
    posterise,
    rgb_to_lab,
    rgb_to_oklab,
    to_ase,
    to_hex,
    transfer,
    transport_plan,
)
from palette_thief.wide import in_display_p3, in_srgb  # noqa: E402

# Settings of their own (not a registered profile), so loading this module changes no other test file's profile.
_PROFILE = os.environ.get("HYPOTHESIS_PROFILE", "default")
EXAMPLES = {"fuzz": 1000, "thorough": 400}.get(_PROFILE, int(os.environ.get("GUARANTEE_EXAMPLES", "25")))
CHECK = settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
HEAVY = settings(CHECK, max_examples=max(8, EXAMPLES // 2))   # tests that repaint several times per example

EIGHT_BIT = 0.5 / 255 + 1e-9   # "to 8-bit rounding": the same 8-bit value after rounding
unit = st.floats(0, 1, allow_nan=False, width=64)


# ---------- strategies ----------

@st.composite
def images(draw, min_side=1, max_side=16, wide=False):
    """A picture as palette-thief accepts it: float64/float32/uint8/uint16; grey, grey+alpha, RGB or RGBA."""
    shape_kind = draw(st.sampled_from(["any", "any", "row", "column", "pixel"]))
    h, w = draw(st.integers(min_side, max_side)), draw(st.integers(min_side, max_side))
    if shape_kind == "row":
        h = 1
    elif shape_kind == "column":
        w = 1
    elif shape_kind == "pixel":
        h = w = 1
    channels = draw(st.sampled_from([None, 2, 3, 3, 4, 4]))
    shape = (h, w) if channels is None else (h, w, channels)
    if wide:
        img = draw(arrays(np.float64, shape, elements=st.floats(-0.25, 1.25, allow_nan=False)))
        if channels in (2, 4):
            img[..., -1] = np.clip(img[..., -1], 0, 1)
            img[0, 0, -1] = 1.0
        return WideImage(img)
    kind = draw(st.sampled_from(["float64", "float32", "uint8", "uint16"]))
    if kind.startswith("float"):
        img = draw(arrays(np.dtype(kind), shape, elements=st.floats(0, 1, allow_nan=False, width=int(kind[-2:]))))
    else:
        top = np.iinfo(kind).max
        # Few distinct levels as often as many, so flat areas and repeated colours are common.
        levels = draw(st.sampled_from([2, 5, top + 1]))
        img = draw(arrays(np.dtype(kind), shape, elements=st.integers(0, levels - 1))).astype(np.int64) * (top // (levels - 1))
        img = img.astype(kind)
    if channels in (2, 4):   # at least one opaque pixel, or there is nothing to take a palette from
        img[0, 0, -1] = 1 if kind.startswith("float") else np.iinfo(img.dtype).max
    return img


def split(img):
    """(RGB float64 (h, w, 3), alpha (h, w) or None) as the documentation says the package reads a picture."""
    a = np.asarray(img)
    a = a / float(np.iinfo(a.dtype).max) if a.dtype.kind in "ui" else a.astype(np.float64)
    if a.ndim == 2:
        a = a[..., None]
    alpha = a[..., -1] if a.shape[-1] in (2, 4) else None
    rgb = a[..., :-1] if a.shape[-1] in (2, 4) else a
    if rgb.shape[-1] == 1:
        rgb = np.repeat(rgb, 3, -1)
    return rgb, alpha


def palettes(min_size=1, max_size=8):
    return st.integers(min_size, max_size).flatmap(lambda n: arrays(np.float64, (n, 3), elements=unit))


masses = st.integers(1, 7).flatmap(
    lambda n: arrays(np.float64, n, elements=st.floats(0, 10, allow_nan=False)).filter(lambda m: m.sum() > 1e-3))

MATCHES = ["transport", "sinkhorn", "rank"]
GAMUTS = ["map", "clip", "p3"]


# ---------- strength 0, masks and transparency ----------

@HEAVY
@given(images(), palettes(), st.sampled_from(MATCHES), st.booleans(), st.sampled_from([0.0, 0.7]), st.sampled_from(GAMUTS),
       st.integers(0, 3))
def test_strength_zero_returns_the_input(img, cols, match, smooth, spatial, gamut, seed):
    """transfer's docstring: "strength ... 0 leaves the picture as it is" (to 8-bit rounding: colours go through Lab)."""
    out = transfer(img, cols, strength=0, match=match, smooth=smooth, spatial=spatial, gamut=gamut, seed=seed)
    rgb, alpha = split(img)
    assert np.isfinite(out).all()
    np.testing.assert_allclose(np.asarray(out)[..., :3], rgb, atol=EIGHT_BIT)
    if alpha is not None:
        np.testing.assert_array_equal(np.asarray(out)[..., 3], alpha)


@HEAVY
@given(images(min_side=1, max_side=14), palettes(), st.sampled_from(MATCHES), st.booleans(), st.sampled_from(GAMUTS),
       st.sampled_from([0.0, 1.0]), st.data())
def test_pixels_outside_the_mask_are_left_alone(img, cols, match, smooth, gamut, spatial, data):
    """transfer's docstring: "mask ... 1 repaints fully, 0 leaves the pixel as it is"."""
    rgb, _ = split(img)
    h, w = rgb.shape[:2]
    mask = data.draw(arrays(np.float64, (h, w), elements=st.sampled_from([0.0, 0.0, 0.3, 1.0])))
    out = np.asarray(transfer(img, cols, mask=mask, match=match, smooth=smooth, gamut=gamut, spatial=spatial))
    np.testing.assert_allclose(out[..., :3][mask == 0], rgb[mask == 0], atol=EIGHT_BIT)


@pytest.mark.xfail(strict=True, reason="BUG: strength=0 and mask=0 round-trip pixels through float32 Lab instead of "
                                       "returning them untouched (off by up to ~1e-5, a 16-bit code value)")
def test_untouched_pixels_are_returned_exactly():
    """The docs say "leaves the picture/pixel as it is"; 16-bit output (``save_image(..., depth=16)``) shows the difference."""
    img = np.random.default_rng(1).random((32, 32, 3))
    cols = np.array([[0.9, 0.1, 0.1], [0.1, 0.2, 0.8]])
    still = transfer(img, cols, strength=0)
    masked = transfer(img, cols, mask=np.zeros((32, 32)))
    np.testing.assert_array_equal(np.round(still * 65535), np.round(img * 65535))
    np.testing.assert_array_equal(np.round(masked * 65535), np.round(img * 65535))


@CHECK
@given(images(), palettes(), st.sampled_from(MATCHES), st.booleans(), st.sampled_from(GAMUTS), st.floats(0, 1))
def test_transparency_is_kept_exactly(img, cols, match, smooth, gamut, strength):
    rgb, alpha = split(img)
    assume(alpha is not None)
    plan = plan_transfer(img, cols, match=match, strength=strength)
    for out in (transfer(img, cols, match=match, smooth=smooth, gamut=gamut, strength=strength), posterise(img, cols),
                plan.apply(img, smooth=smooth, gamut=gamut)):
        out = np.asarray(out)
        assert out.shape == (*rgb.shape[:2], 4)
        np.testing.assert_array_equal(out[..., 3], alpha)


@CHECK
@given(images(), palettes())
def test_posterise_uses_only_palette_colours_and_keeps_shape(img, cols):
    rgb, alpha = split(img)
    out = posterise(img, cols)
    assert out.shape == (*rgb.shape[:2], 3 if alpha is None else 4)
    flat = out[..., :3].reshape(-1, 3)
    assert np.all((flat[:, None, :] == cols[None]).all(-1).any(1))


@CHECK
@given(images(wide=True), st.integers(1, 6))
def test_posterise_of_a_wide_picture_with_a_wide_palette_uses_only_its_colours(img, k):
    cols, _ = palette(img, k, gamut="p3")
    flat = np.asarray(posterise(img, cols))[..., :3].reshape(-1, 3)
    assert np.all((flat[:, None, :] == np.asarray(cols)[None]).all(-1).any(1))


# ---------- colour differences and colour spaces ----------

lab_colours = st.tuples(st.floats(0, 100), st.floats(-128, 128), st.floats(-128, 128))


@CHECK
@given(st.lists(lab_colours, min_size=1, max_size=20), st.lists(lab_colours, min_size=1, max_size=20))
def test_ciede2000_is_zero_on_itself_symmetric_and_non_negative(xs, ys):
    n = min(len(xs), len(ys))
    a, b = np.array(xs[:n]), np.array(ys[:n])
    np.testing.assert_array_equal(ciede2000(a, a), 0)
    d = ciede2000(a, b)
    assert np.isfinite(d).all() and (d >= 0).all()
    np.testing.assert_allclose(d, ciede2000(b, a), rtol=1e-12, atol=1e-12)


@CHECK
@given(images(), images(), st.sampled_from(["cie76", "ciede2000"]))
def test_delta_e_is_zero_on_itself_symmetric_and_non_negative(img, other, formula):
    a, _ = split(img)
    b, _ = split(other)
    b = np.resize(b, a.shape)
    assert delta_e(a, a, formula) == 0
    d = delta_e(a, b, formula)
    assert np.isfinite(d) and d >= 0
    assert d == pytest.approx(delta_e(b, a, formula), rel=1e-12, abs=1e-12)


@CHECK
@given(arrays(np.float64, st.tuples(st.integers(1, 40), st.just(3)), elements=unit))
def test_rgb_lab_rgb_round_trip(rgb):
    # 3e-8 at the sRGB curve's 0.04045 knee (see test_properties.py); float32 to well within one 16-bit step.
    np.testing.assert_allclose(lab_to_rgb(rgb_to_lab(rgb)), rgb, atol=1e-7)
    np.testing.assert_allclose(lab_to_rgb(rgb_to_lab(rgb), gamut="map"), rgb, atol=1e-7)
    f32 = rgb.astype(np.float32)
    back = lab_to_rgb(rgb_to_lab(f32))
    assert back.dtype == np.float32
    np.testing.assert_allclose(back, f32, atol=1e-5)


@CHECK
@given(arrays(np.float64, st.tuples(st.integers(1, 40), st.just(3)), elements=unit))
def test_rgb_oklab_rgb_round_trip(rgb):
    np.testing.assert_allclose(oklab_to_rgb(rgb_to_oklab(rgb)), rgb, atol=1e-7)
    np.testing.assert_allclose(oklab_to_rgb(rgb_to_oklab(rgb.astype(np.float32))), rgb.astype(np.float32), atol=1e-5)


# ---------- optimal transport ----------

def _cost(plan, cost):
    return float((plan * cost).sum())


@CHECK
@given(masses, masses, st.sampled_from(["exact", "sinkhorn"]), st.sampled_from([0.01, 0.1, 1.0]), st.data())
def test_transport_plans_have_the_given_marginals_and_no_negative_mass(a, b, method, reg, data):
    cost = data.draw(arrays(np.float64, (len(a), len(b)), elements=st.floats(0, 1000, allow_nan=False)))
    plan = transport_plan(a, b, cost, method=method, reg=reg)
    assert plan.shape == (len(a), len(b)) and np.isfinite(plan).all() and plan.min() >= 0
    np.testing.assert_allclose(plan.sum(1), a / a.sum(), atol=1e-9)
    np.testing.assert_allclose(plan.sum(0), b / b.sum(), atol=1e-9)


@CHECK
@given(masses, masses, st.data())
def test_exact_plans_cost_no_more_than_any_feasible_plan(a, b, data):
    """Feasible plans to compare with: the independent coupling a b^T, Sinkhorn with a large penalty on a random
    cost (any plan with the right marginals will do), and Sinkhorn on the real cost."""
    cost = data.draw(arrays(np.float64, (len(a), len(b)), elements=st.floats(0, 100, allow_nan=False)))
    pa, pb = a / a.sum(), b / b.sum()
    best = _cost(transport_plan(a, b, cost), cost)
    noise = np.random.default_rng(data.draw(st.integers(0, 2**32 - 1))).random(cost.shape)
    others = [np.outer(pa, pb), transport_plan(a, b, noise, method="sinkhorn", reg=50.0),
              transport_plan(a, b, noise, method="sinkhorn", reg=0.01), transport_plan(a, b, cost, method="sinkhorn")]
    for other in others:
        np.testing.assert_allclose(other.sum(1), pa, atol=1e-9)
        np.testing.assert_allclose(other.sum(0), pb, atol=1e-9)
        assert best <= _cost(other, cost) + 1e-9 * (1 + np.abs(cost).max())


@pytest.mark.xfail(strict=True, reason="BUG: transport_plan(method='sinkhorn') maximises the cost when the costs' mean "
                                       "is negative (eps takes the sign of the mean cost)")
def test_sinkhorn_with_negative_costs_finds_the_cheap_plan():
    """Adding a constant to every cost changes no plan's ranking; the exact solver allows negative costs."""
    cost = np.array([[0.0, 1.0], [1.0, 0.0]])
    for shift in (0.0, -10.0):
        plan = transport_plan(np.ones(2), np.ones(2), cost + shift, method="sinkhorn")
        assert _cost(plan, cost) < 0.01, (shift, plan)


# ---------- repeatability ----------

@HEAVY
@given(images(min_side=2), palettes(2, 6), st.integers(0, 2**31 - 1), st.sampled_from(MATCHES), st.sampled_from([0.0, 0.8]))
def test_the_same_seed_gives_the_same_bytes(img, cols, seed, match, spatial):
    k = len(cols)
    a, b = palette(img, k, seed=seed), palette(img, k, seed=seed)
    np.testing.assert_array_equal(a[0], b[0])
    np.testing.assert_array_equal(a[1], b[1])
    t1 = transfer(img, cols, seed=seed, match=match, spatial=spatial)
    t2 = transfer(img, cols, seed=seed, match=match, spatial=spatial)
    assert t1.tobytes() == t2.tobytes()
    other = transfer(img, cols, seed=seed + 1, match=match, spatial=spatial)
    assert other.shape == t1.shape and np.isfinite(other).all() and other.min() >= 0 and other.max() <= 1


# ---------- palettes ----------

@CHECK
@given(images(), st.integers(1, 8), st.sampled_from(["lab", "oklab", "rgb"]), st.sampled_from([0.0, 0.6]), st.integers(0, 50))
def test_palette_shares_sum_to_one_sorted_and_colours_on_screen(img, k, space, vivid, seed):
    cols, shares = palette(img, k, space=space, vivid=vivid, seed=seed)
    assert cols.shape == (len(shares), 3) and 1 <= len(cols) <= k
    assert np.isfinite(cols).all() and cols.min() >= 0 and cols.max() <= 1
    assert shares.sum() == pytest.approx(1, abs=1e-9) and shares.min() >= 0
    assert np.all(np.diff(shares) <= 0)


@CHECK
@given(images(wide=True), st.integers(1, 8), st.sampled_from(["lab", "oklab", "rgb"]))
def test_wide_palettes_fit_display_p3(img, k, space):
    cols, shares = palette(img, k, space=space, gamut="p3")
    assert isinstance(cols, WideImage)
    assert in_display_p3(cols, tol=1e-4).all()
    assert shares.sum() == pytest.approx(1, abs=1e-9) and np.all(np.diff(shares) <= 0)
    srgb, _ = palette(img, k, space=space)
    assert in_srgb(srgb, tol=1e-5).all()   # exactly within [0, 1]: test_srgb_palette_of_a_wide_picture_is_usable


@pytest.mark.xfail(strict=True, reason="BUG: palette(WideImage, gamut='srgb') can return colours slightly outside "
                                       "[0, 1] (by up to ~1e-6), which transfer() and export() then refuse")
@pytest.mark.parametrize("img, k, space", [
    (WideImage(np.array([[[1.25, 0.0, 0.0], [0.0, 0.0, 0.0]]])), 1, "rgb"),   # 1.5e-16 below 0
    (WideImage(np.array([[[-1e-6, 0.0, 0.0]]])), 1, "lab"),                     # 1e-6 below 0: not gamut-mapped at all
], ids=["rounding", "slightly-outside"])
def test_srgb_palette_of_a_wide_picture_is_usable(img, k, space):
    cols, shares = palette(img, k, space=space)
    assert cols.min() >= 0 and cols.max() <= 1, cols   # "colours is (k, 3) RGB in [0, 1]"
    transfer(img, cols, source_shares=shares)
    export(cols, shares, "css")


# ---------- exports, read back ----------

def _hexes(cols):
    return [to_hex(c) for c in cols]


def _read_ase(data: bytes):
    """Names and RGB floats of an ASE file's colour entries, parsed from the published layout."""
    assert data[:4] == b"ASEF"
    _, _, count = struct.unpack_from(">HHI", data, 4)
    pos, names, rgbs, groups = 12, [], [], []
    for _ in range(count):
        kind, length = struct.unpack_from(">HI", data, pos)
        body = data[pos + 6:pos + 6 + length]
        assert len(body) == length
        pos += 6 + length
        if kind in (0x0001, 0xC001):
            (n,) = struct.unpack_from(">H", body, 0)
            name = body[2:2 + 2 * n].decode("utf-16-be")
            assert name.endswith("\0")
            if kind == 0xC001:
                groups.append(name[:-1])
                continue
            model = body[2 + 2 * n:6 + 2 * n]
            assert model == b"RGB "
            names.append(name[:-1])
            rgbs.append(struct.unpack_from(">3f", body, 6 + 2 * n))
    assert pos == len(data)
    return groups, names, rgbs


def _parse(fmt: str, text: str, name: str) -> list[str]:
    """Hex codes read back from an export, the way a consumer of that format would find them."""
    if fmt == "hex":
        return text.split()
    if fmt == "json":
        doc = json.loads(text)
        assert doc["name"] == name
        return [c["hex"] for c in doc["colours"]]
    if fmt == "tokens":
        group = json.loads(text)[name]
        keys = sorted((k for k in group if not k.startswith("$")), key=int)
        return [group[k]["$value"]["hex"] for k in keys]
    if fmt == "tailwind":
        shades = json.loads(text)[name]
        return [shades[k] for k in sorted(shades, key=int)]
    if fmt == "css":
        root = text.split("@media")[0]
        found = re.findall(r"--" + re.escape(name) + r"-(\d+):\s*(#[0-9a-f]{6});", root)
        return [h for _, h in sorted(found, key=lambda t: int(t[0]))]
    if fmt == "scss":
        found = re.findall(r"\$" + re.escape(name) + r"-(\d+):\s*(#[0-9a-f]{6});", text)
        return [h for _, h in sorted(found, key=lambda t: int(t[0]))]
    if fmt == "gpl":
        lines = text.splitlines()
        assert lines[0] == "GIMP Palette" and lines[1] == f"Name: {name}"
        rows = [ln for ln in lines[2:] if ln and not ln.startswith(("#", "Columns:"))]
        out = []
        for row in rows:
            r, g, b, label = row.split(None, 3)
            assert label == f"#{int(r):02x}{int(g):02x}{int(b):02x}"
            out.append(label)
        return out
    raise AssertionError(fmt)


safe_names = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", min_size=1, max_size=12).filter(lambda s: s[0].isalpha())
any_names = st.text(alphabet=st.characters(categories=["L", "N", "Zs"]), min_size=1, max_size=12).filter(str.strip)


@CHECK
@given(palettes(), safe_names, st.booleans())
def test_every_text_export_reads_back_with_the_same_hex_codes(cols, name, wide):
    if wide:   # a wide palette: out-of-sRGB colours get the nearest hex code as the fallback
        cols = WideImage(cols * 1.3 - 0.15)
    shares = np.full(len(cols), 1 / len(cols))
    want = _hexes(cols)
    for fmt in ("hex", "json", "tokens", "tailwind", "css", "scss", "gpl"):
        assert _parse(fmt, export(cols, shares, fmt, name=name), name) == want, fmt


@CHECK
@given(palettes(), any_names)
def test_json_tokens_and_ase_keep_any_name_and_every_hex(cols, name):
    want = _hexes(cols)
    for fmt in ("json", "tokens"):
        assert _parse(fmt, export(cols, None, fmt, name=name), name) == want
    groups, names, rgbs = _read_ase(to_ase(cols, name=name))
    assert groups == [name] and names == want
    for h, rgb in zip(want, rgbs):
        back = [int(round(v * 255)) for v in rgb]
        assert max(abs(x - int(h[i:i + 2], 16)) for x, i in zip(back, (1, 3, 5))) <= 1


@pytest.mark.xfail(strict=True, reason="BUG: export() writes the palette name into CSS, SCSS and GPL unescaped, "
                                       "so a name with a space, ';' or a newline gives a broken file")
@pytest.mark.parametrize("fmt", ["css", "scss", "gpl"])
def test_names_cannot_break_the_text_formats(fmt):
    cols = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    name = "brand colours;\n}\nName: x"
    text = export(cols, None, fmt, name=name)
    if fmt == "gpl":
        assert len(text.splitlines()) == 4 + len(cols)   # header (4 lines) and one line per colour
    else:
        # Every declaration must be a valid custom-property / variable name: no spaces, newlines or ';'.
        idents = re.findall(r"(?:--|\$)([^:]*):", text)
        assert len(idents) == len(cols) and all(re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in idents), idents
