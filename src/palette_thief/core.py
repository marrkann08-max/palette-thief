"""k-means colour palettes, from scratch, in a perceptual colour space.

RGB distances don't match what eyes see: two greens can be far apart in RGB
and look the same, while a small RGB step in the blues is very visible.
CIELAB is built so that equal distances look roughly equally different, so
clustering pixels in Lab gives palettes that look more like the picture.

Every image here is a float array of shape (height, width, 3) with values in [0, 1].
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .errors import InvalidImageError, InvalidOptionError, InvalidPaletteError

__all__ = [
    "rgb_to_lab",
    "lab_to_rgb",
    "rgb_to_oklab",
    "oklab_to_rgb",
    "kmeans",
    "kmeans_pp_init",
    "sample_pixels",
    "palette",
    "posterise",
    "transfer",
    "guided_filter",
    "delta_e",
    "ciede2000",
]

# Pixels processed at once in whole-image steps, so big photos don't need gigabytes of memory.
_CHUNK = 1 << 18
_POSTERISE_CHUNK = 1 << 16
# threads=None: one thread per CPU, up to this many (more gain little: the bands then wait on memory).
_THREADS_MAX = 8

# Guided-filter edge threshold for transfer, in (lightness / 100) squared: a
# lightness step of about 5 or more is treated as an edge, smaller wobbles as grain.
_GUIDE_EPS = 3e-3
# transfer() smooths its colour shifts on a copy at most this many pixels across.
_GUIDE_SIDE = 512

# --- colour spaces (sRGB D65 <-> CIELAB) ---------------------------------

_M = np.array([[0.4124564, 0.3575761, 0.1804375],
               [0.2126729, 0.7151522, 0.0721750],
               [0.0193339, 0.1191920, 0.9503041]])
_M_INV = np.linalg.inv(_M)
# D65 white as this matrix's own image of RGB white, so white converts to exactly L=100, a=b=0.
# (The rounded textbook values 0.95047, 1, 1.08883 leave white at L=100.000004 with a faint tint.)
_WHITE = _M.sum(1)


def _float(a) -> np.ndarray:
    """float32 arrays stay float32 (faster, for whole images); anything else becomes float64."""
    a = np.asarray(a)
    return a if a.dtype == np.float32 else a.astype(np.float64, copy=False)


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB floats in [0, 1], shape (..., 3) -> CIELAB (L in 0..100), same shape.

    Extended sRGB (values beyond [0, 1], for colours beyond sRGB; see ``wide``) converts too.

    float32 input is converted in float32 (about 40% faster, to within 1e-4 in Lab);
    anything else in float64.
    """
    rgb = _float(rgb)
    t = rgb.dtype.type
    lin = rgb / t(12.92)
    np.power((rgb + t(0.055)) / t(1.055), t(2.4), out=lin, where=rgb > 0.04045)   # only where the curve applies
    if rgb.size and rgb.min() < -0.04045:   # extended sRGB (a WideImage): the curve mirrored below 0
        below = rgb < -0.04045
        lin[below] = -(((t(0.055) - rgb[below]) / t(1.055)) ** t(2.4))
    xyz = lin @ (_M.T / _WHITE).astype(rgb.dtype)
    f = (t(24389 / 27) * xyz + 16) / 116
    np.cbrt(xyz, out=f, where=xyz > 216 / 24389)
    lab = np.empty_like(f)
    lab[..., 0] = 116 * f[..., 1] - 16
    lab[..., 1] = 500 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200 * (f[..., 1] - f[..., 2])
    return lab


def _lab_to_linear(lab: np.ndarray) -> np.ndarray:
    """CIELAB -> linear-light sRGB, not clipped: values outside [0, 1] are colours a screen can't show."""
    t = lab.dtype.type
    f = np.empty_like(lab)
    f[..., 1] = (lab[..., 0] + 16) / 116
    f[..., 0] = f[..., 1] + lab[..., 1] / 500
    f[..., 2] = f[..., 1] - lab[..., 2] / 200
    cube = f * f * f
    xyz = (116 * f - 16) / t(24389 / 27)
    np.copyto(xyz, cube, where=cube > 216 / 24389)
    return xyz @ (_M_INV * _WHITE).T.astype(lab.dtype)


def _encode(lin: np.ndarray) -> np.ndarray:
    """Linear-light sRGB -> sRGB, clipped to [0, 1]."""
    t = lin.dtype.type
    lin = np.clip(lin, 0, 1)
    rgb = t(12.92) * lin
    curve = lin > 0.0031308
    np.power(lin, t(1 / 2.4), out=lin, where=curve)
    lin *= t(1.055)
    lin -= t(0.055)
    np.copyto(rgb, lin, where=curve)
    return rgb


