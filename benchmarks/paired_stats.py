"""Paired comparisons for the benchmark: Wilcoxon signed-rank tests, effect sizes, bootstrap intervals, Holm's correction.

Every comparison is between two methods scored on the same photos (or the same photo pairs), so the
differences are paired. Differences are oriented so that a positive value always favours the first
method (Palette Thief's default), whichever way the score runs.

- Wilcoxon signed-rank test (scipy.stats.wilcoxon, two-sided, exact zeros dropped as in Wilcoxon's
  original procedure; the normal approximation with tie correction for large samples).
- Matched-pairs rank-biserial correlation (Kerby 2014, "The simple difference formula", Comprehensive
  Psychology 3): (sum of positive ranks - sum of negative ranks) / sum of all ranks, from -1 to 1.
- Cohen's d_z: mean difference over the standard deviation of the differences (Cohen 1988; Lakens 2013).
- Percentile bootstrap 95% interval of the median difference, resampling photos or pairs.
- Holm (1979) step-down correction of the p-values over a family of comparisons.
"""
from __future__ import annotations

import numpy as np
from scipy import stats


def oriented(ours: np.ndarray, other: np.ndarray, better: str) -> np.ndarray:
    """Per-item differences, positive where `ours` is better ("lower" or "higher" is better)."""
    ours, other = np.asarray(ours, float), np.asarray(other, float)
    return other - ours if better == "lower" else ours - other


def rank_biserial(d: np.ndarray) -> float:
    d = d[d != 0]
    if len(d) == 0:
        return 0.0
    r = stats.rankdata(np.abs(d))
    return float((r[d > 0].sum() - r[d < 0].sum()) / r.sum())


def cohen_dz(d: np.ndarray) -> float:
    sd = d.std(ddof=1) if len(d) > 1 else 0.0
    return float(d.mean() / sd) if sd > 0 else 0.0


def bootstrap_median(d: np.ndarray, reps: int = 2000, seed: int = 1) -> tuple[float, float]:
    idx = np.random.default_rng(seed).integers(0, len(d), (reps, len(d)))
    lo, hi = np.percentile(np.median(d[idx], axis=1), [2.5, 97.5])
    return float(lo), float(hi)


def wilcoxon_p(d: np.ndarray) -> float:
    if not np.any(d != 0):
        return 1.0
    return float(stats.wilcoxon(d, zero_method="wilcox", alternative="two-sided").pvalue)


def compare(ours, other, better: str, tie: float) -> dict:
    """Everything reported for one paired comparison. `tie` is the size of difference counted as a tie."""
    d = oriented(ours, other, better)
    lo, hi = bootstrap_median(d)
    return {"n": len(d), "wins": int((d > tie).sum()), "ties": int((np.abs(d) <= tie).sum()), "losses": int((d < -tie).sum()),
            "median": float(np.median(d)), "ci": (lo, hi), "p": wilcoxon_p(d), "r": rank_biserial(d), "dz": cohen_dz(d)}


def holm(p: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (same order as given)."""
    p = np.asarray(p, float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p[i]))
        adj[i] = running
    return adj.tolist()


def fmt_p(p: float) -> str:
    if p < 1e-300:
        return "< 1e-300"
    if p < 0.001:
        return f"{p:.0e}".replace("e-0", "e-")
    return f"{p:.3f}"
