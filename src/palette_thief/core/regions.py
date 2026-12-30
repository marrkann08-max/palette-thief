"""Connected regions of each colour in small copies of pictures, for spatial transfer."""
from __future__ import annotations

import numpy as np

from .clustering import _sq_dists
from .sampling import _positions

_REGION_SAME = 10.0        # colours this close (CIELAB distance) make one area when finding regions
_REGION_MIN = 0.01         # a region smaller than this share of its picture joins the nearest larger one
_REGION_MAX = 48           # and at most this many regions are kept, however many pictures there are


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
