import numpy as np
import pytest

from palette_thief import palette, transfer
from palette_thief.core import rgb_to_lab, transport_plan
from palette_thief.scenes import SCENES


def north_west(a, b):
    """The exact plan when both sides lie on a line in order and the cost is convex: fill in order."""
    plan, i, j = np.zeros((len(a), len(b))), 0, 0
    ra, rb = a[0], b[0]
    while i < len(a) and j < len(b):
        t = min(ra, rb)
        plan[i, j] += t
        ra, rb = ra - t, rb - t
        if ra < 1e-14:
            i += 1
            ra = a[i] if i < len(a) else 0
        if rb < 1e-14:
            j += 1
            rb = b[j] if j < len(b) else 0
    return plan


def test_plan_is_optimal_on_a_line():
    rng = np.random.default_rng(0)
    for _ in range(100):
        n, m = rng.integers(1, 12, 2)
        x, y = np.sort(rng.random(n)), np.sort(rng.random(m))
        a, b = rng.random(n) + 0.01, rng.random(m) + 0.01
        a, b = a / a.sum(), b / b.sum()
        cost = (x[:, None] - y[None]) ** 2
        plan = transport_plan(a, b, cost)
        assert (plan * cost).sum() <= (north_west(a, b) * cost).sum() + 1e-12
        np.testing.assert_allclose(plan.sum(1), a, atol=1e-12)
        np.testing.assert_allclose(plan.sum(0), b, atol=1e-12)


def test_plan_beats_every_permutation_on_equal_masses():
    # With n equal masses each side, an optimal plan can be a permutation, so the cheapest permutation is the optimum.
    from itertools import permutations
    rng = np.random.default_rng(1)
    for _ in range(30):
        cost = rng.random((5, 5)) * 10
        best = min(sum(cost[i, p[i]] for i in range(5)) for p in permutations(range(5))) / 5
        plan = transport_plan(np.ones(5), np.ones(5), cost)
        assert (plan * cost).sum() == pytest.approx(best, abs=1e-12)


def test_plan_scales_masses_and_rejects_bad_input():
    plan = transport_plan([2, 2], [1, 3], np.zeros((2, 2)))
    assert plan.sum() == pytest.approx(1)
    np.testing.assert_allclose(plan.sum(0), [0.25, 0.75])
    with pytest.raises(ValueError):
        transport_plan([0, 0], [1], np.zeros((2, 1)))
    with pytest.raises(ValueError):
        transport_plan([1, 1], [1], np.zeros((3, 1)))


def halves():
    img = np.zeros((20, 20, 3))
    img[:, :10] = [0.15, 0.2, 0.6]    # dark blue, half the picture
    img[:, 10:] = [0.9, 0.85, 0.7]    # light cream, the other half
    return img


def test_transport_follows_how_much_of_the_source_each_colour_covers():
    img = halves()
    colours = np.array([[0.1, 0.4, 0.1], [0.3, 0.6, 0.2], [0.95, 0.9, 0.2]])   # dark green, mid green, yellow
    shares = np.array([0.25, 0.25, 0.5])
    out = rgb_to_lab(transfer(img, colours, source_shares=shares, smooth=False, lightness=1))
    pal = rgb_to_lab(colours)
    # The dark half takes both greens (half the source between them) and the light half the yellow.
    np.testing.assert_allclose(out[0, 0], (pal[0] + pal[1]) / 2, atol=0.5)
    np.testing.assert_allclose(out[0, -1], pal[2], atol=0.5)


def test_matches_differ_and_strength_zero_changes_nothing():
    img, colours = SCENES["forest"](), palette(SCENES["sunset"](), 6)
    results = {m: transfer(img, colours[0], source_shares=colours[1], match=m) for m in ("transport", "rank")}
    assert not np.allclose(results["transport"], results["rank"])
    for m in results:
        # The full-size pass works in float32: within 1e-5 of the input, far below one 8-bit step (0.004).
        np.testing.assert_allclose(transfer(img, colours[0], match=m, strength=0), img, atol=1e-4)


