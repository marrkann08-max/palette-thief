"""Box and guided filters, and shrinking and stretching pictures (for the fast guided filter)."""
from __future__ import annotations

import numpy as np


def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1) x (2r+1) window, from summed-area tables, so the cost doesn't grow with r.

    Windows are cut off at the borders and averaged over the pixels they still cover.
    """
    h, w = a.shape[:2]
    extra = a.shape[2:]

    def window_sum(x: np.ndarray) -> np.ndarray:
        s = np.zeros((h + 1, w + 1) + x.shape[2:])
        s[1:, 1:] = x.cumsum(0).cumsum(1)
        y0, y1 = np.clip(np.arange(h) - r, 0, h), np.clip(np.arange(h) + r + 1, 0, h)
        x0, x1 = np.clip(np.arange(w) - r, 0, w), np.clip(np.arange(w) + r + 1, 0, w)
        return s[y1][:, x1] - s[y0][:, x1] - s[y1][:, x0] + s[y0][:, x0]

    count = window_sum(np.ones((h, w)))
    return window_sum(a) / count.reshape((h, w) + (1,) * len(extra))


def _guided_coeffs(guide: np.ndarray, p: np.ndarray, r: int, eps: float):
    """The guided filter's per-pixel line ``a * guide + b``, already window-averaged."""
    gx = guide[..., None] if p.ndim == 3 else guide
    mean_g, mean_p = _box(gx, r), _box(p, r)
    var_g = _box(gx * gx, r) - mean_g ** 2
    a = (_box(gx * p, r) - mean_g * mean_p) / (var_g + eps)
    b = mean_p - a * mean_g
    return _box(a, r), _box(b, r)


def guided_filter(guide: np.ndarray, p: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Edge-preserving smoothing of ``p`` (h, w[, c]) that follows the edges of ``guide`` (h, w).

    He, Sun and Tang's guided filter (2010): within each window the output is a
    linear function of the guide, so it is smooth where the guide is flat and
    keeps the guide's edges. ``eps`` sets how strong an edge must be to be kept,
    in the guide's units squared.
    """
    g = np.asarray(guide, dtype=float)
    p = np.asarray(p, dtype=float)
    a, b = _guided_coeffs(g, p, r, eps)
    return a * (g[..., None] if p.ndim == 3 else g) + b


def _shrink(img: np.ndarray, s: int) -> np.ndarray:
    """Average ``s`` x ``s`` blocks; edge blocks average the pixels they have. No full-size copy is made."""
    if s == 1:
        return img
    h, w = img.shape[:2]
    ys, xs = np.arange(0, h, s), np.arange(0, w, s)
    total = np.add.reduceat(np.add.reduceat(img, ys, axis=0), xs, axis=1)
    count = np.outer(np.diff(np.append(ys, h)).astype(float), np.diff(np.append(xs, w)).astype(float))
    return total / count.reshape(count.shape + (1,) * (img.ndim - 2))


def _stretch_axis(n_out: int, n_in: int, idx: np.ndarray):
    """For output positions ``idx`` along an axis stretched from n_in to n_out samples (pixel centres):
    the two input samples to blend and the weight of the second."""
    pos = np.clip((idx + 0.5) * n_in / n_out - 0.5, 0, n_in - 1)
    lo = np.floor(pos).astype(int)
    return lo, np.minimum(lo + 1, n_in - 1), pos - lo


def _stretch_columns(a: np.ndarray, w: int) -> np.ndarray:
    """``a`` (hs, ws, c) stretched to (hs, w, c) by linear interpolation, sampling at pixel centres."""
    x0, x1, fx = _stretch_axis(w, a.shape[1], np.arange(w))
    fx = fx[None, :, None].astype(a.dtype)
    return a[:, x0] * (1 - fx) + a[:, x1] * fx


def _stretch_rows(a: np.ndarray, h: int, y0: int, y1: int) -> np.ndarray:
    """Rows ``y0:y1`` of ``a`` (hs, w, c) stretched to h rows by linear interpolation."""
    r0, r1, fy = _stretch_axis(h, a.shape[0], np.arange(y0, y1))
    fy = fy[:, None, None].astype(a.dtype)
    return a[r0] * (1 - fy) + a[r1] * fy


def _bilinear_rows(a: np.ndarray, h: int, w: int, y0: int, y1: int) -> np.ndarray:
    """Rows ``y0:y1`` of ``a`` (hs, ws, c) stretched to (h, w), sampling at pixel centres."""
    return _stretch_rows(_stretch_columns(a, w), h, y0, y1)
