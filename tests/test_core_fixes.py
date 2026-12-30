"""Regression tests for the Sinkhorn sign, wide sRGB palettes, untouched pixels, exported names, atomic palette
writes, structured errors and delta_e's formulas."""
from __future__ import annotations

import numpy as np
import pytest

from palette_thief import cli
from palette_thief.core import delta_e, plan_transfer, rgb_to_lab, transfer, transport_plan
from palette_thief.errors import InvalidImageError, InvalidOptionError, InvalidPaletteError
from palette_thief.export import export
from palette_thief.metrics import FORMULAS, colour_difference, gamut_clipping, picture_difference
from palette_thief.vision import simulate_cvd
from palette_thief.wide import WideImage, lab_to_wide

COLS = np.array([[0.9, 0.1, 0.1], [0.1, 0.2, 0.8]])


def test_sinkhorn_negative_and_mixed_costs_pick_the_cheap_plan():
    for cost in ([[-10.0, -9.0], [-9.0, -10.0]], [[-1.0, 3.0], [3.0, -1.0]]):
        plan = transport_plan([1, 1], [1, 1], cost, method="sinkhorn")
        assert plan[0, 0] > 0.49 and plan[1, 1] > 0.49


def test_sinkhorn_non_negative_costs_are_unchanged_by_the_shift():
    cost = np.random.default_rng(0).random((5, 4))
    a, b = np.ones(5), np.ones(4)
    np.testing.assert_allclose(transport_plan(a, b, cost - cost.min(), method="sinkhorn"),
                               transport_plan(a, b, cost - cost.min() - 3, method="sinkhorn"), atol=1e-9)


def test_unbalanced_with_negative_costs_picks_the_cheap_plan():
    plan = transport_plan([1, 1], [1, 1], [[-10.0, -9.0], [-9.0, -10.0]], method="unbalanced")
    assert plan[0, 0] > 100 * plan[0, 1]


def test_lab_to_wide_srgb_stays_in_range():
    lab = rgb_to_lab(np.array([[1.25, 0.0, 0.0], [-1e-6, 0.0, 0.0], [0.5, 1.1, -0.1]]))
    out = lab_to_wide(lab, "srgb")
    assert out.min() >= 0 and out.max() <= 1


@pytest.mark.parametrize("smooth", [True, False])
def test_strength_zero_returns_the_picture_exactly(smooth):
    img = np.random.default_rng(2).random((20, 24, 3))
    np.testing.assert_array_equal(transfer(img, COLS, strength=0, smooth=smooth), img)
    rgba = np.concatenate([img, np.full((20, 24, 1), 0.5)], -1)
    np.testing.assert_array_equal(transfer(rgba, COLS, strength=0, smooth=smooth), rgba)


def test_strength_zero_on_16_bit_and_wide_pictures():
    img16 = (np.random.default_rng(3).random((10, 10, 3)) * 65535).astype(np.uint16)
    out = transfer(img16, COLS, strength=0)
    np.testing.assert_array_equal(np.round(out * 65535).astype(np.uint16), img16)
    wide = WideImage(np.random.default_rng(4).random((10, 10, 3)) * 0.8 + 0.1)
    out = transfer(wide, COLS, strength=0, gamut="p3")
    assert isinstance(out, WideImage)
    np.testing.assert_array_equal(np.asarray(out), np.asarray(wide))


def test_strength_zero_still_maps_colours_outside_the_gamut():
    wide = WideImage(np.array([[[1.2, 0.0, 0.0], [0.5, 0.5, 0.5]]]))
    out = transfer(wide, COLS, strength=0, gamut="map")
    assert out.min() >= 0 and out.max() <= 1


def test_plan_with_strength_zero_applies_exactly():
    img = np.random.default_rng(5).random((12, 12, 3))
    plan = plan_transfer(img, COLS, strength=0)
    np.testing.assert_array_equal(plan.apply(img, mask=np.full((12, 12), 0.5)), img)


@pytest.mark.parametrize("name, css_name", [("brand colours;", "brand-colours-"), ("a_b-1", "a_b-1"), (";;\n", "palette")])
def test_css_and_scss_names(name, css_name):
    css = export(COLS, None, "css", name=name)
    assert f"--{css_name}-1: " in css and "\n}\n" in css and css.count(";") == len(COLS)
    assert f"${css_name}-1: " in export(COLS, None, "scss", name=name)


def test_scss_name_starting_with_a_digit():
    assert export(COLS, None, "scss", name="2024").startswith("$palette-2024-1: ")


def test_gpl_name_is_one_line_and_svg_is_xml():
    gpl = export(COLS, None, "gpl", name="a\nb\r\x00c")
    assert gpl.splitlines()[1] == "Name: a b c"
    svg = export(COLS, None, "svg", name="<x> & \x01y")
    assert "<title>&lt;x&gt; &amp; y</title>" in svg


def test_cli_palette_write_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "p.css"
    path.write_text("old", encoding="utf-8")

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "export", broken)
    with pytest.raises(RuntimeError):
        cli._write_palette(path, COLS, np.array([0.5, 0.5]), "css", "palette")
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["p.css"]
    monkeypatch.undo()
    cli._write_palette(path, COLS, np.array([0.5, 0.5]), "css", "palette")
    assert "--palette-1" in path.read_text(encoding="utf-8")
    cli._write_palette(tmp_path / "p.ase", COLS, np.array([0.5, 0.5]), "ase", "palette")
    assert (tmp_path / "p.ase").read_bytes()[:4] == b"ASEF"


def test_structured_errors():
    img = np.zeros((4, 4, 3))
    with pytest.raises(InvalidOptionError):
        simulate_cvd(img, "nope")
    with pytest.raises(InvalidOptionError):
        colour_difference(np.zeros(3), np.zeros(3), "nope")
    with pytest.raises(InvalidImageError):
        picture_difference(img, np.zeros((5, 4, 3)))
    with pytest.raises(InvalidOptionError):
        gamut_clipping(np.zeros((1, 3)), "rec2020")
    with pytest.raises(InvalidPaletteError):
        gamut_clipping(np.zeros((1, 2)))
    with pytest.raises(ValueError):   # still ValueErrors
        simulate_cvd(img, "nope")


def test_delta_e_accepts_every_formula():
    rng = np.random.default_rng(6)
    a, b = rng.random((8, 8, 3)), rng.random((8, 8, 3))
    la, lb = rgb_to_lab(a), rgb_to_lab(b)
    assert delta_e(a, b) == float(np.linalg.norm(la - lb, axis=-1).mean())
    for formula in FORMULAS:
        assert delta_e(a, b, formula) == pytest.approx(float(colour_difference(la, lb, formula).mean()), rel=1e-12)
        assert delta_e(a, a, formula) == pytest.approx(0, abs=1e-9)
    with pytest.raises(InvalidOptionError):
        delta_e(a, b, "cmc-2:1")