def test_lightness_zero_keeps_the_shading_and_moves_the_colour():
    img, (colours, shares) = SCENES["forest"](), palette(SCENES["sunset"](), 6)
    before = rgb_to_lab(img)
    after = rgb_to_lab(transfer(img, colours, source_shares=shares, lightness=0))
    # Lightness can still move a little where a colour leaves the sRGB gamut and is clipped.
    assert np.abs(after[..., 0] - before[..., 0]).mean() < 1.0
    assert np.abs(after[..., 1:] - before[..., 1:]).mean() > 5
    full = rgb_to_lab(transfer(img, colours, source_shares=shares, lightness=1))
    assert np.abs(full[..., 0] - before[..., 0]).mean() > 5


def test_bad_match_and_shares_are_refused():
    img, colours = halves(), np.array([[0, 0, 0], [1, 1, 1.0]])
    with pytest.raises(ValueError, match="match"):
        transfer(img, colours, match="closest")
    with pytest.raises(ValueError, match="lightness"):
        transfer(img, colours, lightness=1.5)
    for shares in ([1.0], [1, -1], [0, 0], [np.nan, 1]):
        with pytest.raises(ValueError, match="source_shares"):
            transfer(img, colours, source_shares=shares)


# ---------- Sinkhorn ----------

def _problem(n, m, seed):
    r = np.random.default_rng(seed)
    return r.random(n) + 0.05, r.random(m) + 0.05, r.random((n, m)) * 100


@pytest.mark.parametrize("n, m", [(1, 1), (1, 5), (6, 1), (8, 8), (20, 13), (64, 64)])
def test_sinkhorn_plans_move_exactly_the_mass_given(n, m):
    a, b, cost = _problem(n, m, n * 100 + m)
    plan = transport_plan(a, b, cost, method="sinkhorn")
    assert plan.min() >= 0
    np.testing.assert_allclose(plan.sum(1), a / a.sum(), atol=1e-12)
    np.testing.assert_allclose(plan.sum(0), b / b.sum(), atol=1e-12)


def test_sinkhorn_approaches_the_exact_plan_as_reg_shrinks():
    a, b, cost = _problem(12, 9, 3)
    exact = (transport_plan(a, b, cost) * cost).sum()
    gaps = [(transport_plan(a, b, cost, method="sinkhorn", reg=reg) * cost).sum() / exact - 1 for reg in (0.3, 0.1, 0.03, 0.01, 0.001)]
    assert all(g >= -1e-9 for g in gaps)                       # never cheaper than the optimum
    assert all(x >= y - 1e-9 for x, y in zip(gaps, gaps[1:]))  # closer as reg shrinks
    assert gaps[-1] < 1e-3


def test_sinkhorn_spreads_mass_where_exact_picks_one():
    # Two equally cheap targets: the exact plan may send everything to one, Sinkhorn shares it evenly.
    plan = transport_plan([1.0], [1.0, 1.0], np.array([[5.0, 5.0]]), method="sinkhorn")
    np.testing.assert_allclose(plan, [[0.5, 0.5]], atol=1e-12)
    soft = transport_plan([1, 1], [1, 1], np.array([[0.0, 10.0], [10.0, 0.0]]), method="sinkhorn", reg=1.0)
    assert 0 < soft[0, 1] < soft[0, 0]


def test_sinkhorn_handles_zero_masses_and_large_costs():
    plan = transport_plan([0.0, 1.0, 2.0], [3.0, 0.0], np.array([[1.0, 2.0], [1e6, 3.0], [4.0, 1e-9]]), method="sinkhorn")
    assert np.isfinite(plan).all()
    np.testing.assert_allclose(plan.sum(1), [0, 1 / 3, 2 / 3], atol=1e-12)
    np.testing.assert_allclose(plan.sum(0), [1, 0], atol=1e-12)


def test_transport_options_are_checked():
    with pytest.raises(ValueError, match="method"):
        transport_plan([1], [1], np.zeros((1, 1)), method="greedy")
    with pytest.raises(ValueError, match="reg"):
        transport_plan([1], [1], np.zeros((1, 1)), method="sinkhorn", reg=0)


def test_sinkhorn_match_in_transfer():
    from palette_thief import palette, transfer
    from palette_thief.scenes import SCENES

    img = SCENES["sunset"]()[::4, ::4]
    colours, shares = palette(SCENES["forest"](), 5)
    out = transfer(img, colours, source_shares=shares, match="sinkhorn")
    assert out.shape == img.shape and np.isfinite(out).all()
    assert not np.allclose(out, transfer(img, colours, source_shares=shares))   # a different, softer pairing
