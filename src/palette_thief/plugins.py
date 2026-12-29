"""Plugins: other clustering methods for palettes, and other matching methods for transfers.

Two registries hold them by name:

- ``clustering``: ``fn(x, k, seed) -> (centres, labels)``. ``x`` is an (n, 3) float array of sampled pixels in
  the palette's colour space (CIELAB unless ``space`` says otherwise), ``k`` the number of colours wanted and
  ``seed`` an int to make the result repeatable. It returns ``centres`` (k', 3), with ``1 <= k' <= k``, in the
  same space, and ``labels`` (n,), the index of each pixel's centre. ``"kmeans"`` (k-means++ with automatic
  restarts, what ``palette`` uses) is built in. ``Palette.from_image(..., method="name")`` uses this registry.
- ``matching``: ``fn(a, b, cost) -> plan``. ``a`` (n,) and ``b`` (m,) are masses that each sum to 1, ``cost``
  is (n, m); ``plan`` is (n, m), how much of ``a[i]`` goes to ``b[j]``, with rows summing to ``a``. Built in:
  ``"transport"`` (exact optimal transport) and ``"sinkhorn"`` (entropy-regularised, as ``transfer`` uses it).
  ``"rank"`` pairs colours by lightness and does not fit this shape, so it stays a special case in ``transfer``.

Register a plugin in code with the decorator::

    from palette_thief.plugins import clustering

    @clustering.register("median-cut")
    def median_cut(x, k, seed):
        ...
        return centres, labels

or, from an installed package, with an entry point in its ``pyproject.toml``, loaded the first time the name
is asked for (importing palette_thief never imports plugins)::

    [project.entry-points."palette_thief.clustering"]
    median-cut = "my_package.clustering:median_cut"

    [project.entry-points."palette_thief.matching"]
    greedy = "my_package.matching:greedy"

A name registered in code wins over an entry point of the same name, and nothing can replace a built-in
without ``replace=True``.
"""
from __future__ import annotations

import importlib.metadata
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np

from .errors import InvalidOptionError, PluginError

__all__ = ["Registry", "check_clustering_result", "check_matching_result", "clustering", "matching"]


class Registry:
    """Named plugins of one kind, from code (``register``) or from installed packages (entry points)."""

    def __init__(self, group: str, kind: str, builtins: dict[str, Callable] | None = None):
        self.group = group          # the entry-point group installed packages advertise plugins in
        self.kind = kind            # what the plugins do, for messages
        self._builtins = dict(builtins or {})
        self._registered: dict[str, Callable] = {}
        self._entry_points: dict[str, Any] | None = None   # found lazily, loaded only when asked for

    def register(self, name: str, fn: Callable | None = None, *, replace: bool = False):
        """Register ``fn`` under ``name``; without ``fn``, a decorator that does so. Returns ``fn``."""
        if not isinstance(name, str) or not name:
            raise InvalidOptionError(f"a {self.kind} plugin needs a non-empty name")

        def add(f: Callable) -> Callable:
            if not callable(f):
                raise PluginError(f"{self.kind} plugin {name!r} is not callable")
            if not replace and (name in self._builtins or name in self._registered):
                raise InvalidOptionError(f"a {self.kind} method called {name!r} is already registered (pass replace=True to replace it)")
            self._registered[name] = f
            return f

        return add if fn is None else add(fn)

    def unregister(self, name: str) -> None:
        """Remove a plugin registered with ``register`` (built-ins and entry points stay)."""
        self._registered.pop(name, None)

    def _discover(self) -> dict[str, Any]:
        if self._entry_points is None:
            try:
                found = importlib.metadata.entry_points(group=self.group)
            except Exception:   # a broken installed distribution must not stop the built-ins working
                found = []
            self._entry_points = {ep.name: ep for ep in found}
        return self._entry_points

    def refresh(self) -> None:
        """Look for entry points again (after installing a package while the program runs)."""
        self._entry_points = None

    def names(self) -> list[str]:
        """Every available name: built-ins, registered plugins and installed entry points."""
        return sorted(set(self._builtins) | set(self._registered) | set(self._discover()))

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self.names()

    def __iter__(self) -> Iterator[str]:
        return iter(self.names())

    def get(self, name: str) -> Callable:
        """The plugin called ``name``, loading it from its package if it is an entry point not used yet."""
        if name in self._registered:
            return self._registered[name]
        if name in self._builtins:
            return self._builtins[name]
        ep = self._discover().get(name)
        if ep is None:
            raise InvalidOptionError(f"unknown {self.kind} method {name!r}; choose from {', '.join(self.names())}")
        try:
            fn = ep.load()
        except Exception as e:
            raise PluginError(f"could not load {self.kind} plugin {name!r} ({ep.value}): {type(e).__name__}: {e}") from e
        if not callable(fn):
            raise PluginError(f"{self.kind} plugin {name!r} ({ep.value}) is not callable")
        self._registered[name] = fn
        return fn


def check_clustering_result(name: str, result, n: int, k: int) -> tuple[np.ndarray, np.ndarray]:
    """A clustering plugin's ``(centres, labels)``, checked: (k', 3) finite centres with 1 <= k' <= k, and one
    label per point naming one of them."""
    try:
        centres, labels = result[0], result[1]
        centres = np.asarray(centres, dtype=float)
        labels = np.asarray(labels)
    except Exception as e:
        raise PluginError(f"clustering plugin {name!r} must return (centres, labels): {e}") from e
    if centres.ndim != 2 or centres.shape[1] != 3 or not 1 <= len(centres) <= k or not np.isfinite(centres).all():
        raise PluginError(f"clustering plugin {name!r} returned centres of shape {centres.shape}; expected (k', 3) finite, 1 <= k' <= {k}")
    if labels.shape != (n,) or not np.issubdtype(labels.dtype, np.integer) or (n and (labels.min() < 0 or labels.max() >= len(centres))):
        raise PluginError(f"clustering plugin {name!r} returned labels of shape {labels.shape}; expected ({n},) whole numbers "
                          f"from 0 to {len(centres) - 1}")
    return centres, labels.astype(np.intp)


def check_matching_result(name: str, plan, n: int, m: int) -> np.ndarray:
    """A matching plugin's plan, checked: (n, m), finite, not negative, every row with some mass."""
    try:
        plan = np.asarray(plan, dtype=float)
    except Exception as e:
        raise PluginError(f"matching plugin {name!r} must return an (n, m) array: {e}") from e
    if plan.shape != (n, m) or not np.isfinite(plan).all() or (plan < 0).any() or (plan.sum(1) <= 0).any():
        raise PluginError(f"matching plugin {name!r} returned a plan of shape {plan.shape}; expected ({n}, {m}), finite, "
                          "not negative, with mass in every row")
    return plan


def _kmeans(x, k, seed):
    from .core import kmeans

    centres, labels, _ = kmeans(x, k, seed=seed, restarts="auto")
    return centres, labels


def _transport(a, b, cost):
    from .core import transport_plan

    return transport_plan(a, b, cost, method="exact")


def _sinkhorn(a, b, cost):
    from .core import _MATCH_REG, transport_plan

    return transport_plan(a, b, cost, method="sinkhorn", reg=_MATCH_REG)


clustering = Registry("palette_thief.clustering", "clustering", {"kmeans": _kmeans})
matching = Registry("palette_thief.matching", "matching", {"transport": _transport, "sinkhorn": _sinkhorn})
