"""Working through big pictures in bands: result buffers, pixel ranges and threads."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..errors import InvalidOptionError

# threads=None: one thread per CPU, up to this many (more gain little: the bands then wait on memory).
_THREADS_MAX = 8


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


def _index_type(n: int) -> type:
    """The smallest integer type that holds indices into ``n`` colours."""
    return np.uint8 if n <= 256 else np.int16 if n <= 1 << 15 else np.intp


# "auto" uses threads only from this many pixels. Below it a picture takes well under a second on one thread, and
# each extra thread's band of work would double the peak memory; at 12 megapixels threads make transfer 2.4 times
# and posterise 4 times faster for a quarter more memory (16 CPUs).
_AUTO_THREADS_PIXELS = 4_000_000


def _check_threads(threads, pixels: int) -> int:
    """How many threads to repaint ``pixels`` pixels on: a whole number, None (one per CPU, up to 8) or "auto"."""
    if isinstance(threads, str) and threads == "auto":
        threads = 1 if pixels < _AUTO_THREADS_PIXELS else None
    if threads is None:
        return min(_THREADS_MAX, os.cpu_count() or 1)
    if isinstance(threads, bool) or not isinstance(threads, (int, np.integer)) or threads < 1:
        raise InvalidOptionError("threads must be a whole number of at least 1, None for one per CPU (up to 8), "
                                 "or 'auto' (the default: threads only from 4 megapixels)")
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
