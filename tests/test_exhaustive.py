"""Exhaustive small cases: every problem in a small space checked against a brute-force or textbook answer, so corner
cases (ties, zeros, degenerate plans, gamut edges) are covered by enumeration rather than by luck."""
import itertools
import os
from functools import cache

import numpy as np
import pytest

from palette_thief import (
    best_contrast,
    contrast_ratio,
    lab_to_rgb,
    oklab_to_rgb,
    readable,
    relative_luminance,
    rgb_to_lab,
    rgb_to_oklab,
    transport_plan,
)

# --- optimal transport against brute force ------------------------------------------------------------------------


@cache
def _perms(t: int) -> np.ndarray:
    return np.array(list(itertools.permutations(range(t))), dtype=np.intp)


def _brute_force(a: np.ndarray, b: np.ndarray, cost: np.ndarray) -> float:
    """The cheapest plan's cost for whole-number masses with equal totals T, per unit of mass. The transport polytope's
    vertices are whole-number plans, so the optimum is an assignment of T unit sources to T unit sinks: try them all."""
    src, dst = np.repeat(np.arange(len(a)), a), np.repeat(np.arange(len(b)), b)
    return float(cost[src[None, :], dst[_perms(len(src))]].sum(1).min()) / len(src)


def _masses(n: int, top: int):
    """Every vector of n whole numbers in 0..top that is not all zero."""
    for v in itertools.product(range(top + 1), repeat=n):
        if any(v):
            yield np.array(v)


def _problems():
    """Every size from 1x1 to 4x4: all costs in {0, 1, 2} where that is few enough (n*m <= 4), else random costs in
    {0..3}; masses whole numbers with equal totals of at most 6 (zeros included), so brute force stays small."""
    rng = np.random.default_rng(1234)
    for n, m in itertools.product(range(1, 5), repeat=2):
        pairs = [(a, b) for a in _masses(n, 2) for b in _masses(m, 2) if a.sum() == b.sum() <= 6]
        if n * m <= 4:
            costs = [np.array(c, dtype=float).reshape(n, m) for c in itertools.product(range(3), repeat=n * m)]
            picked = [pairs[i] for i in rng.choice(len(pairs), min(len(pairs), 4), replace=False)]
            yield from ((n, m, a, b, c) for c in costs for a, b in picked)
        else:
            for _ in range(220):
                a, b = pairs[rng.integers(len(pairs))]
                yield n, m, a, b, rng.integers(0, 4, (n, m)).astype(float)


def test_exact_transport_is_optimal_on_every_small_problem():
    count = 0
    for n, m, a, b, cost in _problems():
        plan = transport_plan(a.astype(float), b.astype(float), cost)
        t = a.sum()
        where = f"a={a.tolist()} b={b.tolist()} cost={cost.tolist()}"
        assert plan.shape == (n, m) and plan.min() >= 0, where
        np.testing.assert_allclose(plan.sum(1), a / t, rtol=0, atol=1e-12, err_msg=where)
        np.testing.assert_allclose(plan.sum(0), b / t, rtol=0, atol=1e-12, err_msg=where)
        assert abs((plan * cost).sum() - _brute_force(a, b, cost)) <= 1e-12, where
        count += 1
    assert count > 3000


@pytest.mark.parametrize("method", ["sinkhorn", "partial"])
def test_other_solvers_never_beat_the_optimum(method):
    """Sinkhorn's plan is feasible, so it costs at least the optimum (and close to it for a small reg); the partial plan
    of the whole mass is the exact plan."""
    rng = np.random.default_rng(7)
    for n, m in itertools.product(range(1, 5), repeat=2):
        for _ in range(25):
            pairs = [(a, b) for a in _masses(n, 2) for b in _masses(m, 2) if a.sum() == b.sum() <= 6]
            a, b = pairs[rng.integers(len(pairs))]
            cost = rng.integers(0, 4, (n, m)).astype(float)
            best = _brute_force(a, b, cost)
            if method == "sinkhorn":
                plan = transport_plan(a.astype(float), b.astype(float), cost, method="sinkhorn", reg=0.01)
                np.testing.assert_allclose(plan.sum(1), a / a.sum(), atol=1e-9)
                got = (plan * cost).sum()
                assert best - 1e-9 <= got <= best + 0.1, (a, b, cost)
            else:
                plan = transport_plan(a.astype(float), b.astype(float), cost, method="partial", mass=1.0)
                assert abs((plan * cost).sum() - best) <= 1e-12


# --- colour conversions over a grid of 8-bit colours ---------------------------------------------------------------

STEPS = np.round(np.arange(17) * 255 / 16) / 255                         # 0, 16/255, ..., 255/255
GRID = np.stack(np.meshgrid(STEPS, STEPS, STEPS, indexing="ij"), -1).reshape(-1, 3)
AXES = np.concatenate([np.eye(3)[c] * (np.arange(256)[:, None] / 255) for c in range(3)] + [np.repeat(np.arange(256)[:, None] / 255, 3, 1)])
COLOURS = np.concatenate([GRID, AXES])                                   # the 17^3 grid, each channel alone, every grey


