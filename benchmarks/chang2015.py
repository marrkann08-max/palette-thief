"""Palette-based photo recolouring, after Chang, Fried, Liu, DiVerdi and Finkelstein (2015), as a benchmark baseline.

    H. Chang, O. Fried, Y. Liu, S. DiVerdi and A. Finkelstein. Palette-based Photo Recoloring.
    ACM Transactions on Graphics 34(4), article 139 (SIGGRAPH 2015). https://doi.org/10.1145/2766978

The paper is an interactive editor: a person drags the colours of a small palette and the photo follows.
Its parts, as implemented here:

- Palette (Sec. 3): k-means on the photo's colours binned 16 x 16 x 16 in RGB, each bin represented by its
  mean Lab colour and weighted by its pixel count. Seeds are picked greedily, the heaviest bin first, each
  pick attenuating every bin's weight by 1 - exp(-d^2 / sigma_a^2) with sigma_a = 80. Black is added as a
  fixed extra centre so dark pixels don't pull the palette down, and dropped from the result.
- Luminance (Sec. 4.1): a monotonic piecewise-linear map through (0, 0), each palette colour's
  (L_i, L'_i) and (100, 100), with the edited luminances clamped so their order is kept.
- Colour (Sec. 4.2): for one palette colour C moved to C', a colour x moves to x' on the segment from x
  towards a gamut-boundary point x_b, by the fraction ||C' - C|| / ||C_b - C|| where C_b is where the ray
  from C through C' leaves the gamut. x_b is where the ray from x in the direction C' - C leaves the gamut
  if x + (C' - C) is inside it, and otherwise where the segment from C' to x + (C' - C) leaves it. So
  colours move like C near C and are compressed rather than clipped near the gamut's edge.
- Several palette colours (Sec. 4.3): the single-colour moves are blended with radial-basis weights
  phi(r) = exp(-r^2 / (2 sigma_r^2)), sigma_r the mean distance between palette colours, solved so each
  palette colour gets weight 1 for itself and 0 for the others; negative weights are set to 0 and the rest
  normalised to sum to 1.
- Speed (Sec. 5): the transfer is evaluated on a 12 x 12 x 12 grid in RGB and each pixel is interpolated
  trilinearly from it.

Two choices are ours, because the benchmark has no person to edit the palette: the edited palette is the
source photo's palette, paired with the target's by luminance rank (darkest with darkest, which is what the
paper's monotonic-luminance constraint enforces anyway); and the colour step runs in the a-b plane at each
colour's already-mapped luminance, so luminance is decided once by the Sec. 4.1 map.
"""
from __future__ import annotations

import numpy as np
from scipy.interpolate import RegularGridInterpolator

from palette_thief.core import _lab_to_linear, lab_to_rgb, rgb_to_lab

SIGMA_A = 80.0
BINS = 16
GRID = 12


def chang_palette(img: np.ndarray, k: int = 6, iters: int = 20) -> np.ndarray:
    """k Lab colours by Chang et al.'s weighted k-means on binned colours (Sec. 3), sorted dark to light."""
    px = img.reshape(-1, 3)
    idx = np.minimum((px * BINS).astype(int), BINS - 1)
    flat = (idx[:, 0] * BINS + idx[:, 1]) * BINS + idx[:, 2]
    counts = np.bincount(flat, minlength=BINS ** 3).astype(float)
    lab = rgb_to_lab(px)
    sums = np.stack([np.bincount(flat, lab[:, c], minlength=BINS ** 3) for c in range(3)], 1)
    keep = counts > 0
    colours, weights = sums[keep] / counts[keep, None], counts[keep]

    # Greedy seeds: heaviest bin, then attenuate the weights around it.
    w = weights.copy()
    seeds = []
    for _ in range(k):
        i = int(np.argmax(w))
        seeds.append(colours[i])
        w = w * (1 - np.exp(-((colours - colours[i]) ** 2).sum(1) / SIGMA_A ** 2))
    black = np.zeros(3)
    centres = np.vstack([seeds, black])
    for _ in range(iters):
        label = ((colours[:, None] - centres[None]) ** 2).sum(2).argmin(1)
        new = centres.copy()
        for j in range(k):            # the black centre (index k) stays where it is
            sel = label == j
            if sel.any():
                new[j] = np.average(colours[sel], axis=0, weights=weights[sel])
        if np.allclose(new, centres):
            break
        centres = new
    pal = centres[:k]
    return pal[np.argsort(pal[:, 0])]


