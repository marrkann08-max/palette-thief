"""Performance regression guards: run with ``pytest -m perf``.

Memory is measured with tracemalloc, which is the same on every machine, so its limits are
tight (about 1.5x today's peak). Time depends on the machine, so its limits are generous and
only catch a step change, such as an accidental per-pixel Python loop or a lost vectorisation.
"""
import time
import tracemalloc

import numpy as np
import pytest

from palette_thief import palette, posterise, transfer
from palette_thief.scenes import SCENES

pytestmark = pytest.mark.perf


@pytest.fixture(scope="module")
def photo():
    """A 1200 x 800 (1-megapixel) picture with grain, built from a demo scene."""
    base = SCENES["sunset"]()
    big = np.kron(base, np.ones((800 // base.shape[0] + 1, 1200 // base.shape[1] + 1, 1)))[:800, :1200]
    return np.clip(big + np.random.default_rng(0).normal(0, 0.02, big.shape), 0, 1)


@pytest.fixture(scope="module")
def colours():
    return palette(SCENES["neon"](), 6)


def measure(fn):
    tracemalloc.start()
    t0 = time.perf_counter()
    fn()
    seconds = time.perf_counter() - t0
    peak = tracemalloc.get_traced_memory()[1] / 2**20
    tracemalloc.stop()
    return seconds, peak


@pytest.mark.parametrize("name, limit_s, limit_mib", [("transfer", 8.0, 100), ("posterise", 4.0, 45), ("palette", 1.0, 8)])
def test_one_megapixel_stays_fast_and_small(photo, colours, name, limit_s, limit_mib):
    c, sh = colours
    run = {"transfer": lambda: transfer(photo, c, source_shares=sh),
           "posterise": lambda: posterise(photo, c),
           "palette": lambda: palette(photo, 6)}[name]
    run()   # warm up imports and caches
    seconds, peak = measure(run)
    print(f"{name}: {seconds:.2f} s, {peak:.0f} MiB")
    assert peak < limit_mib, f"{name} peaked at {peak:.0f} MiB (limit {limit_mib})"
    assert seconds < limit_s, f"{name} took {seconds:.2f} s (limit {limit_s})"
