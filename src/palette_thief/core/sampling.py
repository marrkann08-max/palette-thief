"""Drawing pixels from pictures (and sets of pictures) to cluster, and small copies of them."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidImageError, InvalidOptionError
from .colourspace import rgb_to_lab
from .filtering import _shrink
from .validation import _as_image

_REGION_SIDE = 64          # spatial transfer finds regions in a copy of each picture this many pixels a side
_THUMBS_KEPT = 64          # and keeps from 64 to 128 such copies of a long sequence's pictures, evenly spread


class _Thumbnails:
    """Small copies (``_thumbnail``) of a sequence's pictures, in bounded memory however long it is.

    Every picture is kept while there are at most ``2 * _THUMBS_KEPT``; past that every other one is dropped and
    from then on only every other picture is taken, and so on, so what is kept is always every ``stride``-th
    picture from the first: evenly spread through the sequence, and the same from a list or a one-pass iterator.
    """

    def __init__(self):
        self.items: list = []
        self.stride, self.seen = 1, 0

    def add(self, img) -> None:
        if self.seen % self.stride == 0:
            self.items.append(_thumbnail(img))
            if len(self.items) > 2 * _THUMBS_KEPT:
                self.items, self.stride = self.items[::2], self.stride * 2
        self.seen += 1

    def __iter__(self):
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)


def _positions(idx: np.ndarray, h: int, w: int) -> np.ndarray:
    """Pixel centres as (x, y), scaled so the picture's longest side runs from 0 to 100, like CIELAB's lightness."""
    scale = 100.0 / max(h, w)
    return np.stack([(idx % w + 0.5) * scale, (idx // w + 0.5) * scale], -1)


def sample_pixels(img: np.ndarray, n: int = 6000, seed: int = 0, allow_empty: bool = False) -> np.ndarray:
    """Up to ``n`` random pixels of an image, as (n, 3). Mostly transparent pixels (alpha < 0.5) are skipped.

    A picture with no opaque pixel is an error, unless ``allow_empty``: then no pixels, shape (0, 3), come back."""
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
        if allow_empty:
            return np.empty((0, 3))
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


def _pooled_sample(images, n: int, seed: int, count: int | None = None, thumbs: _Thumbnails | None = None) -> np.ndarray:
    """Up to ``n`` pixels drawn equally from each picture of a sequence (or from one picture).

    The ``n`` are shared out evenly, ``n // count`` or one more to each picture (the extra ones spread through
    the sequence, not bunched at its start), so no more than ``n`` are drawn in all. A fully transparent picture
    in a sequence adds nothing; only a sequence with no opaque pixel anywhere is an error.

    A sequence can be a one-pass iterator (frames read one at a time) if ``count`` says how many pictures it
    holds (it must be right: a sequence with more or fewer pictures is an error); only each picture's sample is
    kept, so memory doesn't grow with the length of a video. ``thumbs`` also collects small copies of the
    pictures (see ``_Thumbnails``).
    """
    if isinstance(images, np.ndarray) and images.ndim in (2, 3):
        images, count = [images], 1
    if count is None:
        images = list(images)
        count = len(images)
    if not isinstance(count, (int, np.integer)) or isinstance(count, bool) or count < 0:
        raise InvalidOptionError("count must be a whole number: how many pictures the sequence holds")
    if not isinstance(n, (int, np.integer)) or isinstance(n, bool) or n < 1:
        raise InvalidOptionError("sample must be a whole number of pixels, at least 1")
    if count < 1:
        raise InvalidImageError("expected at least one picture")
    rng = np.random.default_rng(seed)
    parts, seen = [], 0
    for i, img in enumerate(images):
        seen += 1
        if seen > count:
            raise InvalidOptionError(f"count says the sequence holds {count} pictures, but it holds more")
        if count == 1:
            px = sample_pixels(img, n, seed)
        else:
            each = (i + 1) * n // count - i * n // count
            px = sample_pixels(img, each, seed + i, allow_empty=True)
            if 0 < len(px) < each:   # a small picture is drawn from again, so every picture counts equally
                px = px[rng.integers(0, len(px), each)]
        parts.append(px)
        if thumbs is not None:
            thumbs.add(img)
    if seen < count:
        raise InvalidOptionError(f"count says the sequence holds {count} pictures, but it held {seen}")
    px = np.concatenate(parts)
    if not len(px):
        raise InvalidImageError("the pictures have no opaque pixels to take colours from")
    return px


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
