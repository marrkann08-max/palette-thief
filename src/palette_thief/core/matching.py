"""Pairing a target's colour clusters with a palette: how far each cluster moves."""
from __future__ import annotations

import numpy as np

from .transport import transport_plan

_MATCHES = ("transport", "sinkhorn", "rank", "unbalanced", "partial")
_MATCH_REG = 0.05          # match="sinkhorn" and "unbalanced": entropy weight, as a fraction of the mean cost


_LIGHTNESS_WEIGHT = 3.0   # in the matching cost, a step in lightness counts three times a step in hue


def _cluster_shifts(centres: np.ndarray, mass: np.ndarray, src: np.ndarray, shares: np.ndarray, match: str,
                    strictness: float = 1.0, fraction: float = 1.0) -> np.ndarray:
    """How far each target cluster (with its share ``mass`` of the target) moves in Lab, (kt, 3), before
    strength and lightness scaling."""
    kt, k = len(centres), len(src)
    if kt == 1 and match not in ("unbalanced", "partial"):
        return src[np.argmax(shares)][None] - centres   # a one-colour target takes the palette's most common colour
    if match == "rank":
        t_order, s_order = np.argsort(centres[:, 0]), np.argsort(src[:, 0])
        ranks = np.round(np.arange(kt) * (k - 1) / (kt - 1)).astype(int)
        shift = np.empty((kt, 3))
        shift[t_order] = src[s_order[ranks]] - centres[t_order]
        return shift
    weight = np.array([_LIGHTNESS_WEIGHT, 1.0, 1.0])
    cost = (((centres[:, None] - src[None]) ** 2) * weight).sum(-1)
    a = mass / mass.sum()
    if match == "partial":
        # Only ``fraction`` of the target moves, the part that is cheapest to move. A cluster keeps the share of
        # itself that stays behind where it is, so a colour far from every palette colour keeps its colour.
        plan = transport_plan(a, shares, cost, method="partial", mass=fraction)
        return (plan @ src - plan.sum(1, keepdims=True) * centres) / a[:, None]
    if match == "unbalanced":
        plan = transport_plan(a, shares, cost, method="unbalanced", reg=_MATCH_REG, reg_m=strictness)
    else:   # "transport", "sinkhorn" or a plugin: through the matching registry (palette_thief.plugins)
        from ..plugins import check_matching_result, matching

        solve = matching.get(match)
        plan = solve(a, shares, cost)
        if solve is not matching._builtins.get(match):   # the built-ins' plans are right by construction
            plan = check_matching_result(match, plan, kt, k)
    got = plan.sum(1, keepdims=True)
    # Each cluster moves to the mean of what it receives (unbalanced plans can leave a row nearly empty, but
    # never exactly: every entry is an exponential).
    return np.divide(plan @ src, got, out=centres.copy(), where=got > 0) - centres


def _is_matching_plugin(match) -> bool:
    from ..plugins import matching

    return match in matching


def _match_names() -> list[str]:
    """Every ``match`` that ``transfer`` and ``plan_transfer`` accept: the built-in methods, then the matching
    plugins registered in ``palette_thief.plugins.matching`` (in code or by installed packages)."""
    from ..plugins import matching

    return list(_MATCHES) + [name for name in matching.names() if name not in _MATCHES]
