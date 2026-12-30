"""Transfer plans saved as versioned JSON: exact round trips, recorded options, and refusing what isn't a plan."""
import json

import numpy as np
import pytest

from palette_thief import (
    InvalidOptionError,
    Palette,
    PlanFile,
    PlanFormatError,
    UnreadableFileError,
    fit_plan,
    load_plan,
    palette,
    plan_from_dict,
    plan_to_dict,
    plan_transfer,
    save_plan,
)
from palette_thief.scenes import SCENES


@pytest.fixture(scope="module")
def pal():
    return palette(SCENES["neon"](), 5)


@pytest.mark.parametrize("options", [{}, {"spatial": 1.0}, {"match": "sinkhorn", "strength": 0.6, "lightness": 0.9}, {"match": "rank"}])
@pytest.mark.parametrize("smooth", [True, False])
def test_saved_plan_applies_bit_for_bit(tmp_path, pal, options, smooth):
    c, sh = pal
    target = SCENES["sunset"]()
    plan = plan_transfer(target, c, source_shares=sh, **options)
    path = save_plan(plan, tmp_path / "p.plan.json")
    back = load_plan(path)
    assert back.plan.centres.dtype == np.float64
    assert np.array_equal(back.centres, plan.centres) and np.array_equal(back.shifts, plan.shifts)
    assert back.spatial == plan.spatial
    a, b = plan.apply(target, smooth=smooth), back.apply(target, smooth=smooth)
    assert a.tobytes() == b.tobytes()


def test_awkward_floats_survive(tmp_path):
    from palette_thief import TransferPlan

    rng = np.random.default_rng(0)
    centres = rng.normal(0, 5, (6, 3)) * np.array([1e-300, 1, 1e1])   # within the ±1000 a plan may hold
    centres[0, 0] = 5e-324                         # the smallest subnormal
    centres[1, 1] = np.nextafter(1.0, 2.0)         # one ulp above 1
    centres[2, 2] = -0.0
    centres[3, 2] = np.nextafter(1000.0, 0.0)      # one ulp inside the bound
    plan = TransferPlan(centres, rng.normal(0, 1, (6, 3)))
    back = load_plan(save_plan(plan, tmp_path / "x.json"))
    assert back.centres.tobytes() == plan.centres.tobytes()
    assert back.shifts.tobytes() == plan.shifts.tobytes()


def test_fit_plan_records_options_and_palette(tmp_path, pal):
    c, sh = pal
    target = SCENES["forest"]()
    fitted = fit_plan(target, c, source_shares=sh, strength=0.5, seed=2)
    ref = plan_transfer(target, c, source_shares=sh, strength=0.5, seed=2)
    assert isinstance(fitted, PlanFile) and np.array_equal(fitted.shifts, ref.shifts)
    assert fitted.options == {"k": None, "seed": 2, "strength": 0.5, "match": "transport", "lightness": 0.5, "spatial": 0.0}
    assert np.array_equal(fitted.palette["colours"], c) and np.array_equal(fitted.palette["shares"], sh)
    back = load_plan(fitted.save(tmp_path / "f.plan.json"))
    assert back.options == fitted.options and back.palette == fitted.palette and back.library_version == fitted.library_version
    assert np.array_equal(back.apply(target), ref.apply(target))
    from_palette = fit_plan(target, Palette(c, sh))
    assert np.array_equal(from_palette.shifts, plan_transfer(target, c, source_shares=sh).shifts)
    with pytest.raises(InvalidOptionError):
        fit_plan(target, c, smooth=False)
    with pytest.raises(InvalidOptionError):
        fit_plan(target, c, strength=2)
    with pytest.raises(InvalidOptionError):
        fit_plan(target, Palette(c, sh), source_shares=sh)


def test_dict_layout(pal):
    c, sh = pal
    plan = plan_transfer(SCENES["sunset"](), c, source_shares=sh)
    d = plan_to_dict(plan, options={"strength": 1.0}, palette={"colours": c, "shares": sh})
    assert d["format"] == "palette-thief.plan" and d["version"] == 1 and isinstance(d["library_version"], str)
    assert len(d["centres"]) == len(d["shifts"]) and d["options"] == {"strength": 1.0}
    json.dumps(d, allow_nan=False)   # plain JSON values only
    assert np.array_equal(plan_from_dict(d).shifts, plan.shifts)


def _good(pal):
    c, sh = pal
    return plan_to_dict(plan_transfer(SCENES["sunset"](), c, source_shares=sh))


