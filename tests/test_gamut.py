"""Gamut mapping: colours a screen can't show keep their lightness and hue, and give up colourfulness."""
import numpy as np
import pytest

from palette_thief import lab_to_rgb, palette, rgb_to_lab, transfer
from palette_thief.core import _lab_to_linear, _linear_to_oklab, rgb_to_oklab
from palette_thief.scenes import SCENES


def hue(ok):
    return np.degrees(np.arctan2(ok[..., 2], ok[..., 1]))


def turn(a, b):
    return np.abs((a - b + 180) % 360 - 180)


def out_of_gamut(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    lab = rng.random((n, 3)) * [90, 260, 260] + [5, -130, -130]
    lin = _lab_to_linear(lab)
    return lab[np.any((lin < -1e-6) | (lin > 1 + 1e-6), 1)]


def intended_oklab(lab):
    """The colour Lab asks for, in OKLab, before any clipping."""
    return _linear_to_oklab(_lab_to_linear(lab))


def test_colours_a_screen_can_show_are_untouched():
    rgb = np.random.default_rng(1).random((2000, 3))
    lab = rgb_to_lab(rgb)
    np.testing.assert_array_equal(lab_to_rgb(lab, gamut="map"), lab_to_rgb(lab))


def test_mapped_colours_are_in_range():
    out = lab_to_rgb(out_of_gamut(), gamut="map")
    assert out.min() >= 0 and out.max() <= 1


def test_mapping_keeps_hue_and_lightness_better_than_clipping():
    lab = out_of_gamut()
    want = intended_oklab(lab)
    keep = (want[:, 0] > 0.05) & (want[:, 0] < 0.95)
    lab, want = lab[keep], want[keep]
    mapped, clipped = (rgb_to_oklab(lab_to_rgb(lab, gamut=g)) for g in ("map", "clip"))
    coloured = np.hypot(mapped[:, 1], mapped[:, 2]) > 0.05
    assert turn(hue(mapped), hue(want))[coloured].mean() < 0.5 * turn(hue(clipped), hue(want))[coloured].mean()
    assert np.abs(mapped[:, 0] - want[:, 0]).mean() < 0.5 * np.abs(clipped[:, 0] - want[:, 0]).mean()
    # Within the just-noticeable difference (0.02 in OKLab) of the line of lesser chroma at the same hue.
    assert np.abs(mapped[:, 0] - want[:, 0]).max() < 0.021


def test_lighter_than_white_is_white_and_darker_than_black_is_black():
    out = lab_to_rgb(np.array([[105.0, 40, -60], [130, 0, 0], [-5, 30, 30]]), gamut="map")
    np.testing.assert_allclose(out, [[1, 1, 1], [1, 1, 1], [0, 0, 0]])


def test_float32_stays_float32():
    lab = out_of_gamut(200).astype(np.float32)
    out = lab_to_rgb(lab, gamut="map")
    assert out.dtype == np.float32
    np.testing.assert_allclose(out, lab_to_rgb(lab.astype(np.float64), gamut="map"), atol=1e-5)


def test_unknown_gamut_is_refused():
    with pytest.raises(ValueError, match="gamut"):
        lab_to_rgb(np.zeros((1, 3)), gamut="squash")
    with pytest.raises(ValueError, match="gamut"):
        transfer(np.zeros((4, 4, 3)), np.eye(3), gamut="squash")


def test_transfer_maps_by_default_and_clips_on_request():
    colours, shares = palette(SCENES["neon"](), 5)
    target = SCENES["sunset"]()
    mapped = transfer(target, colours, source_shares=shares, lightness=1)
    clipped = transfer(target, colours, source_shares=shares, lightness=1, gamut="clip")
    assert mapped.min() >= 0 and mapped.max() <= 1
    assert not np.array_equal(mapped, clipped)   # neon colours on a sunset do leave the gamut
    same = np.all(np.abs(mapped - clipped) < 1e-6, -1)
    assert same.mean() > 0.5                     # but only some pixels change
