"""WCAG contrast, readable colour suggestions, harmonies, and the ASE and design-token exports."""
import json
import struct

import numpy as np
import pytest

from palette_thief import export, rgb_to_oklab
from palette_thief.design import (
    AA,
    AAA,
    best_contrast,
    best_text_colour,
    contrast_ratio,
    contrast_table,
    harmonies,
    readable,
    relative_luminance,
)
from palette_thief.export import to_ase


def test_contrast_matches_wcag_reference_values():
    assert contrast_ratio([0, 0, 0], [1, 1, 1]) == pytest.approx(21)
    assert contrast_ratio([1, 1, 1], [1, 1, 1]) == pytest.approx(1)
    # #767676 on white is the classic lightest grey that passes AA (4.54:1).
    assert contrast_ratio(np.array([0x76] * 3) / 255, [1, 1, 1]) == pytest.approx(4.54, abs=0.01)
    assert relative_luminance([1, 0, 0]) == pytest.approx(0.2126)


def test_contrast_table_is_symmetric_with_ones_on_the_diagonal():
    t = contrast_table(np.random.default_rng(0).random((5, 3)))
    np.testing.assert_allclose(t, t.T)
    np.testing.assert_allclose(np.diag(t), 1)


@pytest.mark.parametrize("ratio", [AA, AAA])
def test_readable_reaches_the_ratio_and_keeps_the_hue(ratio):
    rng = np.random.default_rng(1)
    for _ in range(40):
        colour, bg = rng.random(3), rng.random(3)
        out = readable(colour, bg, ratio)
        as_hex = np.round(out * 255) / 255
        assert contrast_ratio(as_hex, bg) >= ratio or (best_contrast(bg) < ratio and np.allclose(out, best_text_colour(bg)))
        if contrast_ratio(np.round(colour * 255) / 255, bg) >= ratio:
            np.testing.assert_array_equal(out, colour)
            continue
        a, b = rgb_to_oklab(colour)[1:], rgb_to_oklab(out)[1:]
        if np.hypot(*a) > 0.05 and np.hypot(*b) > 0.03:
            turn = abs((np.degrees(np.arctan2(a[1], a[0]) - np.arctan2(b[1], b[0])) + 180) % 360 - 180)
            assert turn < 12


def test_readable_rejects_impossible_ratios():
    with pytest.raises(ValueError):
        readable([0.5, 0.5, 0.5], [1, 1, 1], 30)


def test_best_text_colour():
    np.testing.assert_array_equal(best_text_colour([0.1, 0.1, 0.2]), [1, 1, 1])
    np.testing.assert_array_equal(best_text_colour([0.95, 0.9, 0.6]), [0, 0, 0])


def test_harmonies_keep_lightness_and_turn_hue():
    base = np.array([0.8, 0.3, 0.2])
    h = harmonies(base)
    assert set(h) == {"complementary", "analogous", "triadic", "split-complementary", "tetradic"}
    L = rgb_to_oklab(base)[0]
    for name, cols in h.items():
        np.testing.assert_array_equal(cols[0], base)
        assert cols.min() >= 0 and cols.max() <= 1
        np.testing.assert_allclose(rgb_to_oklab(cols)[:, 0], L, atol=0.03, err_msg=name)


def test_design_tokens_follow_the_dtcg_format():
    colours = np.array([[1, 0, 0], [0, 0.5, 1]])
    doc = json.loads(export(colours, [0.7, 0.3], "tokens", name="brand"))
    group = doc["brand"]
    assert group["$type"] == "color"
    assert group["1"]["$value"] == {"colorSpace": "srgb", "components": [1, 0, 0], "hex": "#ff0000"}
    assert group["2"]["$description"] == "30.0% of the picture"


def test_ase_is_well_formed():
    colours = np.array([[1, 0, 0], [0, 0.5, 1]])
    data = to_ase(colours, "brand")
    assert data[:4] == b"ASEF"
    major, minor, blocks = struct.unpack(">HHI", data[4:12])
    assert (major, minor, blocks) == (1, 0, 4)   # group start, two colours, group end
    pos, kinds, values = 12, [], []
    for _ in range(blocks):
        kind, length = struct.unpack(">HI", data[pos:pos + 6])
        body = data[pos + 6:pos + 6 + length]
        kinds.append(kind)
        if kind == 1:
            n = struct.unpack(">H", body[:2])[0]
            name = body[2:2 + 2 * n].decode("utf-16-be").rstrip("\0")
            rest = body[2 + 2 * n:]
            assert rest[:4] == b"RGB "
            values.append((name, struct.unpack(">3f", rest[4:16])))
        pos += 6 + length
    assert pos == len(data)
    assert kinds == [0xC001, 1, 1, 0xC002]
    assert values[0][0] == "#ff0000" and values[1][1] == pytest.approx((0, 0.5, 1))


def test_readable_checks_the_hex_code_and_says_when_impossible():
    grey = np.array([0.46, 0.46, 0.46])
    assert best_contrast(grey) < AAA   # nothing reaches 7:1 on a mid grey
    np.testing.assert_array_equal(readable([0.2, 0.4, 0.8], grey, AAA), best_text_colour(grey))
    with pytest.raises(ValueError, match="most any can"):
        readable([0.2, 0.4, 0.8], grey, AAA, strict=True)
    assert best_contrast([1, 1, 1]) == pytest.approx(21) and best_contrast([0, 0, 0]) == pytest.approx(21)
    rng = np.random.default_rng(7)
    for _ in range(200):   # whatever is returned, its hex code passes (when anything can)
        colour, bg = rng.random(3), rng.random(3)
        out = readable(colour, bg, AA)
        if best_contrast(bg) >= AA:
            assert contrast_ratio(np.round(np.clip(out, 0, 1) * 255) / 255, bg) >= AA
