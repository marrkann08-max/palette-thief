"""Inputs that used to be taken silently, crash deep inside, or give a broken result: each is now refused with a
clear message or handled as documented."""
import xml.dom.minidom

import numpy as np
import pytest

from palette_thief import choose_k, export, palette, plan_transfer
from palette_thief.core import _pooled_sample, transport_plan
from palette_thief.errors import InvalidImageError, InvalidOptionError

RNG = np.random.default_rng(0)
IMG = (RNG.random((30, 30, 3)) * 255).astype(np.uint8)


@pytest.mark.parametrize("dtype", [np.int8, np.int16, np.int32, np.int64])
def test_negative_integer_pixels_are_refused(dtype):
    img = IMG.astype(dtype)
    img[0, 0, 0] = -1
    with pytest.raises(InvalidImageError, match="negative"):
        palette(img, 3)


def test_signed_integer_pixels_that_are_not_negative_are_still_read():
    a = palette(IMG.astype(np.int16), 3)[0]
    assert np.isfinite(a).all() and len(a) == 3


@pytest.mark.parametrize("arr", [IMG / 255 + 0.5j, IMG.astype(str), IMG.astype(object), IMG.astype("datetime64[s]")],
                         ids=["complex", "str", "object", "datetime"])
def test_unsupported_data_types_are_refused(arr):
    with pytest.raises(InvalidImageError, match="data type"):
        palette(arr, 3)


@pytest.mark.parametrize("scale", [1.0, 1e300, 1.7e308])
def test_transport_weights_near_the_float_limit_still_give_a_full_plan(scale):
    a, b = np.array([0.25, 0.75]) * scale, np.array([2.0, 2.0])
    plan = transport_plan(a, b, np.array([[0.0, 1.0], [1.0, 0.0]]))
    np.testing.assert_allclose(plan.sum(), 1.0)
    np.testing.assert_allclose(plan.sum(1), [0.25, 0.75])
    np.testing.assert_allclose(plan.sum(0), [0.5, 0.5])


def test_source_shares_near_the_float_limit_are_normalised():
    colours = palette(IMG, 2)[0]
    big = plan_transfer(IMG, colours, source_shares=[1.7e308, 1.7e308])
    equal = plan_transfer(IMG, colours, source_shares=[1, 1])
    np.testing.assert_allclose(big.to_dict()["shifts"], equal.to_dict()["shifts"])


@pytest.mark.parametrize("sample", [0, -5, 2.5, True, "100"])
def test_palette_and_choose_k_need_a_positive_whole_sample(sample):
    with pytest.raises(InvalidOptionError, match="sample"):
        palette(IMG, 3, sample=sample)
    with pytest.raises(InvalidOptionError, match="sample"):
        choose_k(IMG, sample=sample)


@pytest.mark.parametrize("k", [0, -1, 2.0, True])
def test_plan_transfer_needs_a_positive_whole_k(k):
    with pytest.raises(InvalidOptionError, match="k must"):
        plan_transfer(IMG, palette(IMG, 3)[0], k=k)


def _widths(svg):
    doc = xml.dom.minidom.parseString(svg)
    return [float(r.getAttribute("width")) for r in doc.getElementsByTagName("rect")]


@pytest.mark.parametrize("shares", [[2, 2, 4], [0.1, 0.1, 0.2], [0.5e308, 0.5e308, 1e308], [0, 0, 0]])
def test_svg_bars_fill_the_strip_whatever_the_shares_add_to(shares):
    w = _widths(export([[1, 0, 0], [0, 1, 0], [0, 0, 1]], shares, "svg"))
    assert sum(w) == pytest.approx(600, abs=0.02)
    if sum(shares):
        assert w == pytest.approx([150, 150, 300], abs=0.01)


@pytest.mark.parametrize("name", ["a\ufffeb", "a\uffffb", "a\ud800b", "a\udc00b", "a\x01\x0b\x1fb", "a\U0001F3A8b"])
def test_svg_with_any_name_is_well_formed_xml(name):
    svg = export([[1, 0, 0]], None, "svg", name=name)
    title = xml.dom.minidom.parseString(svg.encode("utf-8")).getElementsByTagName("title")[0].firstChild.data
    assert title == ("a\U0001F3A8b" if "\U0001F3A8" in name else "ab")


def _rgba(alpha):
    return np.dstack([IMG, np.full(IMG.shape[:2], alpha, np.uint8)])


def test_a_fully_transparent_frame_is_skipped_in_a_sequence():
    with_blank = palette([_rgba(255), _rgba(0), _rgba(255)], 3)
    assert len(with_blank[0]) == 3 and np.isfinite(with_blank[0]).all()
    assert choose_k([_rgba(0), _rgba(255)]) >= 1


def test_a_sequence_with_no_opaque_pixel_anywhere_is_still_an_error():
    with pytest.raises(InvalidImageError, match="no opaque pixels"):
        palette([_rgba(0), _rgba(0)], 3)


@pytest.mark.parametrize("n,count", [(10, 7), (6000, 7), (5, 9), (6000, 1), (12, 4)])
def test_the_pooled_sample_never_exceeds_its_budget_and_is_spread_evenly(n, count):
    frames = [IMG] * count
    px = _pooled_sample(frames, n, 0)
    assert len(px) == min(n, count * IMG.shape[0] * IMG.shape[1])
    per = [(i + 1) * n // count - i * n // count for i in range(count)]
    assert max(per) - min(per) <= 1


def test_a_plans_arrays_are_read_only_copies():
    colours = palette(IMG, 3)[0]
    plan = plan_transfer(IMG, colours)
    for a in (plan.centres, plan.shifts):
        assert not a.flags.writeable
        with pytest.raises(ValueError):
            a[0, 0] = 99.0
    centres, shifts = plan.centres.copy(), plan.shifts.copy()
    again = type(plan)(centres, shifts)
    centres[0, 0] = 99.0   # changing the caller's arrays afterwards doesn't change the plan
    assert again.centres[0, 0] == plan.centres[0, 0]


@pytest.mark.parametrize("count", [2, 10])
def test_a_wrong_frame_count_is_refused(count):
    colours = palette(IMG, 3)[0]
    with pytest.raises(InvalidOptionError, match="count says"):
        plan_transfer(iter([IMG] * 5), colours, count=count)
    with pytest.raises(InvalidOptionError, match="count says"):
        plan_transfer([IMG] * 5, colours, count=count)


def test_spatial_planning_keeps_a_bounded_evenly_spread_set_of_thumbnails():
    from palette_thief.core import _Thumbnails
    from palette_thief.core.sampling import _THUMBS_KEPT

    for n in (1, _THUMBS_KEPT * 2, _THUMBS_KEPT * 2 + 1, 1000):
        t = _Thumbnails()
        _pooled_sample(iter([IMG] * n), 6000, 0, n, t)
        assert len(t) <= 2 * _THUMBS_KEPT
        assert len(t) == -(-n // t.stride)   # every stride-th frame from the first
        assert n <= 2 * _THUMBS_KEPT or len(t) >= _THUMBS_KEPT


def test_a_long_spatial_plan_is_the_same_from_a_list_or_an_iterator():
    frames = [np.roll(IMG, i, axis=1) for i in range(300)]
    colours = palette(IMG, 3)[0]
    a = plan_transfer(frames, colours, spatial=1.0)
    b = plan_transfer(iter(frames), colours, spatial=1.0, count=300)
    np.testing.assert_array_equal(a.centres, b.centres)
    np.testing.assert_array_equal(a.shifts, b.shifts)
