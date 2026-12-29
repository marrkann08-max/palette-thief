"""Unbalanced and partial optimal transport, and the transfer matches built on them."""
import numpy as np
import pytest

from palette_thief import palette, transfer
from palette_thief.core import rgb_to_lab, transport_plan
from palette_thief.scenes import SCENES


def _problem(n, m, seed):
    r = np.random.default_rng(seed)
    a, b = r.random(n) + 0.05, r.random(m) + 0.05
    return a / a.sum(), b / b.sum(), r.random((n, m)) * 100


def _objective(plan, a, b, cost, reg, reg_m):
    """The unbalanced objective of transport_plan's docstring, with eps and rho relative to the mean cost."""
    eps, rho = reg * cost.mean(), reg_m * cost.mean()

    def kl(x, y):
        with np.errstate(divide="ignore", invalid="ignore"):
            return float(np.sum(np.where(x > 0, x * np.log(x / y), 0) - x + y))

    return (plan * cost).sum() + eps * kl(plan, np.outer(a, b)) + rho * kl(plan.sum(1), a) + rho * kl(plan.sum(0), b)


# ---------- unbalanced ----------

@pytest.mark.parametrize("n, m", [(1, 1), (1, 5), (6, 1), (8, 8), (20, 13)])
def test_unbalanced_plan_is_a_stationary_point(n, m):
    # Small moves of any entry can't lower the (strictly convex) objective: the plan is its minimum.
    a, b, cost = _problem(n, m, n * 10 + m)
    plan = transport_plan(a, b, cost, method="unbalanced", reg=0.05, reg_m=0.5)
    assert plan.min() > 0 and np.isfinite(plan).all()
    best = _objective(plan, a, b, cost, 0.05, 0.5)
    r = np.random.default_rng(0)
    for _ in range(20):
        nudged = plan * np.exp(r.normal(0, 1e-3, plan.shape))
        assert _objective(nudged, a, b, cost, 0.05, 0.5) >= best - 1e-12


def test_unbalanced_approaches_the_balanced_plan_as_reg_m_grows():
    a, b, cost = _problem(12, 9, 3)
    balanced = transport_plan(a, b, cost, method="sinkhorn", reg=0.05)
    gaps = [np.abs(transport_plan(a, b, cost, method="unbalanced", reg=0.05, reg_m=rm) - balanced).max()
            for rm in (0.1, 1, 10, 100, 1e4)]
    assert all(x > y for x, y in zip(gaps, gaps[1:]))
    assert gaps[-1] < 1e-4


def test_unbalanced_drops_mass_that_is_expensive_to_move():
    # One source far from every target: with a weak marginal penalty most of its mass is dropped.
    a, b = np.array([0.5, 0.5]), np.array([1.0])
    cost = np.array([[0.0], [100.0]])
    loose = transport_plan(a, b, cost, method="unbalanced", reg=0.01, reg_m=0.05)
    strict = transport_plan(a, b, cost, method="unbalanced", reg=0.01, reg_m=100)
    assert loose[1, 0] < 0.05 * loose[0, 0]
    assert strict[1, 0] > 0.4


def test_unbalanced_is_symmetric():
    a, b, cost = _problem(7, 5, 11)
    there = transport_plan(a, b, cost, method="unbalanced")
    back = transport_plan(b, a, cost.T, method="unbalanced")
    np.testing.assert_allclose(there, back.T, atol=1e-10)


# ---------- partial ----------

@pytest.mark.parametrize("mass", [0.05, 0.3, 0.7, 0.999])
def test_partial_moves_exactly_the_mass_asked_within_the_marginals(mass):
    a, b, cost = _problem(9, 6, 4)
    plan = transport_plan(a, b, cost, method="partial", mass=mass)
    assert plan.min() >= 0
    assert plan.sum() == pytest.approx(mass, abs=1e-12)
    assert (plan.sum(1) <= a + 1e-12).all() and (plan.sum(0) <= b + 1e-12).all()


def test_partial_cost_grows_with_mass_and_reaches_the_exact_plan():
    a, b, cost = _problem(8, 8, 5)
    costs = [(transport_plan(a, b, cost, method="partial", mass=m) * cost).sum() for m in (0.2, 0.4, 0.6, 0.8, 1.0)]
    assert all(x < y for x, y in zip(costs, costs[1:]))
    # The cost of moving mass m is convex in m: each extra slice of mass costs at least as much as the last.
    steps = np.diff([0.0, *costs])
    assert all(x <= y + 1e-9 for x, y in zip(steps, steps[1:]))
    assert costs[-1] == pytest.approx((transport_plan(a, b, cost) * cost).sum(), abs=1e-12)