def _sq_dists_rows(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return ((a - b) ** 2).sum(-1)


def lab_to_rgb(lab: np.ndarray, gamut: str = "clip") -> np.ndarray:
    """CIELAB, shape (..., 3) -> sRGB floats in [0, 1]. float32 stays float32, as in rgb_to_lab.

    ``gamut`` says what to do with colours a screen can't show: ``"clip"`` (the default) clips
    each channel, which can shift hue and lightness; ``"map"`` keeps lightness and hue and
    reduces only colourfulness until the colour fits (CSS Color 4's gamut mapping, in OKLCh).
    """
    if gamut not in ("clip", "map"):
        raise InvalidOptionError("gamut must be 'clip' or 'map'")
    lab = _float(lab)
    lin = _lab_to_linear(lab)
    if gamut == "map":
        flat = lin.reshape(-1, 3)
        outside = np.flatnonzero(np.any((flat < -1e-7) | (flat > 1 + 1e-7), 1))
        if len(outside):
            flat[outside] = _map_into_gamut(flat[outside])
    return _encode(lin)


# --- OKLab (Ottosson, 2020) ------------------------------------------------------

_OK_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                   [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
_OK_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                   [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
_OK_M1_INV, _OK_M2_INV = np.linalg.inv(_OK_M1), np.linalg.inv(_OK_M2)


_GAMUT_JND = 0.02     # OKLab distance below which clipping is as good as reducing chroma (CSS Color 4's value)
_GAMUT_STEPS = 14     # binary-search steps: chroma to within 2^-14 of the edge


def _linear_to_oklab(lin: np.ndarray) -> np.ndarray:
    return np.cbrt(lin @ _OK_M1.T) @ _OK_M2.T


def _oklab_to_linear(ok: np.ndarray) -> np.ndarray:
    return (ok @ _OK_M2_INV.T) ** 3 @ _OK_M1_INV.T


def _map_into_gamut(lin: np.ndarray) -> np.ndarray:
    """Linear sRGB colours (n, 3) a screen can't show -> the nearest it can, keeping lightness and hue.

    This is CSS Color 4's gamut mapping: in OKLCh, chroma is binary-searched down towards the
    edge of the sRGB gamut, but as soon as clipping the current candidate lands within a
    just-noticeable difference of it, the clipped colour is used, so colours only slightly
    out of gamut keep most of their colourfulness. Lighter than white is white; darker than
    black is black.
    """
    ok = _linear_to_oklab(lin.astype(np.float64))
    out = np.clip(_oklab_to_linear(ok), 0, 1)
    done = ok[:, 0] >= 1
    out[done] = 1
    dark = ok[:, 0] <= 0
    out[dark] = 0
    done |= dark | (_sq_dists_rows(_linear_to_oklab(out), ok) < _GAMUT_JND ** 2)   # clipping is already indistinguishable
    lo, hi = np.zeros(len(ok)), np.ones(len(ok))
    for _ in range(_GAMUT_STEPS):
        todo = np.flatnonzero(~done)
        if not len(todo):
            break
        mid = (lo[todo] + hi[todo]) / 2
        cand = ok[todo] * np.stack([np.ones_like(mid), mid, mid], 1)
        lin_c = _oklab_to_linear(cand)
        clipped = np.clip(lin_c, 0, 1)
        inside = np.all(lin_c == clipped, 1)
        near = _sq_dists_rows(_linear_to_oklab(clipped), cand) < _GAMUT_JND ** 2
        out[todo[inside | near]] = clipped[inside | near]
        done[todo[near & ~inside]] = True   # clipping here is indistinguishable: stop
        lo[todo[inside]] = mid[inside]
        hi[todo[~inside]] = mid[~inside]
    return out.astype(lin.dtype)


def rgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB floats in [0, 1], shape (..., 3) -> OKLab (L in 0..1), a newer perceptual space than CIELAB."""
    rgb = np.asarray(rgb, dtype=float)
    a = np.abs(rgb)   # extended sRGB (colours beyond sRGB) mirrors the curve below 0
    lin = np.sign(rgb) * np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return _linear_to_oklab(lin)


def oklab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """OKLab, shape (..., 3) -> sRGB floats clipped to [0, 1]."""
    lin = _oklab_to_linear(np.asarray(lab, dtype=float))
    rgb = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.clip(lin, 0, None) ** (1 / 2.4) - 0.055)
    return np.clip(rgb, 0, 1)


_SPACES = {"lab": (rgb_to_lab, lab_to_rgb), "oklab": (rgb_to_oklab, oklab_to_rgb), "rgb": (lambda x: x, lambda x: np.clip(x, 0, 1))}


# --- k-means -----------------------------------------------------------------

def _sq_dists(x: np.ndarray, centres: np.ndarray) -> np.ndarray:
    return ((x[:, None, :] - centres[None]) ** 2).sum(-1)


def kmeans_pp_init(x: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """Greedy k-means++: each new centre is picked far from the ones already chosen.

    Plain k-means++ draws one candidate per centre with probability proportional to its squared distance from
    the nearest centre so far. Greedy k-means++ (Arthur and Vassilvitskii 2007, section 6; scikit-learn's default)
    draws ``2 + ln k`` candidates and keeps the one that leaves the least total squared distance, which avoids
    most of the bad starts that leave two centres in one cluster and none in another (tests/test_reference.py
    compares the result with scikit-learn's).
    """
    trials = 2 + int(np.log(k))
    centres = [x[rng.integers(len(x))]]
    d2 = ((x - centres[0]) ** 2).sum(1)
    for _ in range(1, k):
        total = d2.sum()
        if total <= 0:   # fewer distinct points than k: any point is as good as another
            idx = int(rng.integers(len(x)))
            centres.append(x[idx])
            continue
        cand = rng.choice(len(x), size=trials, p=d2 / total)
        dc = ((x[None] - x[cand][:, None]) ** 2).sum(-1)          # (trials, n)
        best = int(np.minimum(d2[None], dc).sum(1).argmin())
        centres.append(x[cand[best]])
        d2 = np.minimum(d2, dc[best])
    return np.array(centres)


_RESTART_GAIN = 0.005   # restarts="auto" stops once two restarts in a row improve the best result by less than 0.5%
_RESTART_MAX = 8


def _lloyd(x: np.ndarray, k: int, iters: int, rng: np.random.Generator, init: str):
    centres = kmeans_pp_init(x, k, rng) if init == "++" else x[rng.choice(len(x), k, replace=False)].copy()
    xx = (x * x).sum(1)[:, None]
    for _ in range(iters):
        # |x - c|^2 = |x|^2 - 2 x.c + |c|^2: one matrix product instead of an (n, k, d) array. Only the argmin is
        # used here; the final labels and inertia below are computed exactly.
        labels = (xx - 2 * x @ centres.T + (centres * centres).sum(1)).argmin(1)
        counts = np.bincount(labels, minlength=k)
        sums = np.stack([np.bincount(labels, weights=x[:, c], minlength=k) for c in range(x.shape[1])], 1)
        new = np.where(counts[:, None] > 0, sums / np.maximum(counts, 1)[:, None], centres)   # an empty cluster stays put
        converged = np.allclose(new, centres, atol=1e-4)
        centres = new
        if converged:
            break
    d = _sq_dists(x, centres)
    labels = d.argmin(1)
    return centres, labels, float(d.min(1).sum())


def kmeans(x: np.ndarray, k: int, iters: int = 30, seed: int = 0, init: str = "++", restarts: int | str = 1):
    """Cluster rows of ``x`` (n, d) into ``k`` groups.

    Returns ``(centres, labels, inertia)``, inertia being the total squared distance to the nearest centre.
    ``init`` is ``"++"`` (greedy k-means++) or ``"random"``.

    One run of k-means can settle in a poor local optimum: two centres sharing a cluster while another
    cluster has none. ``restarts`` runs it that many times from different starts and keeps the best.
    ``"auto"`` adapts the effort to the data: it restarts until two restarts in a row improve the best
    result by less than 0.5% (at most 8 runs), so a picture with clear colours costs two extra runs and
    an ambiguous one gets more. The first run is the same with any ``restarts``.
    """
    x = np.asarray(x, dtype=float)
    if k < 1:
        raise InvalidOptionError("k must be at least 1")
    if k > len(x):
        raise InvalidOptionError(f"k={k} is more than the {len(x)} points to cluster")
    if init not in ("++", "random"):
        raise InvalidOptionError("init must be '++' or 'random'")
    if restarts != "auto" and (isinstance(restarts, str) or int(restarts) < 1):
        raise InvalidOptionError("restarts must be a positive number or 'auto'")
    best = _lloyd(x, k, iters, np.random.default_rng(seed), init)
    if restarts == "auto":
        quiet = 0
        for r in range(1, _RESTART_MAX):
            run = _lloyd(x, k, iters, np.random.default_rng([seed, r]), init)
            gain = (best[2] - run[2]) / best[2] if best[2] > 0 else 0.0
            if run[2] < best[2]:
                best = run
            quiet = quiet + 1 if gain < _RESTART_GAIN else 0
            if quiet == 2 or best[2] == 0:
                break
    else:
        for r in range(1, int(restarts)):
            run = _lloyd(x, k, iters, np.random.default_rng([seed, r]), init)
            if run[2] < best[2]:
                best = run
    return best


# --- palettes ----------------------------------------------------------------

def _as_image(img) -> tuple[np.ndarray, np.ndarray | None]:
    """Split an image into float RGB (h, w, 3) and alpha (h, w), or ``None`` if it has no alpha.

    Accepts grey (h, w), grey + alpha (h, w, 2), RGB (h, w, 3) and RGBA (h, w, 4).
    Integer arrays (8- or 16-bit) are scaled to [0, 1]; float arrays must already be in [0, 1], except a
    ``WideImage`` (extended sRGB), whose colours may go beyond it.
    """
    from .wide import _RANGE, WideImage

    lo_ok, hi_ok = _RANGE if isinstance(img, WideImage) else (0.0, 1.0)
    arr = np.asarray(img)
    if arr.size == 0:
        raise InvalidImageError("the image is empty")
    if arr.ndim == 2:
        arr = arr[..., None]
    if arr.ndim != 3 or arr.shape[-1] not in (1, 2, 3, 4):
        raise InvalidImageError(f"expected an image of shape (height, width), (height, width, 3) or (height, width, 4), got {arr.shape}")
    if arr.dtype == bool:
        arr = arr.astype(float)
    elif np.issubdtype(arr.dtype, np.integer):
        arr = arr / float(np.iinfo(arr.dtype).max)
    else:
        arr = arr.astype(float, copy=False)   # float64 input is used as it is, not copied
        lo, hi = arr.min(), arr.max()
        if not (np.isfinite(lo) and np.isfinite(hi)):
            raise InvalidImageError("the image contains NaN or infinite values")
        if lo < lo_ok - 1e-6 or hi > hi_ok + 1e-6:
            raise InvalidImageError("float images must have values in [0, 1]; pass 0-255 images as uint8 "
                             "(or a picture with colours beyond sRGB as a WideImage)")
        if lo < lo_ok or hi > hi_ok:
            arr = np.clip(arr, lo_ok, hi_ok)
    colour = arr[..., :-1] if arr.shape[-1] in (2, 4) else arr
    alpha = arr[..., -1] if arr.shape[-1] in (2, 4) else None
    if colour.shape[-1] == 1:
        colour = np.repeat(colour, 3, -1)
    return colour, alpha


def _with_alpha(rgb: np.ndarray, alpha: np.ndarray | None) -> np.ndarray:
    return rgb if alpha is None else np.concatenate([rgb, alpha[..., None]], -1)


def _output(shape: tuple, alpha: np.ndarray | None, dtype: np.dtype | type = np.float64) -> tuple[np.ndarray, np.ndarray]:
    """An empty result for an (h, w, 3) picture and a (h * w, 3) view of its colours to fill.

    With ``alpha`` the result is (h, w, 4) with alpha already in place, so the colours are written straight into
    it rather than joined to the alpha afterwards, which would hold two full-size results at once."""
    if alpha is None:
        out = np.empty(shape, dtype=dtype)
        return out, out.reshape(-1, 3)
    full = np.empty(shape[:-1] + (4,), dtype=np.result_type(dtype, alpha))
    full[..., 3] = alpha
    return full, full.reshape(-1, 4)[:, :3]


def _pixels(img: np.ndarray, i: int, j: int) -> np.ndarray:
    """Pixels ``i:j`` of an (h, w, c) picture in reading order, as (j - i, c).

    ``img.reshape(-1, c)[i:j]`` would copy the whole picture first when its layout doesn't allow a flat view (a
    picture sliced or indexed along its width, for one); this copies at most the rows those pixels are on."""
    w = img.shape[1]
    y0 = i // w
    return img[y0:-(-j // w)].reshape(-1, img.shape[-1])[i - y0 * w:j - y0 * w]


def _check_image(img: np.ndarray) -> np.ndarray:
    return _as_image(img)[0]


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


_VIVID_CHROMA = 30.0   # a pixel of chroma 30 counts 2 ** (4 * vivid) times as much as a grey one
_VIVID_POWER = 4.0


_AUTO_K_MAX = 12      # k="auto" looks at most this many colours
_AUTO_DISTINCT = 0.06  # OKLab distance (3 just-noticeable differences): colours closer than this count as one shade
_AUTO_MIN_SHARE = 0.01  # a colour covering less of the picture than this doesn't earn a slot


def choose_k(img, k_max: int = _AUTO_K_MAX, distinct: float = _AUTO_DISTINCT, min_share: float = _AUTO_MIN_SHARE,
             seed: int = 0, sample: int = 6000) -> int:
    """How many colours a picture has that a person would tell apart.

    Cluster the picture into ``k_max`` colours, then repeatedly merge the two closest
    (weighted by how much of the picture each covers) while they are less than ``distinct``
    apart in OKLab, and drop colours covering less than ``min_share``. What is left is the
    count. OKLab rather than CIELAB, because CIELAB exaggerates differences between very dark
    colours, so noise in a black area would count as several colours. On test pictures with a
    known number of colours this finds it far more often than the knee of the error curve
    (benchmarks/auto_k.py).
    """
    if k_max < 1 or distinct < 0 or not 0 <= min_share < 1:
        raise InvalidOptionError("need k_max >= 1, distinct >= 0 and 0 <= min_share < 1")
    px = _pooled_sample(img, sample, seed)
    means, counts = _distinct(px)
    if len(counts) <= k_max:
        cols, share = rgb_to_oklab(means), counts / counts.sum()
    else:
        x = rgb_to_lab(px)
        centres, labels, _ = kmeans(x, k_max, seed=seed, restarts="auto")
        cols = rgb_to_oklab(lab_to_rgb(centres))
        share = np.bincount(labels, minlength=k_max) / len(labels)
    cols, share = list(cols), list(share)
    while len(cols) > 1:
        c = np.array(cols)
        d = np.sqrt(((c[:, None] - c[None]) ** 2).sum(-1))
        np.fill_diagonal(d, np.inf)
        i, j = np.unravel_index(int(d.argmin()), d.shape)
        smallest = int(np.argmin(share))
        if d[i, j] < distinct:
            total = share[i] + share[j]
            cols[i] = (cols[i] * share[i] + cols[j] * share[j]) / total
            share[i] = total
            del cols[j], share[j]
        elif share[smallest] < min_share:
            del cols[smallest], share[smallest]
        else:
            break
    return len(cols)


def _wide_colours(centres: np.ndarray, space: str, gamut: str) -> np.ndarray:
    """Cluster centres in ``space`` -> extended sRGB inside ``gamut``, for pictures with colours beyond sRGB."""
    from .wide import encode_srgb, lab_to_wide

    if space == "oklab":
        lab = rgb_to_lab(encode_srgb(_oklab_to_linear(centres)))
    elif space == "rgb":
        lab = rgb_to_lab(centres)
    else:
        lab = centres
    return lab_to_wide(lab, gamut)


def palette(img, k: int | str = 6, space: str = "lab", seed: int = 0, sample: int = 6000, vivid: float = 0.0,
            gamut: str = "srgb", method: str = "kmeans"):
    """Dominant colours of an image.

    Returns ``(colours, shares)``: ``colours`` is (k, 3) RGB in [0, 1] and ``shares``
    is the fraction of pixels each covers, sorted from most to least common.
    ``space`` is the colour space to cluster in: ``"lab"`` (CIELAB, the default),
    ``"oklab"`` (Ottosson's OKLab) or ``"rgb"``.

    ``vivid`` (0 to 1) favours colourful pixels. k-means gives every pixel one
    vote, so a small red flower in a green field loses its slot to another
    shade of green. With ``vivid`` above 0 the clustering sample is drawn with
    each pixel weighted by ``(1 + chroma / 30) ** (4 * vivid)``, so striking
    colours win slots in proportion to how striking they are. Shares are still
    counted on an unweighted sample, so they say how much of the picture each
    colour really covers.

    ``k="auto"`` picks the number of colours with ``choose_k``: as many as a
    person would tell apart, up to 12.

    ``img`` can also be a list of pictures: their colours are pooled, each
    picture counting equally, for one palette that suits a whole set (a photo
    series, a brand's images, a video's frames).

    Mostly transparent pixels are ignored. A picture with ``k`` or fewer distinct
    colours (pixel art, a logo, a tiny image) gets exactly those colours back,
    so the result can have fewer than ``k`` rows.

    ``gamut`` is where the colours must fit: ``"srgb"`` (the default; every
    colour can be shown anywhere and written as a hex code) or ``"p3"``
    (Display P3): with a ``WideImage`` (``load_image(..., wide=True)``), colours
    beyond sRGB that a phone or a modern laptop can show are kept, in extended
    sRGB, so they can run outside [0, 1] (returned as a ``WideImage``, which
    ``transfer`` and the exports accept). Exports write them as CSS
    ``color(display-p3 ...)`` with a hex fallback. Colours beyond the gamut are
    brought into it keeping their lightness and hue (CSS Color 4's mapping).

    ``method`` names the clustering method in ``palette_thief.plugins.clustering``: ``"kmeans"`` (k-means++ with
    automatic restarts, the default) or a registered plugin's name.
    """
    from .plugins import check_clustering_result, clustering

    if space not in _SPACES:
        raise InvalidOptionError(f"space must be one of {', '.join(_SPACES)}")
    if gamut not in ("srgb", "p3"):
        raise InvalidOptionError("gamut must be 'srgb' or 'p3'")
    if k == "auto":
        k = choose_k(img, seed=seed, sample=sample)
    if not isinstance(k, (int, np.integer)) or isinstance(k, bool):
        raise InvalidOptionError("k must be a whole number or 'auto'")
    if k < 1:
        raise InvalidOptionError("k must be at least 1")
    if not 0 <= vivid <= 1:
        raise InvalidOptionError("vivid must be between 0 (colours by area) and 1 (favour colourful pixels)")
    cluster = clustering.get(method)
    px = _pooled_sample(img, sample if vivid == 0 else 10 * sample, seed)
    means, counts = _distinct(px)
    if len(counts) <= k:
        colours, share = means, counts / counts.sum()
    else:
        forward, back = _SPACES[space]
        x = forward(px)
        if vivid == 0:
            centres, labels = check_clustering_result(method, cluster(x, k, seed), len(x), k)
        else:
            lab = x if space == "lab" else rgb_to_lab(px)
            w = (1 + np.hypot(lab[:, 1], lab[:, 2]) / _VIVID_CHROMA) ** (_VIVID_POWER * vivid)
            rng = np.random.default_rng(seed + 1)
            pick = rng.choice(len(x), min(sample, len(x)), replace=False, p=w / w.sum())
            centres, _ = check_clustering_result(method, cluster(x[pick], k, seed), len(pick), k)
            labels = _sq_dists(x, centres).argmin(1)
        share = np.bincount(labels, minlength=len(centres)) / len(labels)
        colours = back(centres) if gamut == "srgb" and px.min() >= 0 and px.max() <= 1 else _wide_colours(centres, space, gamut)
    if len(counts) <= k and (gamut == "p3" or means.min() < 0 or means.max() > 1):
        colours = _wide_colours(means, "rgb", gamut)
    order = np.argsort(-share, kind="stable")
    if gamut == "p3":
        from .wide import WideImage

        return WideImage(colours[order]), share[order]
    return colours[order], share[order]


def posterise(img: np.ndarray, colours: np.ndarray, dither: str | None = None, threads: int | None = 1) -> np.ndarray:
    """Repaint every pixel with its nearest palette colour (measured in Lab). Alpha, if any, is kept.

    ``dither`` mixes the palette colours in a fine pattern so each area keeps its average colour, instead of
    flat bands: ``"floyd-steinberg"`` (error diffusion), ``"bayer"`` (an ordered 8 x 8 cross-hatch) or
    ``"blue-noise"`` (ordered, with a grain that has no visible pattern). The error is measured and spread in
    CIELAB, so it is spread as it is seen; see ``palette_thief.dither`` for the methods. The result uses only
    the palette's colours and is the same on every run. ``None`` (the default) does not dither.

    ``threads`` works through the picture in bands on that many threads (``None``: one per CPU, up to 8), with
    the same result, bit for bit, as on one; Floyd-Steinberg dithering always runs on one.
    """
    rgb, alpha = _as_image(img)
    colours = _check_colours(colours)
    threads = _check_threads(threads)
    if dither is not None:
        from . import dither as _dither

        if dither not in _dither.METHODS:
            raise InvalidOptionError(f"dither must be None or one of {', '.join(_dither.METHODS)}")
        pal = rgb_to_lab(colours)
        h, w = rgb.shape[:2]
        if dither == "floyd-steinberg":
            idx = _dither.floyd_steinberg(rgb_to_lab(rgb), pal)
        else:
            idx = np.empty((h, w), dtype=_index_type(len(colours)))
            band = max(1, _CHUNK // (4 * w))

            def rows(y: int) -> None:
                idx[y:y + band] = _dither.ordered(rgb_to_lab(rgb[y:y + band]), pal, dither, slice(y, min(h, y + band)))

            _in_bands(rows, range(0, h, band), threads)
        full, res = _output(rgb.shape, alpha, colours.dtype)
        idx = idx.reshape(-1)
        for i in range(0, len(idx), _CHUNK):
            res[i:i + _CHUNK] = colours[idx[i:i + _CHUNK]]
        return full
    # Nearest colour by |x - c|^2 = |x|^2 - 2 x.c + |c|^2; |x|^2 is the same for every c, so one
    # small matrix product per chunk finds it. In float32, like transfer's full-size pass: a pixel
    # can only change where two palette colours are equally close to within about 1e-5.
    pal = rgb_to_lab(colours).astype(np.float32)
    weights, bias = -2 * pal.T, (pal * pal).sum(1)
    full, res = _output(rgb.shape, alpha, colours.dtype)

    # Each chunk's colours go straight into the result, which exists from the start, so the chunks are smaller than
    # elsewhere: their working arrays (about 60 bytes a pixel) sit on top of it.
    def chunk(i: int) -> None:
        nearest = (rgb_to_lab(_pixels(rgb, i, i + _POSTERISE_CHUNK).astype(np.float32)) @ weights + bias).argmin(1)
        np.take(colours, nearest, axis=0, out=res[i:i + _POSTERISE_CHUNK], mode="clip")

    _in_bands(chunk, range(0, len(res), _POSTERISE_CHUNK), threads)
    return full


def _index_type(n: int) -> type:
    """The smallest integer type that holds indices into ``n`` colours."""
    return np.uint8 if n <= 256 else np.int16 if n <= 1 << 15 else np.intp


def _check_colours(colours) -> np.ndarray:
    """Palette colours as (n, 3) floats: in [0, 1], or within a ``WideImage``'s range for a wide palette."""
    from .wide import _RANGE, WideImage

    lo, hi = _RANGE if isinstance(colours, WideImage) else (0.0, 1.0)
    colours = np.asarray(colours, dtype=float)
    if colours.ndim != 2 or colours.shape[1] != 3 or len(colours) == 0:
        raise InvalidPaletteError(f"expected palette colours of shape (n, 3), got {colours.shape}")
    if not np.isfinite(colours).all() or colours.min() < lo or colours.max() > hi:
        raise InvalidPaletteError("palette colours must be RGB floats in [0, 1] (or a WideImage, from palette(..., gamut='p3'))")
    return colours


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


def _blended_shift(lab: np.ndarray, centres: np.ndarray, shift: np.ndarray) -> np.ndarray:
    # A soft blend between nearby clusters avoids hard edges. The weights only need each squared distance less the
    # nearest one, so |x - c|^2 = |x|^2 - 2 x.c + |c|^2 drops |x|^2: one matrix product, no (n, k, d) array.
    d = (centres * centres).sum(1) - 2 * (lab @ centres.T)
    d -= d.min(1, keepdims=True)
    np.negative(d, out=d)
    d /= 60.0
    w = np.exp(d, out=d)
    w /= w.sum(1, keepdims=True)
    return w @ shift


_MATCHES = ("transport", "sinkhorn", "rank", "unbalanced", "partial")
_MATCH_REG = 0.05          # match="sinkhorn" and "unbalanced": entropy weight, as a fraction of the mean cost
_REGION_SIDE = 64          # spatial transfer finds regions in a copy of each picture this many pixels a side
_REGION_SAME = 10.0        # colours this close (CIELAB distance) make one area when finding regions
_REGION_MIN = 0.01         # a region smaller than this share of its picture joins the nearest larger one
_REGION_MAX = 48           # and at most this many regions are kept, however many pictures there are
_LIGHTNESS_WEIGHT = 3.0   # in the matching cost, a step in lightness counts three times a step in hue


def _logsumexp(x: np.ndarray, axis: int) -> np.ndarray:
    top = np.max(x, axis=axis, keepdims=True)
    top = np.where(np.isfinite(top), top, 0.0)
    with np.errstate(divide="ignore"):
        return (np.log(np.exp(x - top).sum(axis=axis, keepdims=True)) + top).squeeze(axis)


def _round_to_marginals(plan: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The nearest plan with exactly the given row and column sums (Altschuler, Weed and Rigollet 2017, Algorithm 2)."""
    rows = plan.sum(1)
    plan = plan * np.minimum(1, np.divide(a, rows, out=np.ones_like(a), where=rows > 0))[:, None]
    cols = plan.sum(0)
    plan = plan * np.minimum(1, np.divide(b, cols, out=np.ones_like(b), where=cols > 0))[None, :]
    er, ec = a - plan.sum(1), b - plan.sum(0)
    if er.sum() > 0:
        plan = plan + np.outer(er, ec) / er.sum()
    return np.maximum(plan, 0)


def _sinkhorn(a: np.ndarray, b: np.ndarray, cost: np.ndarray, reg: float, tol: float = 1e-7, max_iter: int = 5000) -> np.ndarray:
    """Entropy-regularised optimal transport, in the log domain, with epsilon scaling.

    Minimises <P, C> - eps H(P) with eps = reg * mean(C). Each iteration is two log-sum-exps over the (n, m) cost,
    so it scales to palettes of hundreds of colours, where the exact solver's shortest-path steps grow steeply.
    Working with log potentials (not the kernel exp(-C / eps)) keeps small eps from underflowing; starting with a
    large eps and halving it towards the target, warm-starting each stage, converges in far fewer iterations.
    Iterations stop once the row sums are within ``tol``; the final rounding then makes both sums exact.
    Negative costs are first shifted by their minimum (a constant shift changes no plan's ranking), so eps, and
    the mean cost it is measured in, are never negative: a negative eps would maximise the cost instead.
    """
    low = float(cost.min(initial=0.0))
    if low < 0:
        cost = cost - low
    scale = float(cost.mean()) or 1.0
    eps_final = max(reg * scale, 1e-9 * scale)
    with np.errstate(divide="ignore"):
        la, lb = np.log(a), np.log(b)
    u, v = np.zeros(len(a)), np.zeros(len(b))      # potentials divided by eps
    eps = max(scale, eps_final)
    while True:
        k = -cost / eps
        stage_tol = tol if eps <= eps_final else max(tol, 1e-3)
        for _ in range(max_iter):
            row = _logsumexp(k + v[None, :], 1)
            # Rows are what this update fixes; their error before it measures how far from converged we are.
            if np.abs(np.exp(u + row) - a).sum() < stage_tol:
                break
            u = la - row
            v = lb - _logsumexp(k + u[:, None], 0)
        if eps <= eps_final:
            break
        new = max(eps / 2, eps_final)
        u, v, eps = u * eps / new, v * eps / new, new
    with np.errstate(invalid="ignore"):
        plan = np.exp(np.nan_to_num(u[:, None] + v[None, :] + k, nan=-np.inf))
    return _round_to_marginals(plan, a, b)


def _unbalanced(a: np.ndarray, b: np.ndarray, cost: np.ndarray, reg: float, reg_m: float, tol: float = 1e-9,
                max_iter: int = 20000) -> np.ndarray:
    r"""Entropic unbalanced optimal transport with KL penalties on the marginals, in the log domain.

    Solves (Chizat, Peyre, Schmitzer and Vialard 2018, "Scaling algorithms for unbalanced optimal transport
    problems", Math. Comp. 87; Liero, Mielke and Savare 2018 for the unregularised problem)

    .. math::

        \min_{P \ge 0} \; \langle C, P \rangle + \varepsilon\,\mathrm{KL}(P \,|\, a b^T)
            + \rho\,\mathrm{KL}(P \mathbf 1 \,|\, a) + \rho\,\mathrm{KL}(P^T \mathbf 1 \,|\, b)

    with :math:`\mathrm{KL}(x|y) = \sum x \log(x/y) - x + y`, ``eps = reg * mean(C)`` and ``rho = reg_m * mean(C)``.
    The rows and columns of P only have to come close to ``a`` and ``b``: missing or extra mass costs rho per unit
    of KL divergence, so a colour that is expensive to reach is left out rather than forced. The optimum is
    :math:`P_{ij} = a_i b_j \exp((f_i + g_j - C_{ij}) / \varepsilon)`, and the scaling algorithm alternates

    .. math::

        f_i \leftarrow -\tfrac{\rho}{\rho + \varepsilon}\,\varepsilon
            \log \sum_j b_j \exp((g_j - C_{ij}) / \varepsilon), \qquad
        g_j \leftarrow -\tfrac{\rho}{\rho + \varepsilon}\,\varepsilon
            \log \sum_i a_i \exp((f_i - C_{ij}) / \varepsilon),

    which is Sinkhorn's update damped by :math:`\rho / (\rho + \varepsilon)` (rho = infinity is balanced Sinkhorn).
    That factor is also the method's weak point: as rho grows the iteration slows down along one direction, adding
    a constant to f and taking it from g, to which the entropic term is blind. After each sweep the potentials are
    therefore moved along that direction to its exact optimum (the dual is concave, so this is one more block of
    coordinate ascent and keeps convergence), :math:`\lambda = \tfrac{\rho}{2}\log(\langle a, e^{-f/\rho}\rangle
    / \langle b, e^{-g/\rho}\rangle)`, :math:`f \mathrel{+}= \lambda`, :math:`g \mathrel{-}= \lambda` (the
    translation-invariant Sinkhorn of Sejourne, Vialard and Peyre 2022, "Faster unbalanced optimal transport").
    Like ``_sinkhorn`` it works with log-sum-exps, never with the kernel itself, and starts with a large eps that is
    halved towards the target, warm-starting each stage. It stops once no potential moves by more than ``tol * eps``.
    """
    scale = float(np.abs(cost).mean()) or 1.0
    eps_final = max(reg * scale, 1e-9 * scale)
    rho = reg_m * scale
    with np.errstate(divide="ignore"):
        la, lb = np.log(a), np.log(b)
    f, g = np.zeros(len(a)), np.zeros(len(b))      # dual potentials, in the cost's units
    eps = max(scale, eps_final)

    def shift(f, g):
        # The optimal lambda for (f + lambda, g - lambda), from log-sum-exps so large potentials don't overflow.
        top = _logsumexp((la - f / rho)[None], 1)[0]
        bot = _logsumexp((lb - g / rho)[None], 1)[0]
        lam = rho / 2 * (top - bot)
        return (f + lam, g - lam) if np.isfinite(lam) else (f, g)

    while True:
        damp = rho / (rho + eps)
        stage_tol = tol if eps <= eps_final else max(tol, 1e-4)
        for _ in range(max_iter):
            f_new = -damp * eps * _logsumexp(lb[None, :] + (g[None, :] - cost) / eps, 1)
            g_new = -damp * eps * _logsumexp(la[:, None] + (f_new[:, None] - cost) / eps, 0)
            f_new, g_new = shift(f_new, g_new)
            moved = max(np.abs(f_new - f).max(initial=0), np.abs(g_new - g).max(initial=0))
            f, g = f_new, g_new
            if moved < stage_tol * eps:
                break
        if eps <= eps_final:
            break
        eps = max(eps / 2, eps_final)
    with np.errstate(invalid="ignore"):
        plan = np.exp(np.nan_to_num(la[:, None] + lb[None, :] + (f[:, None] + g[None, :] - cost) / eps, nan=-np.inf))
    return plan


def _partial(a: np.ndarray, b: np.ndarray, cost: np.ndarray, mass: float) -> np.ndarray:
    r"""Exact partial optimal transport: the cheapest way to move only ``mass`` of the total.

    .. math::

        \min_{P \ge 0} \langle C, P \rangle \quad\text{subject to}\quad P\mathbf 1 \le a,\;
            P^T \mathbf 1 \le b,\; \mathbf 1^T P \mathbf 1 = m

    (Caffarelli and McCann 2010, Figalli 2010, "The optimal partial transport problem"). Solved as a balanced
    problem with one dummy point added to each side (Chapel, Alaya and Gasso 2020, "Partial optimal transport with
    applications on positive-unlabeled learning", Prop. 1): a dummy target of mass ``|a| - m`` takes, for free, the
    mass that stays behind, and a dummy source of mass ``|b| - m`` fills, for free, the room that stays empty.
    Moving dummy to dummy costs ``A > max(0, -min C)``, so any plan that uses it is beaten by one that moves that much
    more real mass instead, and exactly ``m`` moves between real points. The real block of the balanced plan is then
    the optimal partial plan.
    """
    n, m = cost.shape
    big = float(np.abs(cost).max()) + 1.0
    ext = np.zeros((n + 1, m + 1))
    ext[:n, :m] = cost
    ext[n, m] = big
    a_ext = np.append(a, max(b.sum() - mass, 0.0))
    b_ext = np.append(b, max(a.sum() - mass, 0.0))
    return _exact(a_ext, b_ext, ext)[:n, :m]


_SOLVERS = ("exact", "sinkhorn", "unbalanced", "partial")


def transport_plan(a: np.ndarray, b: np.ndarray, cost: np.ndarray, method: str = "exact", reg: float = 0.01,
                   reg_m: float = 1.0, mass: float = 1.0) -> np.ndarray:
    """Optimal transport between two small weighted sets: how much of ``a[i]`` goes to ``b[j]``.

    ``a`` (n,) and ``b`` (m,) are non-negative masses (each is scaled to sum to 1), and
    ``cost`` (n, m) is the price of moving one unit from i to j. Returns the plan (n, m)
    whose rows sum to ``a`` and columns to ``b`` with the smallest total cost.

    Solved exactly as a min-cost flow by successive shortest paths: repeatedly find the
    cheapest way to move mass from a source with mass left to a sink with room left,
    allowing earlier moves to be undone, and push as much as that path allows. Each step
    empties a source, fills a sink or undoes a move, so palettes of a few dozen colours
    take well under a millisecond per step.

    ``method="sinkhorn"`` solves the entropy-regularised problem instead (Cuturi 2013): the cheapest plan once
    a penalty for concentrating mass, ``reg`` times the mean cost, is added. It is much faster for large sets
    (hundreds of colours) and spreads each source over several near-equal targets rather than picking one; as
    ``reg`` goes to 0 it approaches the exact plan. Its rows and columns still sum exactly to ``a`` and ``b``.

    ``method="unbalanced"`` relaxes the marginals (entropic unbalanced transport, Chizat et al. 2018; see
    ``_unbalanced`` for the equations): rows and columns only have to come close to ``a`` and ``b``, a gap costing
    ``reg_m`` times the mean cost per unit of KL divergence. Mass that would be expensive to move is dropped (or
    extra mass created where it is cheap), so a small far-away share no longer drags a cluster across the colour
    space. As ``reg_m`` grows the plan approaches the balanced Sinkhorn plan with the same ``reg``; as it shrinks
    each row approaches a softmin over the columns, weighted by ``b``.

    ``method="partial"`` moves only the fraction ``mass`` (0 to 1) of the total, exactly, the cheapest part of it:
    rows sum to at most ``a``, columns to at most ``b`` and the whole plan to ``mass`` (Figalli 2010; solved
    through the dummy-point reduction of Chapel et al. 2020, see ``_partial``). ``mass=1`` is the exact plan.
    """
    if method not in _SOLVERS:
        raise InvalidOptionError(f"method must be one of {', '.join(_SOLVERS)}")
    if not reg > 0:
        raise InvalidOptionError("reg must be greater than 0")
    if not reg_m > 0:
        raise InvalidOptionError("reg_m must be greater than 0")
    if not 0 < mass <= 1:
        raise InvalidOptionError("mass must be in (0, 1]: the fraction of the total to move")
    a = np.maximum(np.asarray(a, dtype=float).reshape(-1), 0)
    b = np.maximum(np.asarray(b, dtype=float).reshape(-1), 0)
    cost = np.asarray(cost, dtype=float)
    if a.sum() <= 0 or b.sum() <= 0 or cost.shape != (len(a), len(b)):
        raise InvalidPaletteError("transport_plan needs two non-empty sets of masses and a cost of shape (len(a), len(b))")
    if not (np.isfinite(a).all() and np.isfinite(b).all() and np.isfinite(cost).all()):
        raise InvalidPaletteError("transport_plan needs finite masses and costs (found NaN or infinity)")
    a, b = a / a.sum(), b / b.sum()
    if method == "sinkhorn":
        return _sinkhorn(a, b, cost, reg)
    if method == "unbalanced":
        return _unbalanced(a, b, cost, reg, reg_m)
    if method == "partial":
        return _partial(a, b, cost, mass) if mass < 1 else _exact(a, b, cost)
    return _exact(a, b, cost)


def _exact(a: np.ndarray, b: np.ndarray, cost: np.ndarray) -> np.ndarray:
    """The exact plan between masses with equal totals, by successive shortest paths (see ``transport_plan``)."""
    n, m = cost.shape
    flow = np.zeros((n, m))
    supply, room = a.copy(), b.copy()
    tol = 1e-12
    step = 1e-12 * (np.abs(cost).max() + 1)   # distance changes smaller than rounding error don't count
    for _ in range(4 * (n + m) ** 2):
        if supply.max() <= tol or room.max() <= tol:
            break
        # Bellman-Ford from every source with mass left. Forward moves i -> j cost cost[i, j];
        # undoing part of an earlier move j -> i earns it back.
        di = np.where(supply > tol, 0.0, np.inf)
        dj = np.full(m, np.inf)
        via_i = np.full(m, -1)   # dj[j] was reached from source via_i[j]
        via_j = np.full(n, -1)   # di[i] was reached by undoing a move from sink via_j[i]
        for _ in range(n + m + 1):
            cand = di[:, None] + cost
            best = cand.argmin(0)
            new_dj = cand[best, np.arange(m)]
            better_j = new_dj < dj - step
            dj = np.where(better_j, new_dj, dj)
            via_i = np.where(better_j, best, via_i)
            back = np.where(flow > tol, dj[None, :] - cost, np.inf)
            bj = back.argmin(1)
            new_di = back[np.arange(n), bj]
            better_i = new_di < di - step
            if not better_i.any() and not better_j.any():
                break
            di = np.where(better_i, new_di, di)
            via_j = np.where(better_i, bj, via_j)
        open_j = np.where(room > tol, dj, np.inf)
        j = int(open_j.argmin())
        # Walk the path back to its source, noting the moves it makes and undoes.
        path, push = [], room[j]
        for _ in range(n + m):
            i = int(via_i[j])
            path.append((i, j, +1))
            if via_j[i] < 0:
                break
            j = int(via_j[i])
            path.append((i, j, -1))
            push = min(push, flow[i, j])
        else:
            raise RuntimeError("transport_plan: shortest-path search did not reach a source")
        push = min(push, supply[i])
        for pi, pj, sign in path:
            flow[pi, pj] += sign * push
        supply[i] -= push
        room[path[0][1]] -= push
    return np.maximum(flow, 0)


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
        from .plugins import check_matching_result, matching

        solve = matching.get(match)
        plan = solve(a, shares, cost)
        if solve is not matching._builtins.get(match):   # the built-ins' plans are right by construction
            plan = check_matching_result(match, plan, kt, k)
    got = plan.sum(1, keepdims=True)
    # Each cluster moves to the mean of what it receives (unbalanced plans can leave a row nearly empty, but
    # never exactly: every entry is an exponential).
    return np.divide(plan @ src, got, out=centres.copy(), where=got > 0) - centres


_TRANSFER_GAMUTS = ("map", "clip", "p3")


def _from_lab(lab: np.ndarray, gamut: str) -> np.ndarray:
    if gamut == "p3":
        from .wide import lab_to_wide

        return lab_to_wide(lab, "p3")
    return lab_to_rgb(lab, gamut)


def _result(out: np.ndarray, alpha, gamut: str) -> np.ndarray:
    res = _with_alpha(out, alpha)
    if gamut == "p3":
        from .wide import WideImage

        return WideImage(res)
    return res


@dataclass(frozen=True)
class TransferPlan:
    """How ``transfer`` moves a picture's colours: its clusters in Lab and each one's offset.

    Made by ``plan_transfer``. ``apply`` repaints any picture with it, so one plan made from a
    whole clip repaints every frame the same way and nothing flickers.
    """

    centres: np.ndarray   # (n, 3) the target's colour clusters, in CIELAB; (n, 5) with their place when spatial
    shifts: np.ndarray    # (n, 3) each cluster's offset in CIELAB, already scaled by strength and lightness
    spatial: float = 0.0  # how much a pixel's place counts against its colour in choosing its clusters
    # the plan_transfer options it was made with (k, seed, strength, match, lightness, spatial, strictness, fraction),
    # when known; recorded in saved plans, and not part of what makes two plans equal
    options: Mapping | None = field(default=None, compare=False, repr=False)

    def to_dict(self) -> dict:
        """The plan as plain JSON-ready values: ``plans.plan_to_dict``."""
        from .plans import plan_to_dict

        return plan_to_dict(self)

    def save(self, path: str | Path) -> Path:
        """Write the plan to ``path`` as JSON (``plans.save_plan``); ``TransferPlan.load`` reads it back exactly."""
        from .plans import save_plan

        return save_plan(self, path)

    @classmethod
    def from_dict(cls, d: Mapping) -> TransferPlan:
        """The plan ``to_dict`` wrote (or its JSON, parsed), checked: ``plans.plan_from_dict``."""
        from .plans import plan_from_dict

        return cls._from_file(plan_from_dict(d))

    @classmethod
    def load(cls, path: str | Path) -> TransferPlan:
        """Read a plan ``save`` (or ``plans.save_plan``) wrote. ``apply`` repaints exactly as the saved plan did."""
        from .plans import load_plan

        return cls._from_file(load_plan(path))

    @classmethod
    def _from_file(cls, f) -> TransferPlan:
        return cls(f.centres, f.shifts, f.spatial, f.options)

    @classmethod
    def fit(cls, target, source_colours, **options) -> TransferPlan:
        """``plan_transfer(target, source_colours, **options)``. ``source_colours`` can also be a ``Palette``,
        whose shares are then used."""
        from .api import Palette

        if isinstance(source_colours, Palette):
            if options.get("source_shares") is not None:
                raise InvalidOptionError("a Palette brings its own shares; use palette.with_shares(...) to change them")
            options = {**options, "source_shares": source_colours.shares}
            source_colours = source_colours.colours
        return plan_transfer(target, source_colours, **options)

    def shift_of(self, lab: np.ndarray, xy: np.ndarray | None = None) -> np.ndarray:
        """Each Lab colour's offset: a soft blend of the offsets of the clusters nearest to it.

        For a spatial plan, ``xy`` is each pixel's place (``_positions``), and nearness counts place too."""
        if self.spatial:
            if xy is None:
                raise InvalidOptionError("a spatial plan needs each pixel's position")
            lab = np.concatenate([lab, xy * self.spatial], -1)
        return _blended_shift(lab, self.centres, self.shifts)

    def apply(self, img: np.ndarray, smooth: bool = True, gamut: str = "map", mask: np.ndarray | None = None,
              threads: int | None = 1) -> np.ndarray:
        """Repaint ``img`` with this plan; see ``transfer`` for ``smooth``, ``gamut``, ``mask`` and ``threads``."""
        if gamut not in _TRANSFER_GAMUTS:
            raise InvalidOptionError("gamut must be 'map', 'clip' or 'p3'")
        threads = _check_threads(threads)
        target, alpha = _as_image(img)
        h, w = target.shape[:2]
        m = None if mask is None else _check_mask(mask, h, w)
        if not np.any(self.shifts) and _fits(target, gamut):
            # Nothing moves (strength 0): the picture as it is, not through a Lab round trip.
            return _result(target.copy(), alpha, gamut)
        full, res = _output(target.shape, alpha, target.dtype)
        out = res.reshape(h, w, 3)

        if not smooth or min(h, w) < 8:
            mflat = None if m is None else m.reshape(-1, 1)

            def chunk(i: int) -> None:
                lab = rgb_to_lab(_pixels(target, i, i + _CHUNK))
                xy = _positions(np.arange(i, min(i + _CHUNK, len(res))), h, w) if self.spatial else None
                off = self.shift_of(lab, xy)
                if mflat is not None:
                    off *= mflat[i:i + _CHUNK]
                res[i:i + _CHUNK] = _from_lab(lab + off, gamut)

            _in_bands(chunk, range(0, len(res), _CHUNK), threads)
            _keep_unmasked(out, target, m)
            return _result(full, None, gamut)

        s = max(1, -(-max(h, w) // _GUIDE_SIDE))
        small = rgb_to_lab(_shrink(target, s))
        hs, ws = small.shape[:2]
        xy = None
        if self.spatial:   # each small pixel's centre, in the full picture's coordinates
            gy, gx = np.mgrid[0:hs, 0:ws]
            scale = 100.0 / max(h, w)
            xy = np.stack([((gx + 0.5) * w / ws) * scale, ((gy + 0.5) * h / hs) * scale], -1).reshape(-1, 2)
        offset = self.shift_of(small.reshape(-1, 3), xy).reshape(hs, ws, 3)
        a, b = _guided_coeffs(small[..., 0] / 100, offset, max(2, round(min(hs, ws) / 100)), _GUIDE_EPS)
        # Full size, in float32 (a result within 1e-5 of float64, far below one 8-bit step): stretch the
        # small coefficient maps across once, then each band only blends two rows of them.
        wide = _stretch_columns(np.concatenate([a, b], -1).astype(np.float32), w)
        band = max(1, _CHUNK // w)

        def rows(y: int) -> None:
            y1 = min(h, y + band)
            lab = rgb_to_lab(target[y:y1].astype(np.float32))
            ab = _stretch_rows(wide, h, y, y1)
            off = ab[..., :3] * (lab[..., :1] / 100) + ab[..., 3:]
            if m is not None:
                off *= m[y:y1, :, None]
            lab += off
            out[y:y1] = _from_lab(lab, gamut)

        _in_bands(rows, range(0, h, band), threads)
        _keep_unmasked(out, target, m)
        return _result(full, None, gamut)


def _check_threads(threads) -> int:
    if threads is None:
        return min(_THREADS_MAX, os.cpu_count() or 1)
    if isinstance(threads, bool) or not isinstance(threads, (int, np.integer)) or threads < 1:
        raise InvalidOptionError("threads must be a whole number of at least 1, or None for one per CPU (up to 8)")
    return int(threads)


def _in_bands(work, starts: range, threads: int) -> None:
    """``work(start)`` for every band, on up to ``threads`` threads (numpy lets go of the GIL for most of the work).

    Each band reads only its own pixels and writes only its own part of the result, and a band is cut the same
    way whatever the number of threads, so the result is the same, bit for bit, on one thread or many. Each thread
    has its own band of work in memory at once."""
    if threads == 1 or len(starts) < 2:
        for start in starts:
            work(start)
        return
    with ThreadPoolExecutor(min(threads, len(starts))) as pool:
        for _ in pool.map(work, starts):   # re-raises the first error
            pass


def _fits(rgb: np.ndarray, gamut: str) -> bool:
    """Whether every colour is already inside ``gamut``, so a zero shift leaves it exactly as it is."""
    if gamut == "p3":
        from .wide import in_display_p3

        return bool(in_display_p3(rgb, tol=1e-7).all())
    return bool(rgb.min() >= 0 and rgb.max() <= 1)


def _keep_unmasked(out: np.ndarray, target: np.ndarray, m: np.ndarray | None) -> np.ndarray:
    """Pixels the mask leaves alone (0) exactly as they were, not just through a Lab round trip."""
    if m is not None:
        np.copyto(out, target, where=(m == 0)[..., None])
    return out


def _check_mask(mask, h: int, w: int) -> np.ndarray:
    m = np.asarray(mask, dtype=np.float32)
    if m.shape != (h, w):
        raise InvalidOptionError(f"mask must have the picture's height and width, {(h, w)}, got {m.shape}")
    if not np.isfinite(m).all() or m.min() < 0 or m.max() > 1:
        raise InvalidOptionError("mask values must be between 0 (leave as it is) and 1 (repaint fully)")
    return m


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


def _components(labels: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Number the 4-connected areas of equal ``labels`` among the ``valid`` pixels from 0; others get -1."""
    h, w = labels.shape
    n = h * w
    comp = np.where(valid, np.arange(n).reshape(h, w), n)
    across = (labels[:, 1:] == labels[:, :-1]) & valid[:, 1:] & valid[:, :-1]
    down = (labels[1:] == labels[:-1]) & valid[1:] & valid[:-1]
    while True:
        before = comp.copy()
        left, right = comp[:, :-1].copy(), comp[:, 1:].copy()
        comp[:, 1:] = np.minimum(comp[:, 1:], np.where(across, left, n))
        comp[:, :-1] = np.minimum(comp[:, :-1], np.where(across, right, n))
        up, below = comp[:-1].copy(), comp[1:].copy()
        comp[1:] = np.minimum(comp[1:], np.where(down, up, n))
        comp[:-1] = np.minimum(comp[:-1], np.where(down, below, n))
        flat = np.append(comp.reshape(-1), n)
        for _ in range(4):   # each pixel jumps to its root's root, so long areas don't take one step a pixel
            flat = flat[flat]
        comp = flat[:-1].reshape(h, w)
        if np.array_equal(comp, before):
            break
    out = np.full(n, -1)
    keep = comp.reshape(-1) < n
    out[keep] = np.unique(comp.reshape(-1)[keep], return_inverse=True)[1]
    return out.reshape(h, w)


def _regions(thumbs: list, colours: np.ndarray, spatial: float) -> tuple[np.ndarray, np.ndarray]:
    """The connected areas of each colour in the pictures, as (Lab, place * spatial) features and shares.

    Each pixel of each thumbnail takes its nearest colour of ``colours`` (colours within ``_REGION_SAME`` of
    each other counting as one); each 4-connected area of one colour is a region. A region keeps its mean
    colour, its mean place and its share of its picture (every picture counting equally). Specks below
    ``_REGION_MIN`` join the nearest larger region, and at most ``_REGION_MAX`` regions are kept (the
    largest), so the plan stays small for a long video.
    """
    # Colours closer than _REGION_SAME count as one, so a smooth sky that k-means cut in two stays one area.
    near = _sq_dists(colours, colours) < _REGION_SAME ** 2
    same = np.arange(len(colours))
    for _ in range(len(colours)):   # each colour takes the lowest number among those it is near, and so on
        same = np.where(near, same[None], len(colours)).min(1)
    feats, mass = [], []
    for lab, opaque in thumbs:
        hs, ws = opaque.shape
        flat = lab.reshape(-1, 3).astype(float)
        labels = same[np.argmin(_sq_dists(flat, colours), 1)].reshape(hs, ws)
        comp = _components(labels, opaque).reshape(-1)
        keep = comp >= 0
        if not keep.any():
            continue
        m = comp.max() + 1
        size = np.bincount(comp[keep], minlength=m).astype(float)
        xy = _positions(np.arange(hs * ws), hs, ws)[keep]
        f = np.concatenate([flat[keep], xy * spatial], 1)
        means = np.stack([np.bincount(comp[keep], f[:, j], m) for j in range(5)], 1) / size[:, None]
        feats.append(means)
        mass.append(size / size.sum() / len(thumbs))
    feats, mass = np.concatenate(feats), np.concatenate(mass)
    big = mass >= _REGION_MIN / len(thumbs)
    if big.sum() > _REGION_MAX:
        big = np.zeros(len(mass), bool)
        big[np.argsort(-mass)[:_REGION_MAX]] = True
    elif not big.any():
        big[np.argmax(mass)] = True
    centres = feats[big]
    for _ in range(10):   # Lloyd's steps weighted by area: specks and look-alike regions join their nearest
        home = np.argmin(_sq_dists(feats, centres), 1)
        size = np.bincount(home, mass, len(centres))
        moved = np.stack([np.bincount(home, mass * feats[:, j], len(centres)) for j in range(5)], 1)
        moved = moved[size > 0] / size[size > 0, None]
        if moved.shape == centres.shape and np.allclose(moved, centres):
            break
        centres = moved
    home = np.argmin(_sq_dists(feats, centres), 1)
    return centres, np.bincount(home, mass, len(centres))


def plan_transfer(target, source_colours: np.ndarray, k: int | None = None, seed: int = 0, strength: float = 1.0,
                  source_shares: np.ndarray | None = None, match: str = "transport", lightness: float = 0.5,
                  count: int | None = None, spatial: float = 0.0, mask: np.ndarray | None = None,
                  strictness: float = 1.0, fraction: float = 0.8) -> TransferPlan:
    """Decide how ``transfer`` will move each of the target's colours, without repainting anything.

    ``target`` is a picture, or a sequence of pictures (such as a video's frames) whose colours
    are pooled, so one plan suits them all. The other arguments are ``transfer``'s.

    ``target`` can also be an iterator that yields frames one at a time (``iter_frames``), given
    ``count``, its number of frames: then only a small sample of each frame is kept, so a long
    video is planned in little memory. The plan is the same as from a list of the same frames.

    ``mask`` (one picture only; its height and width, 0 to 1) plans from part of the picture: only the pixels
    where the mask is at least 0.5 are sampled, so the plan is made for the colours there (see ``transfer``'s
    ``plan_on``).
    """
    _check_plan_options(strength, match, lightness, spatial, strictness, fraction)
    if mask is not None:
        target = _masked(target, mask)
    thumbs = [] if spatial else None
    sample = _pooled_sample(target, 6000, seed, count, thumbs)
    return _plan_from_sample(sample, thumbs, source_colours, k, seed, strength, source_shares, match, lightness, spatial,
                             strictness, fraction)


def _is_matching_plugin(match) -> bool:
    from .plugins import matching

    return match in matching


def _match_names() -> list[str]:
    """Every ``match`` that ``transfer`` and ``plan_transfer`` accept: the built-in methods, then the matching
    plugins registered in ``palette_thief.plugins.matching`` (in code or by installed packages)."""
    from .plugins import matching

    return list(_MATCHES) + [name for name in matching.names() if name not in _MATCHES]


def _check_plan_options(strength: float, match: str, lightness: float, spatial: float, strictness: float, fraction: float):
    if not 0 <= strength <= 1:
        raise InvalidOptionError("strength must be between 0 (unchanged) and 1 (full transfer)")
    if match not in _MATCHES and not _is_matching_plugin(match):
        raise InvalidOptionError(f"match must be one of {', '.join(_match_names())}")
    if not 0 <= lightness <= 1:
        raise InvalidOptionError("lightness must be between 0 (keep the target's) and 1 (follow the palette's)")
    if not 0 <= spatial <= 2:
        raise InvalidOptionError("spatial must be between 0 (colour only) and 2")
    if not (np.isfinite(strictness) and strictness > 0):
        raise InvalidOptionError("strictness must be a positive number")
    if not 0 < fraction <= 1:
        raise InvalidOptionError("fraction must be in (0, 1]: the share of the picture that moves")


def _masked(target, mask) -> np.ndarray:
    """``target`` with the pixels where ``mask`` is below 0.5 made transparent, so sampling skips them."""
    if not isinstance(target, np.ndarray) or target.ndim not in (2, 3):
        raise InvalidOptionError("a mask plans from one picture, not a sequence of them")
    rgb, alpha = _as_image(target)
    m = _check_mask(mask, *rgb.shape[:2]) >= 0.5
    keep = m if alpha is None else m & (alpha >= 0.5)
    if not keep.any():
        raise InvalidOptionError("the mask selects no (opaque) pixels to plan from: it is below 0.5 everywhere")
    out = np.concatenate([np.asarray(rgb), keep[..., None].astype(rgb.dtype)], -1)
    from .wide import WideImage

    return WideImage(out) if isinstance(target, WideImage) else out


def _plan_from_sample(sample: np.ndarray, thumbs: list | None, source_colours, k: int | None, seed: int, strength: float,
                      source_shares, match: str, lightness: float, spatial: float, strictness: float = 1.0,
                      fraction: float = 0.8) -> TransferPlan:
    """``plan_transfer`` from pixels already sampled (and, when spatial, the pictures' thumbnails)."""
    source_colours = _check_colours(source_colours)
    k = k or len(source_colours)
    if k != len(source_colours):
        raise InvalidOptionError("k must match the number of source colours")
    if source_shares is None:
        shares = np.full(k, 1 / k)
    else:
        shares = np.asarray(source_shares, dtype=float).reshape(-1)
        if len(shares) != k or not np.all(np.isfinite(shares)) or shares.min() < 0 or shares.sum() <= 0:
            raise InvalidPaletteError("source_shares must be one non-negative number per source colour, not all zero")
        shares = shares / shares.sum()
    # A target with fewer distinct colours than the palette gets fewer clusters.
    kt = min(k, len(_distinct(sample)[1]))
    centres, labels, _ = kmeans(rgb_to_lab(sample), kt, seed=seed, restarts="auto")
    mass = np.bincount(labels, minlength=kt).astype(float)
    if spatial and kt > 1:
        # Regions, not just colours: each connected area of a colour is matched on its own, so one colour in
        # two places (a sky and its reflection) can go two ways. An exact plan is sparse, so most regions
        # take a single palette colour and none is split into a patchwork.
        assert thumbs is not None
        centres, mass = _regions(thumbs, centres, spatial)
    elif spatial:   # a one-colour target: one region, wherever it is
        centres = np.concatenate([centres, np.full((1, 2), 50.0 * spatial)], 1)
    scale = np.array([lightness, 1.0, 1.0]) * strength
    shift = _cluster_shifts(centres[:, :3], mass, rgb_to_lab(source_colours), shares, match, strictness, fraction) * scale
    options = {"k": int(k), "seed": int(seed), "strength": float(strength), "match": match, "lightness": float(lightness),
               "spatial": float(spatial), "strictness": float(strictness), "fraction": float(fraction)}
    return TransferPlan(centres, shift, spatial, options)


def transfer(target: np.ndarray, source_colours: np.ndarray, k: int | None = None, seed: int = 0,
             smooth: bool = True, strength: float = 1.0, source_shares: np.ndarray | None = None,
             match: str = "transport", lightness: float = 0.5, gamut: str = "map",
             mask: np.ndarray | None = None, spatial: float = 0.0, plan_on: str = "picture",
             strictness: float = 1.0, fraction: float = 0.8, threads: int | None = 1) -> np.ndarray:
    """Repaint ``target`` with another picture's palette, keeping its shading.

    Cluster the target into the same number of colours, decide which palette
    colour each cluster becomes, and shift every pixel by its cluster's offset
    in Lab, so texture and shading survive.

    ``match`` decides the pairing:

    - ``"transport"`` (the default): optimal transport between the target's
      clusters and the palette, weighted by how much of each picture every
      colour covers (``source_shares``, from ``palette``; equal if not given).
      A sky that fills half the target can't all become a colour that covers
      5% of the source: it is shared out, and each cluster moves to the
      average of the colours it receives. The cost of moving a cluster is its
      Lab distance, with lightness counted three times, so shading order mostly
      survives.
    - ``"sinkhorn"``: entropy-regularised transport (see ``transport_plan``).
      Each cluster receives a blend of the nearby palette colours rather than
      the cheapest split, so clusters that sit close together move more
      alike: softer, with less risk of two similar shades being sent to very
      different colours, at some cost in colour fidelity.
    - ``"rank"``: 0.1's pairing by lightness rank, darkest with darkest. It
      ignores how much of each picture a colour covers.
    - ``"unbalanced"``: entropic unbalanced transport (Chizat et al. 2018;
      see ``transport_plan``). Like ``"sinkhorn"``, but the palette's shares
      are a preference rather than a rule: ``strictness`` (above 0; default 1)
      is what a departure from them costs, in units of the mean matching
      cost. Low values let each cluster go to the palette colours nearest to
      it whatever their shares (a picture that is mostly blue stays mostly
      blue even if the palette is mostly orange); high values approach
      ``"sinkhorn"``, which follows the shares exactly.
    - ``"partial"``: exact partial transport (Figalli 2010). Only ``fraction``
      (0 to 1; default 0.8) of the picture is matched with the palette, the
      part that is cheapest to move; the rest keeps its colour. A colour far
      from every palette colour (a red coat in a palette of blues and greens)
      is left as it is instead of being forced onto one. A cluster that is
      partly matched moves partly, in proportion.

    ``lightness`` (0 to 1) is how far lightness follows the palette, while hue
    and colourfulness move all the way. A photo's shading lives in its
    lightness, and matching it fully can turn a bright sky dark because the
    source is dark; 0.5, the default, keeps most of the shading. ``match="rank",
    lightness=1`` is 0.1's pairing.

    Each pixel's shift blends the shifts of its nearest clusters. On a noisy
    pixel that blend flickers, and a high-contrast palette turns the flicker
    into speckle. With ``smooth`` (the default) the shift field goes through a
    guided filter steered by the picture's own lightness, so shifts change at
    the picture's edges but not on its grain. The filter runs on a copy at
    most about 512 pixels across and is scaled back up (He and Sun's fast
    guided filter, 2015), so memory stays small for large photos.

    ``strength`` scales every shift: 0 leaves the picture as it is, 1 moves each
    cluster all the way. Values between trade colour fidelity for the
    picture's own look (see benchmarks/photos.md).

    ``spatial`` (0 to 2; 0, the default, ignores where colours are) makes the
    transfer aware of regions. Each connected area of a colour in the target
    is matched to the palette on its own, so the same colour in two parts of
    the picture (a sky and its reflection in water, a wall in sun and in
    shade) can become different palette colours. An exact plan is sparse, so
    most regions take one palette colour rather than a blend. Each pixel then
    follows the regions nearest to it in colour and in place; place is
    measured with the longest side running 0 to 100, scaled by ``spatial``,
    so at 1 crossing the picture counts like a 100-unit change in colour.

    ``mask`` (an array of the picture's height and width, 0 to 1) limits the
    repaint to part of the picture: 1 repaints fully, 0 leaves the pixel as it
    is. ``colour_mask`` builds one from a colour picked in the picture.
    Pixels where the mask is 0 are returned exactly as they were. By default
    (``plan_on="picture"``) the plan still comes from the whole picture's
    colours; ``plan_on="mask"`` plans from the pixels where the mask is at
    least 0.5 only, so recolouring just the sky matches the sky's own colours
    with the palette, rather than the sky's share of a plan made for
    everything.

    The steps that decide each cluster's move are ``plan_transfer``; this
    function is ``plan_transfer(...).apply(...)``. Planning once and applying
    the plan to many frames keeps a video from flickering.

    Some shifted colours fall outside what a screen can show. ``gamut="map"``
    (the default) brings them back keeping their hue and lightness, giving up
    only colourfulness (CSS Color 4's gamut mapping); ``"clip"`` clips each
    channel, as 0.1 did, which keeps the colour error lowest on average but
    can turn hues (see the numbers in BENCHMARKS.md). ``"p3"`` maps into
    Display P3 instead and returns a ``WideImage`` (extended sRGB), keeping the
    colours beyond sRGB that wide-gamut screens show; ``save_image`` writes it
    with a Display P3 profile.

    ``threads`` repaints the full-size picture in bands on that many threads
    (``None``: one per CPU, up to 8). The result is the same, bit for bit, as
    on one thread. Each extra thread holds one more band of work in memory:
    about 16 MB, or about 4 MB per cluster with ``smooth=False`` (190 MB more
    a thread at ``k=48``).
    """
    if gamut not in _TRANSFER_GAMUTS:
        raise InvalidOptionError("gamut must be 'map', 'clip' or 'p3'")
    if plan_on not in ("picture", "mask"):
        raise InvalidOptionError("plan_on must be 'picture' or 'mask'")
    if plan_on == "mask" and mask is None:
        raise InvalidOptionError("plan_on='mask' needs a mask")
    plan = plan_transfer(target, source_colours, k=k, seed=seed, strength=strength, source_shares=source_shares,
                         match=match, lightness=lightness, spatial=spatial, mask=mask if plan_on == "mask" else None,
                         strictness=strictness, fraction=fraction)
    return plan.apply(target, smooth=smooth, gamut=gamut, mask=mask, threads=threads)


def transfer_frames(frames, source_colours: np.ndarray, source_shares: np.ndarray | None = None, smooth: bool = True,
                    gamut: str = "map", scenes: bool | float = False, **options):
    """Repaint a sequence of frames (a video, an animation) with one plan, so colours don't flicker.

    Repainting each frame on its own clusters each frame afresh, and the clusters (and so the
    colours) jump a little from frame to frame. Here the plan is made once from all the frames'
    pooled colours and applied to every frame. ``frames`` is a list of pictures; ``options``
    are ``plan_transfer``'s. Yields the repainted frames in order.

    ``scenes=True`` makes one plan per scene instead, splitting the frames where the picture cuts
    to another scene (``scene_cuts``), so each scene is matched with the palette on its own colours
    and stays steady within itself. A number instead of ``True`` is a fixed cut threshold.
    """
    from .temporal import _frame_plans

    frames = list(frames)
    plan_of = _frame_plans(frames, source_colours, source_shares, scenes=scenes, **options)
    for i, frame in enumerate(frames):
        yield plan_of(i).apply(frame, smooth=smooth, gamut=gamut)


def colour_mask(img: np.ndarray, colour, tolerance: float = 15.0, softness: float = 10.0) -> np.ndarray:
    """A mask for ``transfer`` selecting the parts of a picture near ``colour`` (RGB in [0, 1]).

    Pixels within ``tolerance`` (CIELAB distance; about 2.3 is just noticeable) get 1, those
    more than ``tolerance + softness`` away get 0, with a smooth ramp between so the edit has
    no hard edge. Returns floats of the picture's height and width.
    """
    if tolerance < 0 or softness < 0:
        raise InvalidOptionError("tolerance and softness must not be negative")
    rgb, _ = _as_image(img)
    target = rgb_to_lab(_check_colours(np.reshape(colour, (1, 3))))[0].astype(np.float32)
    h, w = rgb.shape[:2]
    out = np.empty(h * w, dtype=np.float32)
    flat = rgb.reshape(-1, 3)
    for i in range(0, len(flat), _CHUNK):
        d = np.sqrt(((rgb_to_lab(flat[i:i + _CHUNK].astype(np.float32)) - target) ** 2).sum(1))
        t = np.clip((tolerance + softness - d) / max(softness, 1e-6), 0, 1)
        out[i:i + _CHUNK] = t * t * (3 - 2 * t)   # smoothstep
    return out.reshape(h, w)


def ciede2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 colour difference between Lab colours, shape (..., 3) -> (...).

    The CIE's 2000 formula corrects CIE76's plain Lab distance where it
    disagrees most with what people see: saturated colours, blues, and
    near-greys. Written from Sharma, Wu and Dalal (2005), whose test pairs
    the tests check against.
    """
    L1, a1, b1 = np.moveaxis(np.asarray(lab1, dtype=float), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(lab2, dtype=float), -1, 0)
    c_bar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    g = 0.5 * (1 - np.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    grey = (c1p * c2p) == 0

    dL, dC = L2 - L1, c2p - c1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(grey, 0, dh)
    dH = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))

    L_bar, cp_bar = (L1 + L2) / 2, (c1p + c2p) / 2
    h_sum = h1p + h2p
    h_bar = np.where(np.abs(h1p - h2p) <= 180, h_sum / 2, np.where(h_sum < 360, (h_sum + 360) / 2, (h_sum - 360) / 2))
    h_bar = np.where(grey, h_sum, h_bar)
    t = (1 - 0.17 * np.cos(np.radians(h_bar - 30)) + 0.24 * np.cos(np.radians(2 * h_bar))
         + 0.32 * np.cos(np.radians(3 * h_bar + 6)) - 0.20 * np.cos(np.radians(4 * h_bar - 63)))
    s_l = 1 + 0.015 * (L_bar - 50) ** 2 / np.sqrt(20 + (L_bar - 50) ** 2)
    s_c = 1 + 0.045 * cp_bar
    s_h = 1 + 0.015 * cp_bar * t
    r_t = (-2 * np.sqrt(cp_bar ** 7 / (cp_bar ** 7 + 25.0 ** 7))
           * np.sin(np.radians(60 * np.exp(-(((h_bar - 275) / 25) ** 2)))))
    return np.sqrt((dL / s_l) ** 2 + (dC / s_c) ** 2 + (dH / s_h) ** 2 + r_t * (dC / s_c) * (dH / s_h))


def delta_e(a: np.ndarray, b: np.ndarray, formula: str = "cie76") -> float:
    """Mean perceptual difference between two RGB images.

    ``formula`` is ``"cie76"`` (straight-line distance in Lab, the default),
    ``"ciede2000"`` (closer to human judgement, about ten times slower) or any
    other of ``metrics.FORMULAS`` (``"cie94"``, ``"cie94-textiles"``, ``"cmc"``,
    ``"cmc-1:1"``, ``"cam16-ucs"``; for CIE94 and CMC, ``a`` is the reference).
    """
    from .metrics import FORMULAS, colour_difference

    if formula not in FORMULAS:
        raise InvalidOptionError(f"formula must be one of {', '.join(FORMULAS)}")
    la, lb = rgb_to_lab(a), rgb_to_lab(b)
    if formula == "cie76":
        return float(np.linalg.norm(la - lb, axis=-1).mean())
    if formula == "ciede2000":
        return float(ciede2000(la, lb).mean())
    return float(colour_difference(la, lb, formula).mean())
