"""Tests added for mutants that tools/mutate.py found surviving (see MUTATION.md): each pins down behaviour
that the other tests ran but did not check."""
import numpy as np
import pytest

from palette_thief import posterise, rgb_to_lab
from palette_thief.core import _box, choose_k, kmeans_pp_init
from palette_thief.dither import floyd_steinberg, ordered
from palette_thief.scenes import SCENES


def test_kmeans_pp_picks_every_distinct_point_even_when_they_are_close():
    # Squared distances here sum to well under 1, so only "no distance left at all" may fall back to random picks;
    # with k equal to the number of distinct points, every point must become a centre, once.
    x = np.array([[0.0, 0, 0], [0.1, 0, 0], [0, 0.1, 0], [0, 0, 0.1]])
    for seed in range(20):
        centres = kmeans_pp_init(x, 4, np.random.default_rng(seed))
        assert len({tuple(c) for c in centres}) == 4, seed


def _three_colours_and_a_speck():
    """Three noisy colours (so more distinct colours than choose_k's k_max) and a yellow speck on 0.5% of it."""
    rng = np.random.default_rng(1)
    base = np.array([[0.8, 0.1, 0.1], [0.1, 0.6, 0.2], [0.1, 0.2, 0.8]])
    img = base[rng.integers(3, size=(60, 100))] + rng.normal(0, 0.01, (60, 100, 3))
    img[:1, :30] = [0.95, 0.9, 0.1]
    return np.clip(img, 0, 1)


def test_choose_k_drops_a_speck_below_min_share_after_clustering():
    img = _three_colours_and_a_speck()
    assert choose_k(img) == 3                       # 0.5% is under the default 1%
    assert choose_k(img, min_share=0.002) == 4      # and over 0.2%


def test_choose_k_accepts_the_edge_values_of_its_options():
    img = _three_colours_and_a_speck()
    assert choose_k(img, k_max=1) == 1
    assert choose_k(img, distinct=0) >= 4
    assert choose_k(img, min_share=0) == 4


@pytest.mark.parametrize("shape, r", [((7, 9), 1), ((6, 5, 3), 2), ((4, 4), 5)])
def test_box_is_the_mean_over_the_window_cut_at_the_borders(shape, r):
    a = np.random.default_rng(0).random(shape)
    want = np.empty_like(a)
    for y in range(shape[0]):
        for x in range(shape[1]):
            want[y, x] = a[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].mean((0, 1))
    np.testing.assert_allclose(_box(a, r), want, atol=1e-12)


def test_posterise_dithers_with_the_method_asked_for():
    img = SCENES["sunset"]()[::4, ::4]
    pal = np.array([[0.1, 0.1, 0.3], [0.9, 0.3, 0.2], [0.95, 0.9, 0.6], [0.2, 0.6, 0.3]])
    lab, pal_lab = rgb_to_lab(img), rgb_to_lab(pal)
    np.testing.assert_array_equal(posterise(img, pal, dither="floyd-steinberg"), pal[floyd_steinberg(lab, pal_lab)])
    for method in ("bayer", "blue-noise"):
        np.testing.assert_array_equal(posterise(img, pal, dither=method), pal[ordered(lab, pal_lab, method)])
