"""Tests added for mutants that tools/mutate.py found surviving (see MUTATION.md): each pins down behaviour
that the other tests ran but did not check."""
import numpy as np

from palette_thief.core import kmeans_pp_init


def test_kmeans_pp_picks_every_distinct_point_even_when_they_are_close():
    # Squared distances here sum to well under 1, so only "no distance left at all" may fall back to random picks;
    # with k equal to the number of distinct points, every point must become a centre, once.
    x = np.array([[0.0, 0, 0], [0.1, 0, 0], [0, 0.1, 0], [0, 0, 0.1]])
    for seed in range(20):
        centres = kmeans_pp_init(x, 4, np.random.default_rng(seed))
        assert len({tuple(c) for c in centres}) == 4, seed
