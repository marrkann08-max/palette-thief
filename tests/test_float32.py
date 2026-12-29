"""The fast paths: float32 Lab conversions and posterise's nearest-colour search."""
import numpy as np

from palette_thief import palette, posterise
from palette_thief.core import _sq_dists, lab_to_rgb, rgb_to_lab
from palette_thief.scenes import SCENES


def test_float64_stays_float64_and_float32_stays_close():
    rgb = np.random.default_rng(0).random((200, 300, 3))
    lab64 = rgb_to_lab(rgb)
    lab32 = rgb_to_lab(rgb.astype(np.float32))
    assert lab64.dtype == np.float64 and lab32.dtype == np.float32
    assert np.abs(lab32 - lab64).max() < 1e-3
    back = lab_to_rgb(lab32)
    assert back.dtype == np.float32
    assert np.abs(back - rgb).max() < 1e-4
    assert rgb_to_lab(np.array([[255, 0, 0]], dtype=np.uint8) / 255).dtype == np.float64


def test_conversions_handle_both_sides_of_each_curve():
    # sRGB is linear below 0.04045 and lightness linear below (6/29)^3; check values on both sides.
    rgb = np.array([[0.0, 0.0, 0.0], [0.01, 0.03, 0.04], [0.05, 0.5, 1.0], [1.0, 1.0, 1.0]])
    for dtype in (np.float64, np.float32):
        np.testing.assert_allclose(lab_to_rgb(rgb_to_lab(rgb.astype(dtype))), rgb, atol=1e-5)
    np.testing.assert_allclose(rgb_to_lab(np.array([1.0, 1.0, 1.0])), [100, 0, 0], atol=1e-4)


def test_posterise_picks_the_nearest_colour():
    img = SCENES["forest"]()
    colours, _ = palette(SCENES["neon"](), 6)
    out = posterise(img, colours)
    d = _sq_dists(rgb_to_lab(img.reshape(-1, 3)), rgb_to_lab(colours))
    chosen = np.argmax((out.reshape(-1, 1, 3) == colours[None]).all(-1), 1)
    best = d.min(1)
    # Every pixel gets a nearest colour, up to float32 rounding where two are equally close.
    assert np.all(d[np.arange(len(d)), chosen] - best < 1e-3)
