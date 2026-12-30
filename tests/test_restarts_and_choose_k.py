"""The exact rules of k-means restarts and of choose_k, which mutation testing showed were loosely pinned down."""

import numpy as np
import pytest

import palette_thief.core.clustering as clustering
from palette_thief import choose_k, kmeans, oklab_to_rgb


class _ScriptedLloyd:
    """Stands in for one k-means run: returns scripted inertias and records how it was called."""

    def __init__(self, inertias):
        self.inertias, self.calls = list(inertias), []

    def __call__(self, x, k, iters, rng, init):
        self.calls.append({"iters": iters, "init": init, "state": rng.bit_generator.state["state"]})
        i = len(self.calls) - 1
        return np.full((k, x.shape[1]), float(i)), np.zeros(len(x), int), self.inertias[i]


@pytest.mark.parametrize("inertias, runs, best", [
    ([100, 99.8, 99.7], 3, 99.7),               # two restarts in a row gain < 0.5%: stop
    ([100, 90, 89.9, 89.8], 4, 89.8),           # a big gain resets the count
    ([100, 99.6, 99.2], 3, 99.2),               # gains of 0.4% count as quiet
    ([100, 99.4, 98.8, 98.3, 98.3, 98.3], 6, 98.3),   # gains of 0.6% and 0.51% are not quiet
    ([100, 101, 102], 3, 100),                  # worse runs are quiet, and the best is kept
    ([100 * 0.98 ** i for i in range(10)], 8, 100 * 0.98 ** 7),   # at most 8 runs
    ([5, 0, 3], 2, 0),                          # a perfect fit stops at once
])
def test_auto_restarts_stopping_rule(monkeypatch, inertias, runs, best):
    fake = _ScriptedLloyd(inertias)
    monkeypatch.setattr(clustering, "_lloyd", fake)
    centres, _, inertia = kmeans(np.zeros((20, 3)), 2, seed=4, restarts="auto")
    assert len(fake.calls) == runs
    assert inertia == pytest.approx(best)
    assert centres[0, 0] == inertias.index(min(inertias[:runs]))   # the best run's centres are returned


def test_restart_seeds_iters_and_init_are_passed_through(monkeypatch):
    fake = _ScriptedLloyd([10, 9, 8, 7])
    monkeypatch.setattr(clustering, "_lloyd", fake)
    kmeans(np.zeros((20, 3)), 2, seed=4, restarts=4, init="random")
    assert len(fake.calls) == 4
    assert all(c["iters"] == 30 and c["init"] == "random" for c in fake.calls)
    want = [np.random.default_rng(4)] + [np.random.default_rng([4, r]) for r in range(1, 4)]
    assert [c["state"] for c in fake.calls] == [g.bit_generator.state["state"] for g in want]
    fake = _ScriptedLloyd([10])
    monkeypatch.setattr(clustering, "_lloyd", fake)
    kmeans(np.zeros((20, 3)), 2, seed=4, iters=7)
    assert len(fake.calls) == 1 and fake.calls[0]["iters"] == 7


def test_fixed_restarts_keep_the_best(monkeypatch):
    fake = _ScriptedLloyd([10, 12, 8, 9])
    monkeypatch.setattr(clustering, "_lloyd", fake)
    _, _, inertia = kmeans(np.zeros((20, 3)), 2, restarts=4)
    assert inertia == 8 and len(fake.calls) == 4


@pytest.mark.parametrize("bad", [0, -1, "many", "2"])
def test_restarts_must_be_positive_or_auto(bad):
    with pytest.raises(ValueError, match="restarts"):
        kmeans(np.random.default_rng(0).random((20, 3)), 2, restarts=bad)


def test_auto_restarts_never_do_worse_than_one_run():
    rng = np.random.default_rng(1)
    x = np.concatenate([rng.normal(c, 0.3, (60, 2)) for c in ((0, 0), (3, 0), (0, 3), (3, 3), (1.5, 1.5))])
    for seed in range(5):
        assert kmeans(x, 5, seed=seed, restarts="auto")[2] <= kmeans(x, 5, seed=seed)[2]


def _blocks(colours_ok, counts):
    """A 1-pixel-high picture made of runs of exact colours (given in OKLab), ``counts`` pixels each."""
    rgb = oklab_to_rgb(np.array(colours_ok, dtype=float))
    return np.repeat(rgb, counts, 0)[None]


def _ok(a):
    return (0.6, a, 0.0)


def test_choose_k_merges_only_closer_than_distinct():
    assert choose_k(_blocks([_ok(0), _ok(0.05)], [500, 500]), distinct=0.06, sample=1000) == 1
    assert choose_k(_blocks([_ok(0), _ok(0.07)], [500, 500]), distinct=0.06, sample=1000) == 2


def test_choose_k_merges_by_share():
    # A (60%) and B (7%) merge first; their merged colour sits near A, so C stays separate.
    pic = _blocks([_ok(0), _ok(0.05), _ok(0.10)], [600, 67, 333])
    assert choose_k(pic, distinct=0.06, min_share=0.01, sample=1000) == 2
    # with B heavy instead, the merged colour moves towards C and swallows it too
    pic = _blocks([_ok(0), _ok(0.05), _ok(0.10)], [67, 600, 333])
    assert choose_k(pic, distinct=0.06, min_share=0.01, sample=1000) == 1


def test_choose_k_drops_only_colours_below_min_share():
    far = [_ok(-0.2), _ok(0.0), _ok(0.2)]
    assert choose_k(_blocks(far, [5, 495, 500]), min_share=0.01, sample=1000) == 2    # 0.5% dropped
    assert choose_k(_blocks(far, [10, 490, 500]), min_share=0.01, sample=1000) == 3   # exactly 1% kept
    assert choose_k(_blocks(far, [15, 485, 500]), min_share=0.01, sample=1000) == 3
    # the smallest colour is the one dropped, and dropping goes on while any is too small
    assert choose_k(_blocks(far + [(0.6, 0.0, 0.2)], [4, 3, 493, 500]), min_share=0.01, sample=1000) == 2


def test_choose_k_through_kmeans():
    rng = np.random.default_rng(2)
    base = _blocks([_ok(-0.15), _ok(0.0), _ok(0.15)], [2000, 2000, 2000])
    noisy = np.clip(base + rng.normal(0, 0.01, base.shape), 0, 1)   # thousands of distinct colours
    assert choose_k(noisy, k_max=8) == 3
    assert choose_k(noisy, k_max=2) <= 2
    assert choose_k(noisy, k_max=1) == 1


@pytest.mark.parametrize("kwargs", [{"k_max": 0}, {"distinct": -0.1}, {"min_share": 1.0}, {"min_share": -0.1}])
def test_choose_k_validates(kwargs):
    with pytest.raises(ValueError):
        choose_k(_blocks([_ok(0)], [10]), **kwargs)
