"""The photo benchmark's paired statistics and its Chang et al. (2015) baseline."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "benchmarks"))

import paired_stats as st  # noqa: E402


def test_holm_matches_hand_computed_values():
    assert st.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert st.holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])


def test_rank_biserial_and_orientation():
    assert st.rank_biserial(np.array([1, 2, -3, 4, 5.0])) == pytest.approx(0.6)
    ours, other = np.array([1.0, 2.0, 3.0]), np.array([2.0, 3.0, 5.0])
    assert (st.oriented(ours, other, "lower") > 0).all()    # ours lower: better
    assert (st.oriented(ours, other, "higher") < 0).all()   # ours lower: worse


def test_compare_counts_and_signs():
    rng = np.random.default_rng(0)
    other = rng.normal(5, 1, 200)
    ours = other - 0.5 + rng.normal(0, 0.3, 200)          # clearly lower, so better on a lower-is-better score
    c = st.compare(ours, other, "lower", tie=0.05)
    assert c["wins"] + c["ties"] + c["losses"] == 200
    assert c["median"] > 0 and c["r"] > 0.8 and c["dz"] > 1 and c["p"] < 1e-10
    assert c["ci"][0] < c["median"] < c["ci"][1]
    same = st.compare(ours, ours, "lower", tie=0.0)
    assert same["p"] == 1.0 and same["ties"] == 200


def test_chang2015_keeps_shape_and_range_and_identity():
    from chang2015 import chang_palette, recolour

    rng = np.random.default_rng(1)
    img = np.clip(rng.random((24, 32, 3)) * 0.6 + np.linspace(0, 0.4, 32)[None, :, None], 0, 1)
    pal = chang_palette(img, 4)
    assert pal.shape == (4, 3) and (np.diff(pal[:, 0]) >= 0).all()
    same = recolour(img, pal, pal)                          # an unedited palette leaves the photo (nearly) as it is
    assert same.shape == img.shape and np.abs(same - img).max() < 0.03
    moved = recolour(img, pal, pal + np.array([0, 15, -10]))
    assert moved.min() >= 0 and moved.max() <= 1 and np.abs(moved - img).mean() > 0.01
