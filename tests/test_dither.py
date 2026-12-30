"""Dithered posterise: Floyd–Steinberg in CIELAB, and ordered dithering with Bayer and blue-noise maps."""
import numpy as np
import pytest

from palette_thief import posterise, rgb_to_lab
from palette_thief.dither import bayer_matrix, blue_noise, floyd_steinberg
from palette_thief.scenes import SCENES

METHODS = ["floyd-steinberg", "bayer", "blue-noise"]
BW = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
PAL = np.array([[0.1, 0.1, 0.3], [0.9, 0.3, 0.2], [0.95, 0.9, 0.6], [0.2, 0.6, 0.3]])


@pytest.mark.parametrize("method", METHODS)
def test_dithered_output_uses_only_palette_colours_and_keeps_alpha(method):
    img = SCENES["sunset"]()[::3, ::3]
    rgba = np.concatenate([img, np.linspace(0, 1, img.shape[0] * img.shape[1]).reshape(*img.shape[:2], 1)], -1)
    out = posterise(rgba, PAL, dither=method)
    assert out.shape == rgba.shape
    np.testing.assert_array_equal(out[..., 3], rgba[..., 3])
    used = np.unique(out[..., :3].reshape(-1, 3), axis=0)
    assert all((np.abs(PAL - u).sum(1) == 0).any() for u in used)
    assert len(used) > 1


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("grey", [0.2, 0.5, 0.73])
def test_a_flat_area_keeps_its_average_colour(method, grey):
    img = np.full((64, 64, 3), grey)
    want = rgb_to_lab(img).mean((0, 1))
    plain = np.linalg.norm(rgb_to_lab(posterise(img, BW)).mean((0, 1)) - want)
    dithered = np.linalg.norm(rgb_to_lab(posterise(img, BW, dither=method)).mean((0, 1)) - want)
    assert dithered < plain / 5
    assert dithered < 2.5   # within about one just-noticeable difference


@pytest.mark.parametrize("method", METHODS)
def test_dithering_is_deterministic_and_none_is_plain_posterise(method):
    img = SCENES["forest"]()[::4, ::4]
    np.testing.assert_array_equal(posterise(img, PAL, dither=method), posterise(img, PAL, dither=method))
    np.testing.assert_array_equal(posterise(img, PAL, dither=None), posterise(img, PAL))


@pytest.mark.parametrize("method", ["bayer", "blue-noise"])
def test_ordered_dithering_lines_up_across_bands(method, monkeypatch):
    # Big pictures are dithered in bands of rows; the threshold map must continue across them seamlessly.
    import palette_thief.core.recolour as recolour

    img = SCENES["sunset"]()[::2, ::2]
    whole = posterise(img, PAL, dither=method)
    monkeypatch.setattr(recolour, "_CHUNK", 4 * img.shape[1] * 7)   # bands of 7 rows
    np.testing.assert_array_equal(posterise(img, PAL, dither=method), whole)


def test_floyd_steinberg_diffuses_error_like_the_textbook_loop():
    # The wavefront order must give exactly what the plain pixel-by-pixel loop gives.
    rng = np.random.default_rng(5)
    lab = rgb_to_lab(rng.random((24, 31, 3)))
    pal = rgb_to_lab(PAL)
    h, w = lab.shape[:2]
    buf = np.zeros((h + 1, w + 2, 3))
    buf[:h, 1:-1] = lab
    want = np.empty((h, w), int)
    lo, hi = pal.min(0), pal.max(0)
    for y in range(h):
        for x in range(w):
            v = np.clip(buf[y, x + 1], lo, hi)
            i = int(((pal - v) ** 2).sum(1).argmin())
            want[y, x] = i
            e = v - pal[i]
            buf[y, x + 2] += e * 7 / 16
            buf[y + 1, x] += e * 3 / 16
            buf[y + 1, x + 1] += e * 5 / 16
            buf[y + 1, x + 2] += e * 1 / 16
    np.testing.assert_array_equal(floyd_steinberg(lab, pal), want)
    for shape in ((1, 7), (6, 1), (1, 1)):   # single rows and columns
        assert floyd_steinberg(lab[: shape[0], : shape[1]], pal).shape == shape


def test_bayer_matrix_is_the_classic_one():
    np.testing.assert_array_equal(bayer_matrix(2) * 4 - 0.5, [[0, 2], [3, 1]])
    m = bayer_matrix(8)
    assert sorted((m * 64 - 0.5).round().astype(int).ravel()) == list(range(64))
    with pytest.raises(ValueError):
        bayer_matrix(6)


def _low_frequency_share(t):
    """Share of the map's spectral energy (without the mean) at the lowest frequencies, radius < side / 8."""
    side = t.shape[0]
    p = np.abs(np.fft.fft2(t - t.mean())) ** 2
    f = np.fft.fftfreq(side) * side
    r = np.hypot(f[:, None], f[None, :])
    low = (r > 0) & (r < side / 8)
    return p[low].sum() / p.sum() / (low.sum() / (side * side - 1))   # 1 for white noise on average


def test_blue_noise_map_is_a_permutation_with_little_low_frequency_energy():
    t = blue_noise()
    assert t.shape == (64, 64)
    assert sorted((t * 4096 - 0.5).round().astype(int).ravel()) == list(range(4096))
    white = np.random.default_rng(0).permutation(4096).reshape(64, 64) / 4096
    assert _low_frequency_share(white) > 0.5
    assert _low_frequency_share(t) < 0.1
    # And at every density its thresholded pattern is evenly spread: no two of the first 5% of pixels touch.
    first = np.argwhere(t < 0.05)
    d = np.abs(first[:, None] - first[None])
    d = np.minimum(d, 64 - d)
    np.fill_diagonal(d[..., 0], 99)
    assert (d.max(-1) > 1).all()
    np.testing.assert_array_equal(blue_noise(), t)   # cached and deterministic


def test_bad_dither_is_refused():
    with pytest.raises(ValueError, match="dither"):
        posterise(np.zeros((4, 4, 3)), BW, dither="atkinson")