@pytest.mark.parametrize("edit, message", [
    (lambda d: d.update(format="palette-thief.palette"), "not a palette-thief transfer plan"),
    (lambda d: d.update(version=2), "newer|version 2"),
    (lambda d: d.update(version="1"), "whole-number"),
    (lambda d: d.update(version=0), "at least 1"),
    (lambda d: d.update(centres=[]), "centres"),
    (lambda d: d["centres"].append([1, 2]), "centres"),
    (lambda d: d["shifts"].pop(), "one shift per centre"),
    (lambda d: d["shifts"][0].__setitem__(0, "1.5"), "shifts"),
    (lambda d: d.update(spatial=5), "spatial"),
    (lambda d: d.update(spatial=1.0), "centres"),   # a spatial plan needs (n, 5) centres
    (lambda d: d.update(options=[1]), "options"),
    (lambda d: d.update(palette={"colours": [[3, 0, 0]]}), "palette"),
])
def test_bad_plans_are_refused(pal, edit, message):
    d = _good(pal)
    edit(d)
    with pytest.raises(PlanFormatError, match=message):
        plan_from_dict(d)


def test_future_version_says_to_upgrade(tmp_path, pal):
    d = _good(pal)
    d["version"] = 7
    d["library_version"] = "9.0.0"
    path = tmp_path / "future.plan.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(PlanFormatError, match="version 7.*9.0.0.*upgrade") as e:
        load_plan(path)
    assert isinstance(e.value, ValueError)


def test_unreadable_files(tmp_path):
    with pytest.raises(UnreadableFileError):
        load_plan(tmp_path / "missing.json")
    (tmp_path / "nan.json").write_text('{"format": "palette-thief.plan", "version": 1, "centres": [[NaN, 0, 0]]}')
    with pytest.raises(PlanFormatError, match="NaN"):
        load_plan(tmp_path / "nan.json")
    (tmp_path / "bin.json").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(PlanFormatError):
        load_plan(tmp_path / "bin.json")
    (tmp_path / "text.json").write_text("not json")
    with pytest.raises(PlanFormatError):
        load_plan(tmp_path / "text.json")


def test_settings_from_a_plan(pal):
    c, sh = pal
    fitted = fit_plan(SCENES["sunset"](), c, source_shares=sh, match="rank")
    s = fitted.settings(smooth=False, gamut="clip")
    assert s["match"] == "rank" and s["smooth"] is False and s["gamut"] == "clip" and len(s["palette"]) == len(c)


@pytest.mark.parametrize("key", ["centres", "shifts"])
@pytest.mark.parametrize("big", [1e4, 1e154, 1.7e308])
def test_a_plan_with_values_far_outside_colour_space_is_refused(key, big):
    # Finite but huge values once made every repainted pixel NaN when the plan was applied.
    d = {"format": "palette-thief.plan", "version": 1, "spatial": 0, "centres": [[50, 0, 0]], "shifts": [[0, 0, 0]]}
    d[key] = [[big, 0, 0]]
    with pytest.raises(PlanFormatError, match="CIELAB"):
        plan_from_dict(d)


def test_any_plan_that_loads_repaints_with_finite_pixels():
    from palette_thief.plans import MAX_PLAN_VALUE
    from palette_thief.scenes import SCENES
    m = MAX_PLAN_VALUE
    d = {"format": "palette-thief.plan", "version": 1, "spatial": 0, "centres": [[m, -m, m], [-m, m, -m]],
         "shifts": [[m, m, -m], [-m, -m, m]]}
    out = plan_from_dict(d).plan.apply(SCENES["neon"]()[::8, ::8])
    assert np.isfinite(out).all() and out.min() >= 0 and out.max() <= 1


def test_a_plan_with_too_many_clusters_is_refused():
    from palette_thief.plans import MAX_PLAN_CLUSTERS
    n = MAX_PLAN_CLUSTERS + 1
    d = {"format": "palette-thief.plan", "version": 1, "spatial": 0, "centres": [[50, 0, 0]] * n, "shifts": [[0, 0, 0]] * n}
    with pytest.raises(PlanFormatError, match="at most"):
        plan_from_dict(d)


def test_plan_and_palette_files_over_the_size_limit_are_refused_unread(tmp_path):
    from palette_thief import Palette, limits
    from palette_thief.errors import UnreadableFileError
    from palette_thief.plans import load_plan
    big = tmp_path / "big.json"
    big.write_text(" " * 5000 + "{}", encoding="utf-8")
    with limits.using(max_data_file_bytes=1000):
        with pytest.raises(UnreadableFileError, match="more than the 1000 allowed"):
            load_plan(big)
        with pytest.raises(UnreadableFileError, match="more than the 1000 allowed"):
            Palette.from_file(big)
    assert limits.DEFAULT.max_data_file_bytes == 16 << 20
