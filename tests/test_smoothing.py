import numpy as np
import pytest

from palette_thief import core
from palette_thief.core import guided_filter, palette, recolour, rgb_to_lab, transfer
from palette_thief.scenes import SCENES


def _brute_box(a, r):
    h, w = a.shape[:2]
    out = np.empty_like(a, dtype=float)
    for y in range(h):
        for x in range(w):
            out[y, x] = a[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].mean((0, 1))
    return out


@pytest.mark.parametrize("shape, r", [((7, 9), 1), ((12, 5, 3), 2), ((6, 6), 10)])
def test_box_mean_matches_brute_force(shape, r):
    a = np.random.default_rng(0).random(shape)
    np.testing.assert_allclose(core._box(a, r), _brute_box(a, r), atol=1e-12)


@pytest.mark.parametrize("shape, s", [((10, 14, 3), 3), ((9, 9, 3), 4), ((8, 6, 3), 1)])
def test_shrink_averages_blocks_including_ragged_edges(shape, s):
    a = np.random.default_rng(1).random(shape)
    got = core._shrink(a, s)
    for i, y in enumerate(range(0, shape[0], s)):
        for j, x in enumerate(range(0, shape[1], s)):
            np.testing.assert_allclose(got[i, j], a[y:y + s, x:x + s].mean((0, 1)))


def test_bilinear_rows_keep_constants_and_same_size_input():
    a = np.random.default_rng(2).random((6, 8, 3))
    np.testing.assert_allclose(core._bilinear_rows(a, 6, 8, 0, 6), a)
    np.testing.assert_allclose(core._bilinear_rows(np.full((3, 4, 3), 0.25), 30, 40, 5, 17), 0.25)


def test_guided_filter_removes_noise_on_flat_guide_but_keeps_a_step():
    rng = np.random.default_rng(3)
    guide = np.zeros((40, 40))
    guide[:, 20:] = 1.0
    p = guide + rng.normal(0, 0.05, guide.shape)
    q = guided_filter(guide, p, r=3, eps=1e-3)
    assert q[:, :18].std() < p[:, :18].std() / 3
    assert q[:, 22:].mean() - q[:, :18].mean() > 0.95


def test_guided_filter_leaves_a_constant_alone():
    guide = np.random.default_rng(4).random((20, 20))
    np.testing.assert_allclose(guided_filter(guide, np.full((20, 20, 3), 7.0), 2, 1e-2), 7.0)


def _grain(img):
    L = rgb_to_lab(img)[..., 0]
    return (L - core._box(L, 1)).std()


def test_smoothed_transfer_does_not_amplify_grain():
    sunset, neon = SCENES["sunset"](), SCENES["neon"]()
    colours = palette(neon, 6)[0]
    # 0.1's pairing at full lightness, where the grain problem was found
    raw = transfer(sunset, colours, smooth=False, match="rank", lightness=1)
    smooth = transfer(sunset, colours, match="rank", lightness=1)
    assert _grain(raw) > 2 * _grain(sunset)
    assert _grain(smooth) < 1.3 * _grain(sunset)


def test_downscaled_smoothing_matches_full_resolution(monkeypatch):
    img = SCENES["forest"]()
    colours = palette(SCENES["sunset"](), 5)[0]
    full = transfer(img, colours)
    monkeypatch.setattr(recolour, "_GUIDE_SIDE", 160)
    fast = transfer(img, colours)
    assert core.delta_e(full, fast) < 3.0


def test_tiny_images_skip_smoothing():
    img = np.random.default_rng(5).random((4, 4, 3))
    colours = np.array([[0.1, 0.1, 0.1], [0.9, 0.5, 0.2]])
    np.testing.assert_allclose(transfer(img, colours), transfer(img, colours, smooth=False))


@pytest.mark.parametrize("smooth", [True, False])
def test_strength_scales_the_transfer(smooth):
    img = SCENES["forest"]()
    colours = palette(SCENES["sunset"](), 6)[0]
    none = transfer(img, colours, strength=0, smooth=smooth)
    np.testing.assert_allclose(none, img, atol=1e-6)
    half, full = transfer(img, colours, strength=0.5, smooth=smooth), transfer(img, colours, smooth=smooth)
    d_half, d_full = core.delta_e(half, img), core.delta_e(full, img)
    assert 0.3 * d_full < d_half < 0.7 * d_full
    with pytest.raises(ValueError):
        transfer(img, colours, strength=1.5)
