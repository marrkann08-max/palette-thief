"""Drawing pixels from pictures (and sets of pictures) to cluster, and small copies of them."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidImageError
from .colourspace import rgb_to_lab
from .filtering import _shrink
from .validation import _as_image

_REGION_SIDE = 64          # spatial transfer finds regions in a copy of each picture this many pixels a side


def _positions(idx: np.ndarray, h: int, w: int) -> np.ndarray:
    """Pixel centres as (x, y), scaled so the picture's longest side runs from 0 to 100, like CIELAB's lightness."""
    scale = 100.0 / max(h, w)
    return np.stack([(idx % w + 0.5) * scale, (idx // w + 0.5) * scale], -1)


def sample_pixels(img: np.ndarray, n: int = 6000, seed: int = 0) -> np.ndarray:
    """Up to ``n`` random pixels of an image, as (n, 3). Mostly transparent pixels (alpha < 0.5) are skipped."""
    rgb, alpha = _as_image(img)
    px = rgb.reshape(-1, 3)
    rng = np.random.default_rng(seed)
    if alpha is None:
        return px[rng.choice(len(px), min(n, len(px)), replace=False)]
    # The i-th opaque pixel is found from per-row counts rather than an index of every opaque pixel (or a copy of
    # their colours): the same draws pick the same pixels, and only the rows drawn from are searched.
    opaque = alpha >= 0.5
    per_row = opaque.sum(1)
    ends = np.cumsum(per_row)
    total = int(ends[-1])
    if total == 0:
        raise InvalidImageError("the image has no opaque pixels to take colours from")
    pick = rng.choice(total, min(n, total), replace=False)
    rows = np.searchsorted(ends, pick, side="right")
    within = pick - (ends[rows] - per_row[rows])
    cols = np.empty_like(pick)
    order = np.argsort(rows, kind="stable")
    found, first = np.unique(rows[order], return_index=True)
    for r, lo, hi in zip(found, first, np.append(first[1:], len(order))):
        sel = order[lo:hi]
        cols[sel] = np.flatnonzero(opaque[r])[within[sel]]
    return rgb[rows, cols]


def _distinct(px: np.ndarray):
    """Distinct 8-bit colours among pixels: their mean colours and pixel counts."""
    _, inverse, counts = np.unique(np.round(px * 255).astype(np.int16), axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    means = np.zeros((len(counts), 3))
    np.add.at(means, inverse, px)
    return means / counts[:, None], counts


def _pooled_sample(images, n: int, seed: int, count: int | None = None, thumbs: list | None = None) -> np.ndarray:
    """Up to ``n`` pixels drawn equally from each picture of a sequence (or from one picture).

    A sequence can be a one-pass iterator (frames read one at a time) if ``count`` says how many pictures it
    holds; only each picture's sample is kept, so memory doesn't grow with the length of a video. A list
    passed as ``thumbs`` also collects a small copy of each picture (see ``_thumbnail``).
    """
    if isinstance(images, np.ndarray) and images.ndim in (2, 3):
        images, count = [images], 1
    if count is None:
        images = list(images)
        count = len(images)
    if count < 1:
        raise InvalidImageError("expected at least one picture")
    each = max(1, -(-n // count))
    rng = np.random.default_rng(seed)
    parts = []
    for i, img in enumerate(images):
        px = sample_pixels(img, n if count == 1 else each, seed if count == 1 else seed + i)
        if count > 1 and len(px) < each:   # a small picture is drawn from again, so every picture counts equally
            px = px[rng.integers(0, len(px), each)]
        parts.append(px)
        if thumbs is not None:
            thumbs.append(_thumbnail(img))
    if not parts:
        raise InvalidImageError("expected at least one picture")
    return np.concatenate(parts)


def _thumbnail(img) -> tuple[np.ndarray, np.ndarray]:
    """A picture shrunk to at most ``_REGION_SIDE`` pixels a side, in Lab, and which of its pixels are opaque."""
    rgb, alpha = _as_image(img)
    s = max(1, -(-max(rgb.shape[:2]) // _REGION_SIDE))
    lab = rgb_to_lab(_shrink(rgb, s)).astype(np.float32)
    if alpha is None:
        return lab, np.ones(lab.shape[:2], bool)
    a = _shrink(alpha, s)
    opaque = a >= 0.5
    if not opaque.any():
        # Averaging scattered opaque pixels with transparent ones can leave every shrunk pixel below half: count
        # the shrunk pixels that hold any visible colour instead, so regions still cover what was sampled.
        opaque = a > 0
    return lab, opaque
