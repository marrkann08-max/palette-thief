r"""Dithering for ``posterise``: spreading the error of a small palette so areas keep their average colour.

Posterising sends each pixel to its nearest palette colour, so a smooth area between two palette colours
becomes a flat band of one of them and its average colour is lost. Dithering mixes the palette colours in a
fine pattern whose average, seen from a normal distance, is the original colour. All the arithmetic here is in
CIELAB, where equal steps look roughly equally large, rather than in sRGB numbers, so the error that is spread
is the error a person sees.

- ``"floyd-steinberg"``: error diffusion (Floyd and Steinberg 1976). Each pixel's quantisation error
  :math:`e = (x + \text{carried}) - q` is passed on to its unvisited neighbours with weights 7/16 (right),
  3/16 (below left), 5/16 (below) and 1/16 (below right).
- ``"bayer"`` and ``"blue-noise"``: ordered dithering with a threshold map, using pattern dithering for
  arbitrary palettes (Knoll's algorithm, US patent 6,606,166, expired; described by Yliluoma 2011): for each
  pixel a list of N candidate colours is built whose mean approximates the pixel's colour, by repeatedly picking
  the nearest palette colour to the pixel plus the error accumulated so far,
  :math:`c_i = \mathrm{nearest}(x + \sum_{j<i} (x - c_j))`. The candidates are sorted by lightness and the
  threshold map's value :math:`t \in [0, 1)` at that pixel picks candidate :math:`\lfloor tN \rfloor`. Over any
  tile of the map each candidate is picked about equally often, so the tile's mean is the candidates' mean.
  The Bayer map (Bayer 1973) is the classic recursive 8 x 8 matrix; the blue-noise map is a 64 x 64 one made by
  Ulichney's void-and-cluster method (1993), whose pattern has almost no low-frequency energy, so it reads as
  fine grain rather than a cross-hatch.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from .core.colourspace import _mm
from .errors import InvalidOptionError

METHODS = ("floyd-steinberg", "bayer", "blue-noise")

_CANDIDATES = 32       # pattern dithering: candidate colours per pixel (so 33 levels of mix)
_BLUE_SIDE = 64        # blue-noise map size
_BLUE_SIGMA = 1.5      # void-and-cluster's Gaussian, in pixels (Ulichney's value)
_BLUE_SEED = 1993


def _nearest(lab: np.ndarray, pal: np.ndarray) -> np.ndarray:
    """Index of the nearest palette colour (k, 3) to each row of ``lab`` (n, 3), by squared Lab distance."""
    return (_mm(lab, -2 * pal.T) + (pal * pal).sum(1)).argmin(1)


def bayer_matrix(n: int = 8) -> np.ndarray:
    """The ``n`` x ``n`` Bayer threshold map (``n`` a power of two), as thresholds ``(rank + 0.5) / n**2`` in (0, 1).

    Built by the recursion :math:`M_{2n} = \\begin{pmatrix} 4M_n & 4M_n + 2 \\\\ 4M_n + 3 & 4M_n + 1 \\end{pmatrix}`.
    """
    if n < 1 or n & (n - 1):
        raise InvalidOptionError("n must be a power of two")
    m = np.zeros((1, 1), dtype=np.int64)
    while len(m) < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    return (m + 0.5) / (n * n)


def _toroidal_gaussian(side: int, sigma: float) -> np.ndarray:
    d = np.minimum(np.arange(side), side - np.arange(side)).astype(float)
    return np.exp(-(d[:, None] ** 2 + d[None, :] ** 2) / (2 * sigma * sigma))


@lru_cache(maxsize=4)
def blue_noise(side: int = _BLUE_SIDE, seed: int = _BLUE_SEED, sigma: float = _BLUE_SIGMA) -> np.ndarray:
    """A ``side`` x ``side`` blue-noise threshold map by void-and-cluster (Ulichney 1993), values in (0, 1).

    Every pixel gets a different rank. The "energy" of a binary pattern at a pixel is the sum of a Gaussian
    (wrapped round the edges, so the map tiles) centred on every set pixel: high in clusters, low in voids.

    1. Start from about 10% of the pixels set at random (seeded, so the map is always the same) and move the
       set pixel in the tightest cluster (highest energy) to the largest void (lowest energy) until that move
       puts it back where it was: an evenly spread pattern.
    2. Rank its pixels by removing, one at a time, the one in the tightest cluster: it gets the highest rank left.
    3. Rank the rest by setting, one at a time, the unset pixel in the largest void: it gets the next rank up.
       (Ulichney's third phase, ranking the minority zeros by their tightest cluster once the pattern is more
       than half full, picks the same pixel: the zeros' energy is the constant total minus the ones'.)

    Thresholding the map at any level gives an evenly spread pattern of that density, which is what makes
    ordered dithering with it look like fine grain. Cached: made once (about 0.2 s), on first use.
    """
    n = side * side
    kernel = _toroidal_gaussian(side, sigma)
    kf = np.fft.rfft2(kernel)

    def energy(bits):
        return np.fft.irfft2(np.fft.rfft2(bits) * kf, s=bits.shape)

    def bump(y, x):
        return np.roll(kernel, (y, x), (0, 1))

    rng = np.random.default_rng(seed)
    bits = np.zeros((side, side))
    bits.flat[rng.choice(n, n // 10, replace=False)] = 1
    e = energy(bits)
    for _ in range(n):
        cy, cx = np.unravel_index(int(np.where(bits > 0, e, -np.inf).argmax()), bits.shape)
        bits[cy, cx] = 0
        e -= bump(cy, cx)
        vy, vx = np.unravel_index(int(np.where(bits > 0, np.inf, e).argmin()), bits.shape)
        bits[vy, vx] = 1
        e += bump(vy, vx)
        if (vy, vx) == (cy, cx):
            break
    rank = np.zeros((side, side), dtype=np.int64)
    ones = int(bits.sum())
    b, eb = bits.copy(), e.copy()
    for r in range(ones - 1, -1, -1):
        y, x = np.unravel_index(int(np.where(b > 0, eb, -np.inf).argmax()), b.shape)
        rank[y, x] = r
        b[y, x] = 0
        eb -= bump(y, x)
    b, eb = bits.copy(), e.copy()
    for r in range(ones, n):
        y, x = np.unravel_index(int(np.where(b > 0, np.inf, eb).argmin()), b.shape)
        rank[y, x] = r
        b[y, x] = 1
        eb += bump(y, x)
    return (rank + 0.5) / n


def _threshold_map(method: str, h: int, w: int) -> np.ndarray:
    t = bayer_matrix(8) if method == "bayer" else blue_noise()
    reps = (-(-h // t.shape[0]), -(-w // t.shape[1]))
    return np.tile(t, reps)[:h, :w]


def ordered(lab: np.ndarray, pal: np.ndarray, method: str, rows: slice | None = None, width: int | None = None) -> np.ndarray:
    """Pattern dithering of Lab pixels ``lab`` (h, w, 3) to palette indices (h, w) with a Bayer or blue-noise map.

    ``rows`` says which rows of the full picture ``lab`` is, so a picture done in bands lines up with the map.
    """
    h, w = lab.shape[:2]
    y0 = 0 if rows is None else rows.start
    t = _threshold_map(method, y0 + h, w)[y0:]
    # float32: a candidate can only change where two palette colours are equally near to within about 1e-5.
    x = lab.reshape(-1, 3).astype(np.float32)
    pal32 = pal.astype(np.float32)
    weights, bias = -2 * pal32.T, (pal32 * pal32).sum(1)
    order = np.argsort(pal[:, 0], kind="stable")         # palette indices from darkest to lightest
    rank_of = np.empty(len(pal), dtype=np.int16)
    rank_of[order] = np.arange(len(pal))
    cands = np.empty((len(x), _CANDIDATES), dtype=np.int16)
    err = np.zeros_like(x)
    attempt = np.empty_like(x)
    for i in range(_CANDIDATES):
        np.add(x, err, out=attempt)
        c = (_mm(attempt, weights) + bias).argmin(1)
        cands[:, i] = rank_of[c]
        err += x
        err -= pal32[c]
    cands.sort(1)
    pick = np.minimum((t.reshape(-1) * _CANDIDATES).astype(np.intp), _CANDIDATES - 1)
    return order[np.take_along_axis(cands, pick[:, None], 1)[:, 0]].reshape(h, w)


def floyd_steinberg(lab: np.ndarray, pal: np.ndarray) -> np.ndarray:
    """Floyd–Steinberg error diffusion of Lab pixels ``lab`` (h, w, 3) to palette indices (h, w).

    Error diffusion is sequential: a pixel needs the error of its left neighbour and of three pixels above. But
    pixel (y, x) needs nothing from pixels with ``x + 2y`` at least its own, so all pixels on one line
    ``x + 2y = t`` can be done at once, in ``w + 2h`` vectorised steps instead of ``w h`` scalar ones (a
    wavefront). Rows are scanned left to right; serpentine scanning (alternate rows right to left) would make
    each row wait for the whole row above, so it can't be done this way. The value carried into a pixel is kept
    within the palette's range in each Lab channel, so a colour the palette can't reach doesn't pile up error.
    """
    h, w = lab.shape[:2]
    stride = w + 2                                     # one spare column each side, one spare row below
    buf = np.zeros(((h + 1) * stride, 3))
    buf.reshape(h + 1, stride, 3)[:h, 1:w + 1] = lab
    lo, hi = pal.min(0), pal.max(0)
    out = np.full((h, w), -1, dtype=np.intp)
    ys_all = np.arange(h)
    for t in range(w + 2 * (h - 1)):
        y0, y1 = max(0, -(-(t - w + 1) // 2)), min(h - 1, t // 2)
        ys = ys_all[y0:y1 + 1]
        xs = t - 2 * ys
        pos = ys * stride + xs + 1
        v = np.clip(buf[pos], lo, hi)
        idx = _nearest(v, pal)
        out[ys, xs] = idx
        e = v - pal[idx]
        buf[pos + 1] += e * (7 / 16)
        buf[pos + stride - 1] += e * (3 / 16)
        buf[pos + stride] += e * (5 / 16)
        buf[pos + stride + 1] += e * (1 / 16)
    return out
