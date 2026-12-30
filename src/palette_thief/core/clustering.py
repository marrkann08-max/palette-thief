"""k-means (greedy k-means++ with restarts), choosing k, and palettes."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidOptionError
from .colourspace import _SPACES, _oklab_to_linear, lab_to_rgb, rgb_to_lab, rgb_to_oklab
from .sampling import _distinct, _pooled_sample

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
    from ..wide import encode_srgb, lab_to_wide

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
    from ..plugins import check_clustering_result, clustering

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
        from ..wide import WideImage

        return WideImage(colours[order]), share[order]
    return colours[order], share[order]
