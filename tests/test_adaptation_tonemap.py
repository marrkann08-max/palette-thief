"""Chromatic adaptation for ICC profiles, and the HDR tone-mapping operators, through load_image."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from palette_thief import WideImage, ciede2000, load_image, rgb_to_lab
from palette_thief.icc import _D50, _D65, ADAPTATIONS, MatrixProfile, adaptation_matrix, display_p3_profile, matrix_profile
from palette_thief.rawio import TONE_MAPS, read_hdr, tone_map, write_hdr, write_png16
from palette_thief.wide import encode_srgb

LUM = np.array([0.2126, 0.7152, 0.0722])


@pytest.mark.parametrize("method", ADAPTATIONS)
def test_adaptation_maps_white_to_white(method):
    m = adaptation_matrix(_D50, _D65, method)
    assert np.allclose(m @ _D50, _D65, atol=1e-12)
    assert np.allclose(adaptation_matrix(_D65, _D65, method), np.eye(3), atol=1e-12)
    assert np.allclose(adaptation_matrix(_D65, _D50, method) @ m, np.eye(3), atol=1e-12)


def test_adaptation_methods_differ_and_names():
    ms = {k: adaptation_matrix(_D50, _D65, k) for k in ADAPTATIONS}
    for a in ADAPTATIONS:
        for b in ADAPTATIONS:
            if a != b:
                assert np.abs(ms[a] - ms[b]).max() > 1e-3
    # Bradford: the published D50 -> D65 matrix (Lindbloom, with his whites), to its 7 decimals
    lindbloom = np.array([[0.9555766, -0.0230393, 0.0631636], [-0.0282895, 1.0099416, 0.0210077], [0.0122982, -0.0204830, 1.3299098]])
    d50, d65 = np.array([0.96422, 1.0, 0.82521]), np.array([0.95047, 1.0, 1.08883])
    assert np.allclose(adaptation_matrix(d50, d65), lindbloom, atol=1e-7)
    assert np.allclose(adaptation_matrix(_D50, _D65, "Von-Kries"), ms["von kries"])
    assert np.allclose(adaptation_matrix(_D50, _D65, "vonkries"), ms["von kries"])
    assert np.allclose(adaptation_matrix(_D50, _D65, "CAT16"), ms["cat16"])
    with pytest.raises(ValueError, match="chromatic adaptation"):
        adaptation_matrix(_D50, _D65, "sharp")
    with pytest.raises(ValueError, match="chromatic adaptation"):
        matrix_profile(display_p3_profile(), "xyz")


def test_profiles_convert_with_each_adaptation():
    data = display_p3_profile()
    base = MatrixProfile(data).to_linear_srgb
    for method in ADAPTATIONS:
        m = matrix_profile(data, method)
        assert m is not None
        assert np.allclose(m.to_linear_srgb.sum(1), 1, atol=2e-4)   # white stays white
        # the profile's colorants were adapted to D50 with Bradford, so the others undo it slightly differently
        # (von Kries the most: up to 0.05 in a matrix entry)
        assert np.abs(m.to_linear_srgb - base).max() < (1e-9 if method == "bradford" else 0.06)


def _p3_png(path, bits=8):
    rng = np.random.default_rng(3)
    px = rng.random((6, 8, 3))
    if bits == 16:
        path.write_bytes(write_png16(px, display_p3_profile()))
        return np.round(px * 65535) / 65535
    Image.fromarray((px * 255 + 0.5).astype(np.uint8)).save(path, icc_profile=display_p3_profile())
    return np.round(px * 255) / 255


@pytest.mark.parametrize("bits", [8, 16])
def test_load_image_adaptation(tmp_path, bits):
    path = tmp_path / "p3.png"
    px = _p3_png(path, bits)
    default = load_image(path)
    wide = {m: np.asarray(load_image(path, wide=True, adaptation=m)) for m in ADAPTATIONS}
    for m in ADAPTATIONS:
        want = matrix_profile(display_p3_profile(), m).to_srgb(px)
        assert np.allclose(wide[m], want, atol=1e-9)
        narrow = load_image(path, adaptation=m)
        assert not isinstance(narrow, WideImage) and narrow.min() >= 0 and narrow.max() <= 1
        if m != "bradford":
            assert np.allclose(narrow, np.clip(want, 0, 1), atol=1e-9)   # in floating point, then clipped
            # a small change: CAT02 moves colours by under 1 (CIEDE2000), CAT16 by 2, von Kries by about 3.7
            assert ciede2000(rgb_to_lab(narrow), rgb_to_lab(default)).max() < 5
    if bits == 8:   # the default is LittleCMS's 8-bit conversion, as before
        assert np.abs(default - np.clip(wide["bradford"], 0, 1)).max() < 3 / 255
    with pytest.raises(ValueError, match="chromatic adaptation"):
        load_image(path, adaptation="bogus")
    with pytest.raises(ValueError, match="chromatic adaptation"):
        load_image("scene:sunset", adaptation="bogus")


def _old_tone_map(lin, white=None):
    """tone_map as it was before operators were added: the default must still give exactly this."""
    lin = np.maximum(np.asarray(lin, dtype=float), 0)
    lum = lin @ LUM
    key = np.percentile(lum, 99) if lum.size else 1.0
    if key <= 0:
        return np.zeros_like(lin)
    lum_s = lum / key
    white = max(float(lum_s.max()), 1.0) if white is None else white
    mapped = lum_s * (1 + lum_s / white ** 2) / (1 + lum_s)
    ratio = np.divide(mapped, lum, out=np.zeros_like(lum), where=lum > 0)
    return lin * ratio[..., None]


SCENE = np.random.default_rng(5).lognormal(0, 2, (20, 30, 3))


def test_default_tone_map_is_unchanged():
    assert np.array_equal(tone_map(SCENE), _old_tone_map(SCENE))
    assert np.array_equal(tone_map(SCENE, 3.0), _old_tone_map(SCENE, 3.0))
    assert np.array_equal(tone_map(SCENE, operator="reinhard", exposure=0), _old_tone_map(SCENE))


@pytest.mark.parametrize("operator", TONE_MAPS)
def test_operators_are_monotonic_and_keep_hue(operator):
    ramp = np.geomspace(1e-3, 1e3, 200)[:, None] * np.array([1.0, 0.5, 0.25])
    out = tone_map(ramp[None], operator=operator)[0]
    lum = out @ LUM
    assert np.all(np.diff(lum) >= -1e-12) and lum.max() <= 1 + 1e-9 and lum.min() >= 0
    nz = lum > 0
    assert np.allclose(out[nz] / out[nz].sum(1, keepdims=True), [1 / 1.75, 0.5 / 1.75, 0.25 / 1.75])
    assert np.array_equal(tone_map(np.zeros((2, 2, 3)), operator=operator), np.zeros((2, 2, 3)))


def test_operator_formulas():
    # a picture whose 99th-percentile luminance is 1, so L is the luminance itself
    grey = np.ones((40, 40, 3))
    grey[0, 0] = 4.0
    lum = lambda img: (img @ LUM)[0, 0]  # noqa: E731
    x = 0.6 * 4.0
    aces = x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14)
    assert lum(tone_map(grey, operator="aces")) == pytest.approx(min(aces, 1))

    def hable(v):
        a, b, c, d, e, f = 0.15, 0.50, 0.10, 0.20, 0.02, 0.30
        return (v * (a * v + c * b) + d * e) / (v * (a * v + b) + d * f) - e / f

    assert lum(tone_map(grey, operator="hable")) == pytest.approx(hable(8.0) / hable(11.2))
    assert lum(tone_map(grey, operator="hable", white=8.0)) == pytest.approx(1)   # white W at L = W / 2
    assert lum(tone_map(grey, operator="clip")) == pytest.approx(1)
    assert lum(tone_map(grey, operator="clip", white=8.0)) == pytest.approx(0.5)
    assert lum(tone_map(grey, operator="aces", white=4.0)) == pytest.approx(1)
    # exposure in stops: +1 doubles L before the curve
    assert lum(tone_map(grey, operator="clip", white=8.0, exposure=1)) == pytest.approx(1)
    assert lum(tone_map(grey, operator="clip", white=8.0, exposure=-1)) == pytest.approx(0.25)
    mid = lambda img: (img @ LUM)[0, 1]  # noqa: E731   (Reinhard maps the brightest pixel to 1 at any exposure)
    assert mid(tone_map(grey, exposure=1)) > mid(tone_map(grey)) > mid(tone_map(grey, exposure=-2))


def test_bad_tone_map_options():
    with pytest.raises(ValueError, match="tone mapping"):
        tone_map(SCENE, operator="drago")
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError, match="exposure"):
            tone_map(SCENE, exposure=bad)
    for bad in (0.0, -1.0, float("nan")):
        with pytest.raises(ValueError, match="white"):
            tone_map(SCENE, white=bad)


def test_load_image_passes_tone_map_options(tmp_path):
    path = tmp_path / "a.hdr"
    path.write_bytes(write_hdr(SCENE))
    lin = read_hdr(path.read_bytes())
    assert np.array_equal(load_image(path), np.clip(encode_srgb(_old_tone_map(lin)), 0, 1))
    for op in TONE_MAPS:
        got = load_image(path, tone_map=op, exposure=0.5, white=6.0)
        assert np.allclose(got, np.clip(encode_srgb(tone_map(lin, 6.0, op, 0.5)), 0, 1))
    assert load_image(path, exposure=2).mean() > load_image(path).mean()
    wide = load_image(path, wide=True, tone_map="aces")
    assert isinstance(wide, WideImage)
    with pytest.raises(ValueError, match="tone mapping"):
        load_image(path, tone_map="filmic")
