"""k-means colour palettes, from scratch, in a perceptual colour space.

RGB distances don't match what eyes see: two greens can be far apart in RGB
and look the same, while a small RGB step in the blues is very visible.
CIELAB is built so that equal distances look roughly equally different, so
clustering pixels in Lab gives palettes that look more like the picture.

Every image here is a float array of shape (height, width, 3) with values in [0, 1].
"""
from __future__ import annotations

import numpy as np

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
_WHITE = np.array([0.95047, 1.0, 1.08883])


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB floats in [0, 1], shape (..., 3) -> CIELAB (L in 0..100), same shape."""
    rgb = np.asarray(rgb, dtype=float)
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = c @ _M.T / _WHITE
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def lab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """CIELAB, shape (..., 3) -> sRGB floats clipped to [0, 1]."""
    lab = np.asarray(lab, dtype=float)
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], -1)
    xyz = np.where(f ** 3 > 216 / 24389, f ** 3, (116 * f - 16) / (24389 / 27)) * _WHITE
    c = xyz @ _M_INV.T
    rgb = np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.clip(c, 0, None) ** (1 / 2.4) - 0.055)
    return np.clip(rgb, 0, 1)


# --- OKLab (Ottosson, 2020) ------------------------------------------------------

_OK_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                   [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
_OK_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                   [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
_OK_M1_INV, _OK_M2_INV = np.linalg.inv(_OK_M1), np.linalg.inv(_OK_M2)


def rgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB floats in [0, 1], shape (..., 3) -> OKLab (L in 0..1), a newer perceptual space than CIELAB."""
    rgb = np.asarray(rgb, dtype=float)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return np.cbrt(lin @ _OK_M1.T) @ _OK_M2.T


def oklab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """OKLab, shape (..., 3) -> sRGB floats clipped to [0, 1]."""
    lin = (np.asarray(lab, dtype=float) @ _OK_M2_INV.T) ** 3 @ _OK_M1_INV.T
    rgb = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.clip(lin, 0, None) ** (1 / 2.4) - 0.055)
    return np.clip(rgb, 0, 1)


_SPACES = {"lab": (rgb_to_lab, lab_to_rgb), "oklab": (rgb_to_oklab, oklab_to_rgb), "rgb": (lambda x: x, lambda x: np.clip(x, 0, 1))}


# --- k-means -----------------------------------------------------------------

def _sq_dists(x: np.ndarray, centres: np.ndarray) -> np.ndarray:
    return ((x[:, None, :] - centres[None]) ** 2).sum(-1)


