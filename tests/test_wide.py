"""Wide gamut: Display P3 maths, wide palettes and transfers, and their exports."""

import json

import numpy as np
import pytest

from palette_thief import export, lab_to_rgb, palette, rgb_to_lab, transfer
from palette_thief.wide import (
    P3_TO_SRGB,
    SRGB_TO_P3,
    WideImage,
    decode_srgb,
    encode_srgb,
    from_display_p3,
    in_display_p3,
    in_srgb,
    lab_to_wide,
    to_display_p3,
)


def test_p3_matrix_matches_css_color_4():
    # CSS Color 4's lin_P3_to_lin_sRGB matrix (sample code in the spec), to its printed precision.
    css = np.array([[1.2249401762805598, -0.22494017628055996, 0.0],
                    [-0.042056954709688163, 1.0420569547096881, 0.0],
                    [-0.019637554590334432, -0.07863604555063189, 1.0982736001409663]])
    assert np.allclose(P3_TO_SRGB, css, atol=1e-6)
    assert np.allclose(SRGB_TO_P3 @ P3_TO_SRGB, np.eye(3))
    assert np.allclose(SRGB_TO_P3.sum(1), 1) and np.allclose(P3_TO_SRGB.sum(1), 1)   # white stays white


def test_p3_against_colour_science():
    colour = pytest.importorskip("colour")
    rng = np.random.default_rng(0)
    p3 = rng.random((200, 3))
    ours = from_display_p3(p3)
    xyz = colour.RGB_to_XYZ(p3, colour.RGB_COLOURSPACES["Display P3"], apply_cctf_decoding=True)
    theirs = colour.XYZ_to_RGB(xyz, colour.RGB_COLOURSPACES["sRGB"], apply_cctf_encoding=False)
    assert np.allclose(decode_srgb(ours), theirs, atol=2e-4)


def test_extended_srgb_curve():
    x = np.linspace(-1, 2, 301)
    assert np.allclose(encode_srgb(decode_srgb(x)), x)
    assert np.allclose(decode_srgb(-x), -decode_srgb(x))   # mirrored about 0
    inside = np.linspace(0, 1, 51)
    assert np.allclose(decode_srgb(inside), np.where(inside <= 0.04045, inside / 12.92, ((inside + 0.055) / 1.055) ** 2.4))
    # rgb_to_lab takes extended sRGB too, consistently with the curve
    c = from_display_p3(np.array([[1.0, 0, 0], [0, 1, 0], [0, 0, 1]]))
    assert np.allclose(lab_to_wide(rgb_to_lab(c), "p3"), c, atol=1e-6)


def test_gamut_checks_and_mapping():
    p3_red = from_display_p3(np.array([1.0, 0, 0]))
    assert not in_srgb(p3_red) and in_display_p3(p3_red)
    assert np.allclose(to_display_p3(p3_red), [1, 0, 0], atol=1e-9)
    lab = rgb_to_lab(p3_red)
    assert np.allclose(lab_to_wide(lab, "srgb"), lab_to_rgb(lab, "map"), atol=1e-6)
    # far beyond P3 (a laser green): mapped onto P3's edge, keeping lightness and hue
    laser = np.array([[88.0, -150.0, 120.0]])
    out = lab_to_wide(laser, "p3")
    assert in_display_p3(out, 1e-6).all() and not in_srgb(out).all()
    back = rgb_to_lab(out)[0]
    assert abs(back[0] - laser[0, 0]) < 3
    assert abs(np.degrees(np.arctan2(back[2], back[1]) - np.arctan2(120, -150))) < 6
    with pytest.raises(ValueError, match="gamut"):
        lab_to_wide(laser, "rec2020")


def test_wide_image_marks_extended_pictures():
    plain = np.full((4, 4, 3), 1.2)
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        palette(plain, 2)
    wide = WideImage(plain * 0.5 + np.linspace(-0.2, 0.2, 4)[:, None, None])
    palette(wide, 2)   # accepted
    with pytest.raises(ValueError):
        WideImage(np.full((2, 2, 3), 5.0))
    with pytest.raises(ValueError):
        WideImage(np.full((2, 2, 3), np.nan))
    assert type(wide + 1) is np.ndarray   # arithmetic gives plain arrays


def _vivid_p3_picture():
    rng = np.random.default_rng(3)
    p3 = np.zeros((60, 90, 3))
    p3[:, :30] = [0.95, 0.1, 0.05]    # a red only P3 can show
    p3[:, 30:60] = [0.1, 0.9, 0.2]    # and a green
    p3[:, 60:] = [0.5, 0.5, 0.55]
    return WideImage(from_display_p3(np.clip(p3 + rng.normal(0, 0.01, p3.shape), 0, 1)))


def test_wide_palette_keeps_p3_colours():
    img = _vivid_p3_picture()
    wide, shares = palette(img, 3, gamut="p3")
    assert isinstance(wide, WideImage)
    assert (~in_srgb(wide)).sum() == 2 and in_display_p3(wide, 1e-6).all()
    assert np.allclose(np.sort(to_display_p3(wide)[:, 0]), [0.1, 0.5, 0.95], atol=0.03)
    narrow, _ = palette(img, 3)   # the default fits sRGB, as before
    assert in_srgb(narrow).all() and type(narrow) is np.ndarray
    for space in ("oklab", "rgb"):
        assert in_display_p3(palette(img, 3, space=space, gamut="p3")[0], 1e-6).all()
    with pytest.raises(ValueError, match="gamut"):
        palette(img, 3, gamut="rec2020")


def test_wide_palette_exports():
    wide, shares = palette(_vivid_p3_picture(), 3, gamut="p3")
    css = export(wide, shares, "css")
    assert "@media (color-gamut: p3)" in css and css.count("color(display-p3 ") == 3
    hexes = export(wide, shares, "hex").split()
    assert all(len(h) == 7 for h in hexes)
    rows = json.loads(export(wide, shares, "json"))["colours"]
    assert all(len(r["display_p3"]) == 3 for r in rows)
    tokens = json.loads(export(wide, shares, "tokens"))["palette"]
    assert tokens["1"]["$value"]["colorSpace"] == "display-p3"
    # an sRGB palette's exports are unchanged: no P3 block
    narrow, s = palette(_vivid_p3_picture(), 3)
    assert "display-p3" not in export(narrow, s, "css") + export(narrow, s, "json") + export(narrow, s, "tokens")


@pytest.mark.parametrize("smooth", [True, False])
def test_wide_transfer(smooth):
    img = _vivid_p3_picture()
    src, shares = palette(img, 3, gamut="p3")
    out = transfer(img, src[::-1], source_shares=shares[::-1], gamut="p3", smooth=smooth)
    assert isinstance(out, WideImage) and out.shape == img.shape
    assert in_display_p3(out.reshape(-1, 3), 1e-4).all() and not in_srgb(out.reshape(-1, 3)).all()
    flat = transfer(img, src, source_shares=shares, smooth=smooth)   # default gamut: plain sRGB
    assert type(flat) is np.ndarray and flat.min() >= 0 and flat.max() <= 1
    same = transfer(img, src, gamut="p3", mask=np.zeros(img.shape[:2]), smooth=smooth)
    assert np.allclose(same, img, atol=1e-4)
