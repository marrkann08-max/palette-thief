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
    centres = rng.normal(0, 50, (6, 3)) * np.array([1e-300, 1, 1e300 ** 0.5])
    centres[0, 0] = 5e-324                         # the smallest subnormal
    centres[1, 1] = np.nextafter(1.0, 2.0)         # one ulp above 1
    centres[2, 2] = -0.0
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