def test_partial_takes_the_cheapest_pairs_first():
    # Diagonal pairs are free, the rest expensive: half the mass moves along the cheapest diagonal entries.
    cost = np.full((3, 3), 50.0)
    np.fill_diagonal(cost, [0.0, 1.0, 2.0])
    plan = transport_plan(np.ones(3), np.ones(3), cost, method="partial", mass=0.5)
    np.testing.assert_allclose(np.diag(plan), [1 / 3, 1 / 6, 0], atol=1e-12)
    assert plan.sum() - np.trace(plan) == pytest.approx(0, abs=1e-12)


def test_transport_variant_options_are_checked():
    with pytest.raises(ValueError, match="reg_m"):
        transport_plan([1], [1], np.zeros((1, 1)), method="unbalanced", reg_m=0)
    for mass in (0, -0.1, 1.5):
        with pytest.raises(ValueError, match="mass"):
            transport_plan([1], [1], np.zeros((1, 1)), method="partial", mass=mass)


# ---------- in transfer ----------

def test_unbalanced_match_approaches_sinkhorn_as_strictness_grows():
    img = SCENES["sunset"]()[::4, ::4]
    colours, shares = palette(SCENES["forest"](), 5)
    soft = transfer(img, colours, source_shares=shares, match="sinkhorn")
    gaps = [np.abs(transfer(img, colours, source_shares=shares, match="unbalanced", strictness=s) - soft).max()
            for s in (0.1, 10, 1e4)]
    assert gaps[0] > gaps[1] > gaps[2]
    assert gaps[2] < 1e-3


def test_loose_unbalanced_match_ignores_the_shares():
    # A picture that is all dark blue and a palette that is mostly orange with a little blue: following the
    # shares strictly turns the blue towards orange; a loose match keeps it blue (the nearest palette colour).
    img = np.zeros((16, 16, 3))
    img[:] = [0.1, 0.15, 0.5]
    img[::2, ::2] = [0.12, 0.18, 0.55]   # two shades, so there are two clusters
    colours = np.array([[0.95, 0.55, 0.1], [0.1, 0.2, 0.6]])
    shares = np.array([0.9, 0.1])
    strict = rgb_to_lab(transfer(img, colours, source_shares=shares, match="unbalanced", strictness=100, smooth=False, lightness=1))
    loose = rgb_to_lab(transfer(img, colours, source_shares=shares, match="unbalanced", strictness=0.01, smooth=False, lightness=1))
    blue = rgb_to_lab(colours[1])
    assert np.linalg.norm(loose - blue, axis=-1).mean() < 3
    assert np.linalg.norm(strict - blue, axis=-1).mean() > 20


def test_partial_match_leaves_colours_far_from_the_palette_alone():
    # Half the picture is blue, half a vivid red; the palette is all blues. Matching only half the picture moves
    # the blue half and leaves the red exactly as it was.
    img = np.zeros((20, 20, 3))
    img[:, :10] = [0.2, 0.3, 0.7]
    img[:, 10:] = [0.9, 0.1, 0.1]
    colours = np.array([[0.1, 0.2, 0.5], [0.3, 0.5, 0.9]])
    out = transfer(img, colours, match="partial", fraction=0.5, smooth=False)
    np.testing.assert_allclose(out[:, 10:], img[:, 10:], atol=1e-6)
    assert np.abs(out[:, :10] - img[:, :10]).max() > 0.05
    forced = transfer(img, colours, match="transport", smooth=False)
    assert np.abs(forced[:, 10:] - img[:, 10:]).max() > 0.2   # the balanced match drags the red onto a blue


def test_partial_match_with_the_whole_picture_is_the_exact_match():
    img = SCENES["forest"]()[::4, ::4]
    colours, shares = palette(SCENES["sunset"](), 5)
    np.testing.assert_allclose(transfer(img, colours, source_shares=shares, match="partial", fraction=1.0),
                               transfer(img, colours, source_shares=shares), atol=1e-12)


def test_new_match_options_are_checked():
    img, colours = np.full((4, 4, 3), 0.5), np.array([[0, 0, 0], [1, 1, 1.0]])
    for bad in (0, -1, np.inf, np.nan):
        with pytest.raises(ValueError, match="strictness"):
            transfer(img, colours, match="unbalanced", strictness=bad)
    for bad in (0, 1.2):
        with pytest.raises(ValueError, match="fraction"):
            transfer(img, colours, match="partial", fraction=bad)
