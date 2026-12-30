"""Plugins: clustering and matching methods by name, registered in code or found as package entry points."""
import importlib.metadata
import sys
import types

import numpy as np
import pytest

from palette_thief import InvalidOptionError, Palette, PluginError, palette
from palette_thief.plugins import Registry, check_matching_result, clustering, matching
from palette_thief.scenes import SCENES


def toy_quantise(x, k, seed):
    """A toy clustering method: split the points by their first coordinate into k equal-count groups."""
    order = np.argsort(x[:, 0], kind="stable")
    labels = np.empty(len(x), dtype=np.intp)
    labels[order] = np.arange(len(x)) * k // len(x)
    centres = np.stack([x[labels == i].mean(0) for i in range(k)])
    return centres, labels


@pytest.fixture
def toy():
    clustering.register("toy", toy_quantise)
    yield "toy"
    clustering.unregister("toy")


def test_builtins_are_registered():
    assert "kmeans" in clustering.names()
    assert {"transport", "sinkhorn"} <= set(matching.names())


@pytest.mark.parametrize("options", [{"k": 5}, {"k": "auto"}, {"k": 4, "vivid": 0.8, "seed": 2}, {"k": 6, "space": "oklab"},
                                     {"k": 3, "space": "rgb", "gamut": "p3"}])
def test_registry_path_gives_exactly_palette(options):
    """palette(method=...) takes its clustering from the registry; the built-in k-means, also under another name
    (so nothing can short-cut it), gives exactly the k-means answer, and Palette.from_image gives palette's."""
    from palette_thief.core import kmeans

    img = SCENES["sunset"]()
    k = options.pop("k")
    want = palette(img, k, **options)
    clustering.register("kmeans-copy", lambda x, k, seed: kmeans(x, k, seed=seed, restarts="auto")[:2])
    try:
        got = palette(img, k, method="kmeans-copy", **options)
    finally:
        clustering.unregister("kmeans-copy")
    assert np.array_equal(np.asarray(got[0]), np.asarray(want[0])) and np.array_equal(got[1], want[1])
    assert type(got[0]) is type(want[0])
    p = Palette.from_image(img, colours=k, **options)
    assert np.array_equal(np.asarray(p.colours), np.asarray(want[0])) and np.array_equal(p.shares, want[1])


def test_palette_with_a_toy_method(toy):
    img = SCENES["sunset"]()
    colours, shares = palette(img, 4, method=toy)
    assert np.array_equal(colours, Palette.from_image(img, colours=4, method=toy).colours)
    with pytest.raises(InvalidOptionError, match="unknown clustering method"):
        palette(img, 4, method="no-such-method")


def test_a_toy_clustering_plugin(toy):
    img = SCENES["sunset"]()
    p = Palette.from_image(img, colours=4, method=toy)
    assert len(p) == 4 and p.provenance.method == "toy"
    assert not np.array_equal(p.colours, Palette.from_image(img, colours=4).colours)
    assert np.isclose(p.shares.sum(), 1)
    with pytest.raises(InvalidOptionError, match="already registered"):
        clustering.register("toy", toy_quantise)
    clustering.register("toy", toy_quantise, replace=True)


def test_decorator_registration():
    @clustering.register("first-points")
    def first(x, k, seed):
        return x[:k], np.argmin(((x[:, None] - x[None, :k]) ** 2).sum(-1), 1)

    try:
        assert clustering.get("first-points") is first
        assert len(Palette.from_image(SCENES["neon"](), colours=3, method="first-points")) == 3
    finally:
        clustering.unregister("first-points")
    assert "first-points" not in clustering


@pytest.mark.parametrize("bad", [
    lambda x, k, seed: "nonsense",
    lambda x, k, seed: (np.zeros((k + 1, 3)), np.zeros(len(x), int)),          # too many centres
    lambda x, k, seed: (np.zeros((k, 3)), np.zeros(len(x) - 1, int)),          # a label missing
    lambda x, k, seed: (np.zeros((k, 3)), np.full(len(x), k)),                 # a label naming no centre
    lambda x, k, seed: (np.full((k, 3), np.nan), np.zeros(len(x), int)),       # NaN centres
])
def test_bad_plugin_results_are_caught(bad):
    clustering.register("bad", bad)
    try:
        with pytest.raises(PluginError):
            Palette.from_image(SCENES["sunset"](), colours=4, method="bad")
    finally:
        clustering.unregister("bad")


