"""Memory guards at 4K and for long animations: run with ``pytest -m perf``.

tracemalloc's peak doesn't depend on the machine, so these limits are tight: about 20% above today's.
The 8K, 1,000-frame and timing cases are in benchmarks/scaling.py, too slow for CI.
"""
import gc
import tracemalloc

import numpy as np
import pytest
from PIL import Image

from palette_thief import palette, posterise, transfer, transfer_animation
from palette_thief.scenes import SCENES

pytestmark = pytest.mark.perf

# Peak traced memory of transfer at 4K, as a multiple of the input picture's own size (float64 RGB). Measured at
# 1.45x (the float64 result alone is 1x, the rest is the shrunk copy, the stretched filter coefficients and one band
# of work); a change that keeps a second full-size array alive would push it past 2.4x.
TRANSFER_4K_RATIO = 1.75
# The same for a picture with alpha, as a multiple of the RGBA input: measured at 1.34x, since the colours are written
# straight into the RGBA result. Joining alpha to a finished RGB result afterwards (1.93x) would fail it.
TRANSFER_RGBA_4K_RATIO = 1.55
# posterise at 4K: measured at 1.09x (the result, and one chunk of work). A full-size index of 8 bytes a pixel (1.33x)
# would fail it.
POSTERISE_4K_RATIO = 1.25


def traced_peak(fn) -> float:
    gc.collect()
    tracemalloc.start()
    try:
        fn()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def scene(name: str, h: int, w: int, seed: int = 0) -> np.ndarray:
    """A demo scene stretched to h x w with per-pixel grain, so it has the texture of a photo."""
    base = SCENES[name]()
    ys = np.arange(h) * base.shape[0] // h
    xs = np.arange(w) * base.shape[1] // w
    img = base[ys][:, xs]
    img += np.random.default_rng(seed).normal(0, 0.02, img.shape)
    return np.clip(img, 0, 1, out=img)


@pytest.fixture(scope="module")
def colours():
    return palette(SCENES["neon"](), 6)


def test_transfer_at_4k_peaks_at_a_small_multiple_of_the_picture(colours):
    img = scene("sunset", 2160, 3840)
    c, sh = colours
    peak = traced_peak(lambda: transfer(img, c, source_shares=sh, threads=1))   # one band at a time; threads: below
    ratio = peak / img.nbytes
    print(f"transfer at 4K: {peak / 2**20:.0f} MiB traced, {ratio:.2f}x the picture")
    assert ratio < TRANSFER_4K_RATIO, f"transfer at 4K peaked at {ratio:.2f}x the picture (limit {TRANSFER_4K_RATIO}x)"


def test_transfer_with_alpha_at_4k_writes_one_result(colours):
    rgb = scene("sunset", 2160, 3840)
    img = np.concatenate([rgb, np.where(np.arange(3840) < 960, 0.0, 1.0)[None, :, None].repeat(2160, 0)], -1)
    del rgb
    c, sh = colours
    peak = traced_peak(lambda: transfer(img, c, source_shares=sh, threads=1))   # one band at a time; threads: below
    ratio = peak / img.nbytes
    print(f"transfer RGBA at 4K: {peak / 2**20:.0f} MiB traced, {ratio:.2f}x the picture")
    assert ratio < TRANSFER_RGBA_4K_RATIO, f"transfer RGBA at 4K peaked at {ratio:.2f}x the picture (limit {TRANSFER_RGBA_4K_RATIO}x)"



# Each thread holds one band of work (about 16 MB) beyond what one thread needs; "auto" uses threads from 4 megapixels.
THREAD_BAND_MIB = 24


def test_each_thread_adds_one_band_of_memory_at_4k(colours):
    img = scene("sunset", 2160, 3840)
    c, sh = colours
    one = traced_peak(lambda: transfer(img, c, source_shares=sh, threads=1))
    four = traced_peak(lambda: transfer(img, c, source_shares=sh, threads=4))
    extra = (four - one) / 2**20
    print(f"transfer at 4K: 4 threads take {extra:.0f} MiB more than one")
    assert extra < 3 * THREAD_BAND_MIB, f"3 more threads took {extra:.0f} MiB more (limit {3 * THREAD_BAND_MIB} MiB)"

def test_posterise_at_4k_keeps_no_full_size_index(colours):
    img = scene("sunset", 2160, 3840)
    peak = traced_peak(lambda: posterise(img, colours[0]))
    ratio = peak / img.nbytes
    print(f"posterise at 4K: {peak / 2**20:.0f} MiB traced, {ratio:.2f}x the picture")
    assert ratio < POSTERISE_4K_RATIO, f"posterise at 4K peaked at {ratio:.2f}x the picture (limit {POSTERISE_4K_RATIO}x)"


def _gif(path, frames: int, h: int = 72, w: int = 128):
    pano = (scene("forest", h, 3 * w, seed=1) * 255).astype(np.uint8)
    rng = np.random.default_rng(2)

    def frame(i):
        x = (i * 3) % (2 * w)
        noise = rng.integers(-3, 4, (h, w, 3))
        return Image.fromarray(np.clip(pano[:, x:x + w].astype(int) + noise, 0, 255).astype(np.uint8))

    frame(0).save(path, save_all=True, append_images=(frame(i) for i in range(1, frames)), duration=40, loop=0)
    return path


@pytest.mark.parametrize("out", ["out.gif", "frames"])
def test_transfer_animation_memory_does_not_grow_with_length(tmp_path, colours, out):
    c, sh = colours
    peaks = {}
    for n in (50, 200):
        src = _gif(tmp_path / f"in-{n}.gif", n)
        peaks[n] = traced_peak(lambda: transfer_animation(src, tmp_path / f"{n}-{out}", c, sh))
    print(f"transfer_animation to {out}: {peaks[50] / 2**20:.2f} MiB at 50 frames, {peaks[200] / 2**20:.2f} MiB at 200")
    assert peaks[200] <= peaks[50] * 1.10, (f"200 frames peaked at {peaks[200] / 2**20:.2f} MiB, "
                                            f"50 frames at {peaks[50] / 2**20:.2f} MiB")