@pytest.mark.parametrize("gamut", ["clip", "map"])
def test_lab_round_trip_on_the_8bit_grid(gamut):
    back = lab_to_rgb(rgb_to_lab(COLOURS), gamut=gamut)
    assert np.abs(back - COLOURS).max() <= 1e-9
    assert np.array_equal(np.round(back * 255), np.round(COLOURS * 255))


def test_oklab_round_trip_on_the_8bit_grid():
    back = oklab_to_rgb(rgb_to_oklab(COLOURS))
    assert np.abs(back - COLOURS).max() <= 1e-9


def test_lab_of_the_grid_is_sane():
    lab = rgb_to_lab(COLOURS)
    assert lab[:, 0].min() >= -1e-9 and lab[:, 0].max() <= 100 + 1e-9
    greys = rgb_to_lab(AXES[-256:])
    assert np.abs(greys[:, 1:]).max() < 1e-4                           # greys have no chroma (D65 white)
    assert np.all(np.diff(greys[:, 0]) > 0)                             # and lightness rises with the grey level
    np.testing.assert_allclose(rgb_to_lab(np.ones(3)), [100, 0, 0], atol=1e-4)
    np.testing.assert_allclose(rgb_to_lab(np.zeros(3)), [0, 0, 0], atol=1e-12)


# --- WCAG contrast on every pair of greys -------------------------------------------------------------------------


def _wcag_luminance(v8: np.ndarray) -> np.ndarray:
    """WCAG 2.x relative luminance, from the spec (its 0.03928 threshold: the same as 0.04045 for 8-bit values)."""
    s = v8 / 255
    lin = np.where(s <= 0.03928, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]


def test_contrast_ratio_matches_the_wcag_formula_on_all_grey_pairs():
    g = np.repeat(np.arange(256)[:, None], 3, 1).astype(float)
    a, b = g[:, None, :], g[None, :, :]
    la, lb = _wcag_luminance(a), _wcag_luminance(b)
    want = (np.maximum(la, lb) + 0.05) / (np.minimum(la, lb) + 0.05)
    got = contrast_ratio(a / 255, b / 255)
    assert got.shape == (256, 256)
    assert np.abs(got - want).max() <= 1e-12
    # Symmetric and 1 on the diagonal, up to the last bit (the broadcast luminances may round differently).
    assert np.abs(got - got.T).max() <= 1e-12 and np.abs(np.diag(got) - 1).max() <= 1e-12
    assert got[0, 255] == pytest.approx(21) and got.min() >= 1
    # Lighter greys always contrast more with black and less with white.
    assert np.all(np.diff(got[0]) > 0) and np.all(np.diff(got[255]) < 0)


def test_relative_luminance_matches_the_wcag_formula_on_the_grid():
    v8 = np.round(COLOURS * 255)
    assert np.abs(relative_luminance(COLOURS) - _wcag_luminance(v8)).max() <= 1e-12


# --- readable() keeps its promise everywhere on a grid -------------------------------------------------------------

# PALETTE_THIEF_EXHAUSTIVE=full checks a finer grid (about 80 s instead of 8).
_FULL = os.environ.get("PALETTE_THIEF_EXHAUSTIVE") == "full"
_LEVELS = np.array([0, 90, 170, 255] if _FULL else [0, 128, 255]) / 255
_GRID = np.stack(np.meshgrid(_LEVELS, _LEVELS, _LEVELS, indexing="ij"), -1).reshape(-1, 3)
_BACKGROUNDS = [[0, 0, 0], [1, 1, 1], [0.5, 0.5, 0.5], [0.46, 0.46, 0.46], [0.86, 0.49, 0.08], [0.1, 0.2, 0.7]]


def _hex(c):
    return np.round(np.clip(c, 0, 1) * 255) / 255


def test_readable_always_passes_once_rounded_to_8_bits():
    """Over a grid of colours, backgrounds and ratios (plus off-grid colours): whenever some colour can reach the
    ratio, readable's answer reaches it as the 8-bit colour a hex code would hold; otherwise the answer is black or
    white. A colour that already passes is returned unchanged."""
    rng = np.random.default_rng(99)
    colours = np.concatenate([_GRID, rng.random((8 if _FULL else 3, 3))])
    backgrounds = np.concatenate([_BACKGROUNDS, rng.random((6 if _FULL else 4, 3))] + ([_GRID[::3]] if _FULL else []))
    for bg in backgrounds:
        most = best_contrast(bg)
        for ratio in (1.5, 3.0, 4.5, 7.0) if _FULL else (3.0, 4.5, 7.0):
            for c in colours:
                got = readable(c, bg, ratio)
                where = f"colour={c.tolist()} bg={bg.tolist()} ratio={ratio}"
                if contrast_ratio(_hex(c), bg) >= ratio:
                    assert np.array_equal(got, c), where
                elif most >= ratio:
                    assert contrast_ratio(_hex(got), bg) >= ratio, where
                    assert np.array_equal(got, _hex(got)), where                 # returned as the 8-bit colour checked
                else:
                    assert any(np.array_equal(got, x) for x in (np.zeros(3), np.ones(3))), where
