"""TransferPlan's own save/load/to_dict/from_dict/fit, and the options a plan records."""
import dataclasses
import json

import numpy as np
import pytest

from palette_thief import InvalidOptionError, Palette, PlanFormatError, TransferPlan, palette, plan_transfer
from palette_thief.scenes import SCENES


def same(a, b):
    return a.centres.tobytes() == b.centres.tobytes() and a.shifts.tobytes() == b.shifts.tobytes() and a.spatial == b.spatial


@pytest.fixture(scope="module")
def pal():
    return palette(SCENES["neon"](), 5)


@pytest.mark.parametrize("options", [{}, {"spatial": 1.0}, {"match": "sinkhorn", "strength": 0.6}, {"match": "rank"},
                                     {"match": "unbalanced", "strictness": 0.5}, {"match": "partial", "fraction": 0.6}])
@pytest.mark.parametrize("smooth", [True, False])
def test_save_and_load_apply_bit_for_bit(tmp_path, pal, options, smooth):
    c, sh = pal
    target = SCENES["sunset"]()
    plan = plan_transfer(target, c, source_shares=sh, **options)
    path = plan.save(tmp_path / "p.plan.json")
    back = TransferPlan.load(path)
    assert type(back) is TransferPlan and same(back, plan)
    assert back.options == plan.options
    assert plan.apply(target, smooth=smooth).tobytes() == back.apply(target, smooth=smooth).tobytes()


def test_plans_record_their_options(pal):
    c, sh = pal
    plan = plan_transfer(SCENES["sunset"](), c, source_shares=sh, seed=3, strength=0.7, match="partial", fraction=0.5)
    assert plan.options == {"k": 5, "seed": 3, "strength": 0.7, "match": "partial", "lightness": 0.5, "spatial": 0.0,
                            "strictness": 1.0, "fraction": 0.5}
    assert "options" not in repr(plan)
    assert TransferPlan(plan.centres, plan.shifts, plan.spatial).options is None
    (field,) = [f for f in dataclasses.fields(TransferPlan) if f.name == "options"]
    assert not field.compare   # options don't count for equality


def test_to_dict_and_from_dict(pal):
    c, sh = pal
    plan = plan_transfer(SCENES["sunset"](), c, source_shares=sh)
    d = json.loads(json.dumps(plan.to_dict()))
    assert d["format"] == "palette-thief.plan" and d["options"] == plan.options
    back = TransferPlan.from_dict(d)
    assert np.array_equal(back.centres, plan.centres) and np.array_equal(back.shifts, plan.shifts)
    assert back.options == plan.options
    with pytest.raises(PlanFormatError):
        TransferPlan.from_dict({"format": "something else"})


def test_fit(pal):
    c, sh = pal
    target = SCENES["sunset"]()
    want = plan_transfer(target, c, source_shares=sh, strength=0.8)
    assert same(TransferPlan.fit(target, c, source_shares=sh, strength=0.8), want)
    p = Palette(c, sh)
    assert same(TransferPlan.fit(target, p, strength=0.8), want)
    with pytest.raises(InvalidOptionError, match="its own shares"):
        TransferPlan.fit(target, p, source_shares=sh)