def test_entry_points_load_lazily(monkeypatch):
    module = types.ModuleType("pt_toy_plugin")
    module.quantise = toy_quantise   # type: ignore[attr-defined]
    module.loaded = 0                # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pt_toy_plugin", module)
    eps = [importlib.metadata.EntryPoint("toy-ep", "pt_toy_plugin:quantise", "palette_thief.clustering"),
           importlib.metadata.EntryPoint("broken", "pt_no_such_module:fn", "palette_thief.clustering")]
    calls = []

    def fake_entry_points(group=None):
        calls.append(group)
        return [ep for ep in eps if ep.group == group]

    reg = Registry("palette_thief.clustering", "clustering", {"kmeans": lambda x, k, seed: None})
    monkeypatch.setattr(importlib.metadata, "entry_points", fake_entry_points)
    assert calls == []                      # nothing is looked up until it is needed
    assert reg.names() == ["broken", "kmeans", "toy-ep"]
    assert reg.get("toy-ep") is toy_quantise
    with pytest.raises(PluginError, match="could not load"):
        reg.get("broken")
    with pytest.raises(InvalidOptionError, match="unknown clustering method"):
        reg.get("missing")
    assert calls == ["palette_thief.clustering"]   # found once, then remembered


def test_entry_point_plugin_through_palette(monkeypatch):
    module = types.ModuleType("pt_toy_plugin2")
    module.quantise = toy_quantise   # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pt_toy_plugin2", module)
    ep = importlib.metadata.EntryPoint("toy2", "pt_toy_plugin2:quantise", "palette_thief.clustering")
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda group=None: [ep] if group == ep.group else [])
    clustering.refresh()
    try:
        assert len(Palette.from_image(SCENES["sunset"](), colours=3, method="toy2")) == 3
    finally:
        clustering.unregister("toy2")
        clustering.refresh()


def test_matching_builtins_are_the_transport_solvers():
    from palette_thief import transport_plan

    rng = np.random.default_rng(1)
    a, b, cost = rng.random(4), rng.random(5), rng.random((4, 5))
    a, b = a / a.sum(), b / b.sum()
    assert np.array_equal(matching.get("transport")(a, b, cost), transport_plan(a, b, cost))
    plan = check_matching_result("sinkhorn", matching.get("sinkhorn")(a, b, cost), 4, 5)
    assert np.allclose(plan.sum(1), a)
    with pytest.raises(PluginError):
        check_matching_result("x", np.ones((3, 5)), 4, 5)
    with pytest.raises(PluginError):
        check_matching_result("x", -np.ones((4, 5)), 4, 5)


def nearest(a, b, cost):
    """A toy matching method: each target colour goes, whole, to its cheapest palette colour."""
    plan = np.zeros_like(cost)
    plan[np.arange(len(a)), cost.argmin(1)] = a
    return plan


@pytest.fixture
def nearest_plugin():
    calls = []

    def fn(a, b, cost):
        calls.append(cost.shape)
        return nearest(a, b, cost)

    matching.register("nearest", fn)
    yield calls
    matching.unregister("nearest")


def test_a_toy_matching_plugin_is_used(nearest_plugin):
    from palette_thief import plan_transfer, transfer

    img, (c, sh) = SCENES["sunset"](), palette(SCENES["neon"](), 4)
    plan = plan_transfer(img, c, source_shares=sh, match="nearest")
    assert nearest_plugin and plan.options["match"] == "nearest"
    assert not np.array_equal(plan.shifts, plan_transfer(img, c, source_shares=sh).shifts)
    out = transfer(img, c, source_shares=sh, match="nearest")
    assert np.array_equal(out, plan.apply(img))
    assert len(nearest_plugin) == 2


def test_unknown_and_bad_matching_methods():
    from palette_thief import plan_transfer

    img, c = SCENES["sunset"](), palette(SCENES["neon"](), 4)[0]
    with pytest.raises(InvalidOptionError, match="match must be one of transport, sinkhorn, rank, unbalanced, partial"):
        plan_transfer(img, c, match="no-such-method")
    matching.register("broken", lambda a, b, cost: np.ones((len(a) + 1, len(b))))
    try:
        with pytest.raises(PluginError, match="broken"):
            plan_transfer(img, c, match="broken")
    finally:
        matching.unregister("broken")


def test_cli_offers_registered_matching_methods(nearest_plugin):
    from palette_thief.core import _match_names

    assert _match_names()[:5] == ["transport", "sinkhorn", "rank", "unbalanced", "partial"] and "nearest" in _match_names()