def kmeans_pp_init(x: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """k-means++: each new centre is picked far from the ones already chosen."""
    centres = [x[rng.integers(len(x))]]
    d2 = ((x - centres[0]) ** 2).sum(1)
    for _ in range(1, k):
        total = d2.sum()
        # Fewer distinct points than k: any point is as good as another.
        idx = rng.choice(len(x), p=d2 / total) if total > 0 else rng.integers(len(x))
        centres.append(x[idx])
        d2 = np.minimum(d2, ((x - centres[-1]) ** 2).sum(1))
    return np.array(centres)


def kmeans(x: np.ndarray, k: int, iters: int = 30, seed: int = 0, init: str = "++"):
    """Cluster rows of ``x`` (n, d) into ``k`` groups.

    Returns ``(centres, labels, inertia)``. ``init`` is ``"++"`` (k-means++) or ``"random"``.
    """
    x = np.asarray(x, dtype=float)
    if k < 1:
        raise ValueError("k must be at least 1")
    if k > len(x):
        raise ValueError(f"k={k} is more than the {len(x)} points to cluster")
    if init not in ("++", "random"):
        raise ValueError("init must be '++' or 'random'")
    rng = np.random.default_rng(seed)
    centres = kmeans_pp_init(x, k, rng) if init == "++" else x[rng.choice(len(x), k, replace=False)].copy()
    for _ in range(iters):
        labels = _sq_dists(x, centres).argmin(1)
        new = np.array([x[labels == j].mean(0) if np.any(labels == j) else centres[j] for j in range(k)])
        converged = np.allclose(new, centres, atol=1e-4)
        centres = new
        if converged:
            break
    d = _sq_dists(x, centres)
    labels = d.argmin(1)
    return centres, labels, float(d.min(1).sum())


# --- palettes ----------------------------------------------------------------

def _as_image(img) -> tuple[np.ndarray, np.ndarray | None]:
    """Split an image into float RGB (h, w, 3) and alpha (h, w), or ``None`` if it has no alpha.

    Accepts grey (h, w), grey + alpha (h, w, 2), RGB (h, w, 3) and RGBA (h, w, 4).
    Integer arrays (8- or 16-bit) are scaled to [0, 1]; float arrays must already be in [0, 1].
    """
    arr = np.asarray(img)
    if arr.size == 0:
        raise ValueError("the image is empty")
    if arr.ndim == 2:
        arr = arr[..., None]
    if arr.ndim != 3 or arr.shape[-1] not in (1, 2, 3, 4):
        raise ValueError(f"expected an image of shape (height, width), (height, width, 3) or (height, width, 4), got {arr.shape}")
    if arr.dtype == bool:
        arr = arr.astype(float)
    elif np.issubdtype(arr.dtype, np.integer):
        arr = arr / float(np.iinfo(arr.dtype).max)
    else:
        arr = arr.astype(float, copy=False)   # float64 input is used as it is, not copied
        lo, hi = arr.min(), arr.max()
        if not (np.isfinite(lo) and np.isfinite(hi)):
            raise ValueError("the image contains NaN or infinite values")
        if lo < -1e-6 or hi > 1 + 1e-6:
            raise ValueError("float images must have values in [0, 1]; pass 0-255 images as uint8")
        if lo < 0 or hi > 1:
            arr = np.clip(arr, 0, 1)
    colour = arr[..., :-1] if arr.shape[-1] in (2, 4) else arr
    alpha = arr[..., -1] if arr.shape[-1] in (2, 4) else None
    if colour.shape[-1] == 1:
        colour = np.repeat(colour, 3, -1)
    return colour, alpha


def _with_alpha(rgb: np.ndarray, alpha: np.ndarray | None) -> np.ndarray:
    return rgb if alpha is None else np.concatenate([rgb, alpha[..., None]], -1)


def _check_image(img: np.ndarray) -> np.ndarray:
    return _as_image(img)[0]


def sample_pixels(img: np.ndarray, n: int = 6000, seed: int = 0) -> np.ndarray:
    """Up to ``n`` random pixels of an image, as (n, 3). Mostly transparent pixels (alpha < 0.5) are skipped."""
    rgb, alpha = _as_image(img)
    px = rgb.reshape(-1, 3)
    if alpha is not None:
        px = px[alpha.reshape(-1) >= 0.5]
        if len(px) == 0:
            raise ValueError("the image has no opaque pixels to take colours from")
    rng = np.random.default_rng(seed)
    return px[rng.choice(len(px), min(n, len(px)), replace=False)]


def _distinct(px: np.ndarray):
    """Distinct 8-bit colours among pixels: their mean colours and pixel counts."""
    _, inverse, counts = np.unique(np.round(px * 255).astype(np.int16), axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    means = np.zeros((len(counts), 3))
    np.add.at(means, inverse, px)
    return means / counts[:, None], counts


def palette(img: np.ndarray, k: int = 6, space: str = "lab", seed: int = 0, sample: int = 6000):
    """Dominant colours of an image.

    Returns ``(colours, shares)``: ``colours`` is (k, 3) RGB in [0, 1] and ``shares``
    is the fraction of pixels each covers, sorted from most to least common.
    ``space`` is the colour space to cluster in: ``"lab"`` (CIELAB, the default),
    ``"oklab"`` (Ottosson's OKLab) or ``"rgb"``.

    Mostly transparent pixels are ignored. A picture with ``k`` or fewer distinct
    colours (pixel art, a logo, a tiny image) gets exactly those colours back,
    so the result can have fewer than ``k`` rows.
    """
    if space not in _SPACES:
        raise ValueError(f"space must be one of {', '.join(_SPACES)}")
    if k < 1:
        raise ValueError("k must be at least 1")
    px = sample_pixels(img, n=sample, seed=seed)
    means, counts = _distinct(px)
    if len(counts) <= k:
        colours, share = means, counts / counts.sum()
    else:
        forward, back = _SPACES[space]
        centres, labels, _ = kmeans(forward(px), k, seed=seed)
        share = np.bincount(labels, minlength=k) / len(labels)
        colours = back(centres)
    order = np.argsort(-share, kind="stable")
    return colours[order], share[order]


def posterise(img: np.ndarray, colours: np.ndarray) -> np.ndarray:
    """Repaint every pixel with its nearest palette colour (measured in Lab). Alpha, if any, is kept."""
    rgb, alpha = _as_image(img)
    colours = _check_colours(colours)
    pal = rgb_to_lab(colours)
    flat = rgb.reshape(-1, 3)
    idx = np.empty(len(flat), dtype=np.intp)
    for i in range(0, len(flat), _CHUNK):
        idx[i:i + _CHUNK] = _sq_dists(rgb_to_lab(flat[i:i + _CHUNK]), pal).argmin(1)
    return _with_alpha(colours[idx].reshape(rgb.shape), alpha)


def _check_colours(colours) -> np.ndarray:
    colours = np.asarray(colours, dtype=float)
    if colours.ndim != 2 or colours.shape[1] != 3 or len(colours) == 0:
        raise ValueError(f"expected palette colours of shape (n, 3), got {colours.shape}")
    if not np.isfinite(colours).all() or colours.min() < 0 or colours.max() > 1:
        raise ValueError("palette colours must be RGB floats in [0, 1]")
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
    count = np.outer(np.diff(np.append(ys, h)), np.diff(np.append(xs, w)))
    return total / count.reshape(count.shape + (1,) * (img.ndim - 2))


def _bilinear_rows(a: np.ndarray, h: int, w: int, y0: int, y1: int) -> np.ndarray:
    """Rows ``y0:y1`` of ``a`` (hs, ws, c) stretched to (h, w), sampling at pixel centres."""
    hs, ws = a.shape[:2]

    def axis(n_out, n_in, idx):
        pos = np.clip((idx + 0.5) * n_in / n_out - 0.5, 0, n_in - 1)
        lo = np.floor(pos).astype(int)
        return lo, np.minimum(lo + 1, n_in - 1), pos - lo

    ty0, ty1, fy = axis(h, hs, np.arange(y0, y1))
    tx0, tx1, fx = axis(w, ws, np.arange(w))
    fy, fx = fy[:, None, None], fx[None, :, None]
    top = a[ty0][:, tx0] * (1 - fx) + a[ty0][:, tx1] * fx
    bottom = a[ty1][:, tx0] * (1 - fx) + a[ty1][:, tx1] * fx
    return top * (1 - fy) + bottom * fy


def _blended_shift(lab: np.ndarray, centres: np.ndarray, shift: np.ndarray) -> np.ndarray:
    # A soft blend between nearby clusters avoids hard edges.
    d = _sq_dists(lab, centres)
    w = np.exp(-(d - d.min(1, keepdims=True)) / 60.0)
    w /= w.sum(1, keepdims=True)
    return w @ shift


def transfer(target: np.ndarray, source_colours: np.ndarray, k: int | None = None, seed: int = 0,
             smooth: bool = True, strength: float = 1.0) -> np.ndarray:
    """Repaint ``target`` with another picture's palette, keeping its shading.

    Cluster the target into the same number of colours, then pair its clusters
    with the source colours by lightness (darkest with darkest, and so on),
    and shift every pixel by its cluster's offset in Lab, so texture and
    shading survive.

    Each pixel's shift blends the shifts of its nearest clusters. On a noisy
    pixel that blend flickers, and a high-contrast palette turns the flicker
    into speckle. With ``smooth`` (the default) the shift field goes through a
    guided filter steered by the picture's own lightness, so shifts change at
    the picture's edges but not on its grain. The filter runs on a copy at
    most about 512 pixels across and is scaled back up (He and Sun's fast
    guided filter, 2015), so memory stays small for large photos.

    ``strength`` scales every shift: 0 leaves the picture as it is, 1 moves each
    cluster all the way to its palette colour. Values between trade colour
    fidelity for the picture's own look (see benchmarks/photos.md).
    """
    if not 0 <= strength <= 1:
        raise ValueError("strength must be between 0 (unchanged) and 1 (full transfer)")
    sample = sample_pixels(target, seed=seed)
    target, alpha = _as_image(target)
    source_colours = _check_colours(source_colours)
    k = k or len(source_colours)
    if k != len(source_colours):
        raise ValueError("k must match the number of source colours")
    # A target with fewer distinct colours than the palette gets fewer clusters,
    # each paired with the palette colour at the same rank of lightness.
    kt = min(k, len(_distinct(sample)[1]))
    centres, _, _ = kmeans(rgb_to_lab(sample), kt, seed=seed)
    src = rgb_to_lab(source_colours)
    t_order, s_order = np.argsort(centres[:, 0]), np.argsort(src[:, 0])
    if kt == 1:
        shift = src[:1] - centres   # a one-colour target takes the palette's most common colour
    else:
        ranks = np.round(np.arange(kt) * (k - 1) / (kt - 1)).astype(int)
        shift = np.empty((kt, 3))
        shift[t_order] = src[s_order[ranks]] - centres[t_order]
    shift = shift * strength
    h, w = target.shape[:2]
    out = np.empty_like(target)

    if not smooth or min(h, w) < 8:
        flat, res = target.reshape(-1, 3), out.reshape(-1, 3)
        for i in range(0, len(flat), _CHUNK):
            lab = rgb_to_lab(flat[i:i + _CHUNK])
            res[i:i + _CHUNK] = lab_to_rgb(lab + _blended_shift(lab, centres, shift))
        return _with_alpha(out, alpha)

    s = max(1, -(-max(h, w) // _GUIDE_SIDE))
    small = rgb_to_lab(_shrink(target, s))
    hs, ws = small.shape[:2]
    offset = _blended_shift(small.reshape(-1, 3), centres, shift).reshape(hs, ws, 3)
    a, b = _guided_coeffs(small[..., 0] / 100, offset, max(2, round(min(hs, ws) / 100)), _GUIDE_EPS)
    band = max(1, _CHUNK // w)
    for y in range(0, h, band):
        y1 = min(h, y + band)
        lab = rgb_to_lab(target[y:y1])
        res = _bilinear_rows(a, h, w, y, y1) * (lab[..., :1] / 100) + _bilinear_rows(b, h, w, y, y1)
        out[y:y1] = lab_to_rgb(lab + res)
    return _with_alpha(out, alpha)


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

    ``formula`` is ``"cie76"`` (straight-line distance in Lab, the default) or
    ``"ciede2000"`` (closer to human judgement, about ten times slower).
    """
    if formula not in ("cie76", "ciede2000"):
        raise ValueError("formula must be 'cie76' or 'ciede2000'")
    la, lb = rgb_to_lab(a), rgb_to_lab(b)
    if formula == "cie76":
        return float(np.linalg.norm(la - lb, axis=-1).mean())
    return float(ciede2000(la, lb).mean())
