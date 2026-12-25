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
    "kmeans",
    "kmeans_pp_init",
    "sample_pixels",
    "palette",
    "posterise",
    "transfer",
    "delta_e",
]

# Pixels processed at once in whole-image steps, so big photos don't need gigabytes of memory.
_CHUNK = 1 << 18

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

def _check_image(img: np.ndarray) -> np.ndarray:
    img = np.asarray(img, dtype=float)
    if img.ndim != 3 or img.shape[-1] != 3:
        raise ValueError(f"expected an RGB image of shape (height, width, 3), got {img.shape}")
    return img


def sample_pixels(img: np.ndarray, n: int = 6000, seed: int = 0) -> np.ndarray:
    """Up to ``n`` random pixels of an image, as (n, 3)."""
    px = _check_image(img).reshape(-1, 3)
    rng = np.random.default_rng(seed)
    return px[rng.choice(len(px), min(n, len(px)), replace=False)]


def palette(img: np.ndarray, k: int = 6, space: str = "lab", seed: int = 0, sample: int = 6000):
    """Dominant colours of an image.

    Returns ``(colours, shares)``: ``colours`` is (k, 3) RGB in [0, 1] and ``shares``
    is the fraction of pixels each covers, sorted from most to least common.
    ``space`` is ``"lab"`` (perceptual, the default) or ``"rgb"``.
    """
    if space not in ("lab", "rgb"):
        raise ValueError("space must be 'lab' or 'rgb'")
    px = sample_pixels(img, n=sample, seed=seed)
    x = rgb_to_lab(px) if space == "lab" else px
    centres, labels, _ = kmeans(x, k, seed=seed)
    share = np.bincount(labels, minlength=k) / len(labels)
    colours = lab_to_rgb(centres) if space == "lab" else centres
    order = np.argsort(-share, kind="stable")
    return colours[order], share[order]


def posterise(img: np.ndarray, colours: np.ndarray) -> np.ndarray:
    """Repaint every pixel with its nearest palette colour (measured in Lab)."""
    img = _check_image(img)
    colours = np.asarray(colours, dtype=float)
    pal = rgb_to_lab(colours)
    flat = img.reshape(-1, 3)
    idx = np.empty(len(flat), dtype=np.intp)
    for i in range(0, len(flat), _CHUNK):
        idx[i:i + _CHUNK] = _sq_dists(rgb_to_lab(flat[i:i + _CHUNK]), pal).argmin(1)
    return colours[idx].reshape(img.shape)


def transfer(target: np.ndarray, source_colours: np.ndarray, k: int | None = None, seed: int = 0) -> np.ndarray:
    """Repaint ``target`` with another picture's palette, keeping its shading.

    Cluster the target into the same number of colours, then pair its clusters
    with the source colours by lightness (darkest with darkest, and so on),
    and shift every pixel by its cluster's offset in Lab, so texture and
    shading survive.
    """
    target = _check_image(target)
    source_colours = np.asarray(source_colours, dtype=float)
    k = k or len(source_colours)
    if k != len(source_colours):
        raise ValueError("k must match the number of source colours")
    centres, _, _ = kmeans(rgb_to_lab(sample_pixels(target, seed=seed)), k, seed=seed)
    src = rgb_to_lab(source_colours)
    pairs = dict(zip(np.argsort(centres[:, 0]), np.argsort(src[:, 0])))
    shift = np.array([src[pairs[j]] - centres[j] for j in range(k)])
    flat = target.reshape(-1, 3)
    out = np.empty_like(flat)
    for i in range(0, len(flat), _CHUNK):
        lab = rgb_to_lab(flat[i:i + _CHUNK])
        # A soft blend between nearby clusters avoids hard edges.
        d = _sq_dists(lab, centres)
        w = np.exp(-(d - d.min(1, keepdims=True)) / 60.0)
        w /= w.sum(1, keepdims=True)
        out[i:i + _CHUNK] = lab_to_rgb(lab + w @ shift)
    return out.reshape(target.shape)


def delta_e(a: np.ndarray, b: np.ndarray) -> float:
    """Mean perceptual difference between two RGB images (CIE76 ΔE)."""
    return float(np.linalg.norm(rgb_to_lab(a) - rgb_to_lab(b), axis=-1).mean())