def _in_gamut(lab: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    lin = _lab_to_linear(lab)
    return ((lin >= -eps) & (lin <= 1 + eps)).all(-1)


def _exit_point(start: np.ndarray, end: np.ndarray, steps: int = 24) -> np.ndarray:
    """Where the segment start -> end leaves the gamut, by bisection (start is taken to be inside)."""
    lo = np.zeros(start.shape[:-1])
    hi = np.ones(start.shape[:-1])
    for _ in range(steps):
        mid = (lo + hi) / 2
        inside = _in_gamut(start + mid[..., None] * (end - start))
        lo = np.where(inside, mid, lo)
        hi = np.where(inside, hi, mid)
    return start + lo[..., None] * (end - start)


def _ray_exit(start: np.ndarray, direction: np.ndarray, reach: float = 300.0) -> np.ndarray:
    """Where the ray from start along direction leaves the gamut (searching up to `reach` Lab units)."""
    norm = np.linalg.norm(direction, axis=-1, keepdims=True)
    unit = np.divide(direction, norm, out=np.zeros_like(direction), where=norm > 0)
    return _exit_point(start, start + reach * unit)


def _single(x: np.ndarray, c: np.ndarray, c_new: np.ndarray) -> np.ndarray:
    """Sec. 4.2: move colours x (n, 3) as palette colour c moves to c_new (same lightness)."""
    offset = c_new - c
    size = np.linalg.norm(offset)
    if size < 1e-9:
        return x.copy()
    c_b = _ray_exit(c[None], offset[None])[0]
    ratio = min(1.0, size / max(np.linalg.norm(c_b - c), 1e-9))
    x0 = x + offset
    inside = _in_gamut(x0)
    x_b = np.where(inside[:, None], _ray_exit(x, np.broadcast_to(offset, x.shape)),
                   _exit_point(np.broadcast_to(c_new, x.shape), x0))
    return x + ratio * (x_b - x)


def _luminance_map(src: np.ndarray, dst: np.ndarray):
    """Sec. 4.1: monotonic piecewise-linear map through (0, 0), (src_i, dst_i), (100, 100)."""
    order = np.argsort(src)
    xs = np.concatenate([[0.0], np.maximum.accumulate(src[order]), [100.0]])
    ys = np.concatenate([[0.0], np.maximum.accumulate(np.clip(dst[order], 0, 100)), [100.0]])
    xs = xs + np.arange(len(xs)) * 1e-6      # strictly increasing for interpolation
    return lambda L: np.interp(L, xs, ys)


def recolour(img: np.ndarray, pal: np.ndarray, pal_new: np.ndarray) -> np.ndarray:
    """Recolour an RGB image (h, w, 3) whose Lab palette `pal` (k, 3) has been edited to `pal_new`."""
    lum = _luminance_map(pal[:, 0], pal_new[:, 0])
    # Radial-basis weights (Sec. 4.3), computed on the original colours.
    d = np.linalg.norm(pal[:, None] - pal[None], axis=-1)
    k = len(pal)
    sigma = d[np.triu_indices(k, 1)].mean() if k > 1 else 1.0
    phi = lambda r: np.exp(-r ** 2 / (2 * sigma ** 2))   # noqa: E731
    lam = np.linalg.solve(phi(d) + 1e-9 * np.eye(k), np.eye(k))

    axis = np.linspace(0, 1, GRID)
    grid_rgb = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), -1).reshape(-1, 3)
    x = rgb_to_lab(grid_rgb)
    w = np.clip(phi(np.linalg.norm(x[:, None] - pal[None], axis=-1)) @ lam, 0, None)
    w /= np.maximum(w.sum(1, keepdims=True), 1e-12)
    x_l = x.copy()
    x_l[:, 0] = lum(x[:, 0])
    out = np.zeros_like(x)
    for i in range(k):
        c = np.array([lum(pal[i, 0]), pal[i, 1], pal[i, 2]])
        c_new = np.array([c[0], pal_new[i, 1], pal_new[i, 2]])
        out += w[:, i:i + 1] * _single(x_l, c, c_new)
    table = out.reshape(GRID, GRID, GRID, 3)
    interp = RegularGridInterpolator((axis, axis, axis), table)
    lab = interp(np.clip(img.reshape(-1, 3), 0, 1)).reshape(img.shape)
    return lab_to_rgb(lab)


def chang2015(target: np.ndarray, source: np.ndarray, k: int = 6) -> np.ndarray:
    """Repaint target with source's palette: Chang et al. (2015), palettes paired by luminance rank."""
    return recolour(target, chang_palette(target, k), chang_palette(source, k))
