"""Independent verification: each algorithm against an established implementation written by someone else.

    pip install -e . --group verify      # colour-science, scikit-image, POT, SciPy, scikit-learn

Skipped when those libraries are missing (they are large, and none is needed to use the package); CI runs them
in their own job. The tolerances are stated per test and are not loosened to make a test pass: where two correct
implementations legitimately differ (a matrix rounded differently, k-means finding another local optimum), the
reason is given and the tolerance is set from it.
"""
from __future__ import annotations

import warnings

import numpy as np
import pytest

from palette_thief import ciede2000, kmeans, relative_luminance, rgb_to_lab, rgb_to_oklab, transport_plan
from palette_thief.core import _box, lab_to_rgb

rng = np.random.default_rng(2000)
RGB = np.concatenate([rng.random((2000, 3)), np.eye(3), 1 - np.eye(3), [[0, 0, 0], [1, 1, 1], [0.5, 0.5, 0.5]]])


def _colour():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pytest.importorskip("colour")


# ---------- colour conversions ----------

def test_lab_matches_colour_science():
    colour = _colour()
    from palette_thief.core import _M, _WHITE

    # Two conventions differ between correct implementations: colour-science builds the sRGB matrix from the
    # primaries and takes D65 from its chromaticity, while Palette Thief (like scikit-image) uses the matrix as
    # IEC 61966-2-1 publishes it, rounded to 7 places, and that matrix's white. Together they move Lab by up to
    # 0.02. So the formula is checked exactly, with Palette Thief's matrix and white given to colour-science ...
    xyz = colour.cctf_decoding(RGB, function="sRGB") @ _M.T
    np.testing.assert_allclose(rgb_to_lab(RGB), colour.XYZ_to_Lab(xyz, colour.XYZ_to_xy(_WHITE)), atol=1e-9)
    # ... and the matrix is checked against colour-science's. Palette Thief's is Lindbloom's, derived from the D65
    # white rounded to 4 digits as IEC 61966-2-1 gives it; colour-science's comes from the full chromaticity. They
    # agree to 2e-4 (one entry; the rest closer), which is the 0.02 in Lab above.
    np.testing.assert_allclose(_M, colour.RGB_COLOURSPACES["sRGB"].matrix_RGB_to_XYZ, atol=2.5e-4)


def test_lab_matches_scikit_image():
    skc = pytest.importorskip("skimage.color")
    np.testing.assert_allclose(rgb_to_lab(RGB), skc.rgb2lab(RGB[None])[0], atol=5e-3)
    lab = rgb_to_lab(RGB)
    np.testing.assert_allclose(lab_to_rgb(lab), np.clip(skc.lab2rgb(lab[None])[0], 0, 1), atol=1e-4)


def test_oklab_matches_colour_science():
    colour = _colour()
    want = colour.XYZ_to_Oklab(colour.sRGB_to_XYZ(RGB))
    # Ottosson's published matrices are for linear sRGB; colour-science goes through XYZ, which differs only by rounding.
    np.testing.assert_allclose(rgb_to_oklab(RGB), want, atol=2e-4)


def test_relative_luminance_matches_colour_science():
    colour = _colour()
    got = np.array([relative_luminance(c) for c in RGB[:300]])
    np.testing.assert_allclose(got, colour.sRGB_to_XYZ(RGB[:300])[:, 1], atol=1e-4)


# ---------- CIEDE2000 ----------

def _hue_pairs(n=3000):
    """Lab pairs covering every hue relation, including pairs more than 180 degrees apart (the formula's wrap-arounds)
    and pairs whose mean hue is near 275 degrees (where its rotation term matters most)."""
    r = np.random.default_rng(1)
    h1, h2 = r.uniform(0, 360, n), r.uniform(0, 360, n)
    h2[: n // 4] = (h1[: n // 4] + r.uniform(181, 359, n // 4)) % 360          # more than 180 apart
    h1[n // 4: n // 2], h2[n // 4: n // 2] = r.uniform(0, 30, n // 4), r.uniform(190, 215, n // 4)  # mean hue near 285
    c1, c2 = r.uniform(0, 100, n), r.uniform(0, 100, n)
    c1[:50] = 0   # greys
    lab1 = np.stack([r.uniform(0, 100, n), c1 * np.cos(np.radians(h1)), c1 * np.sin(np.radians(h1))], -1)
    lab2 = np.stack([r.uniform(0, 100, n), c2 * np.cos(np.radians(h2)), c2 * np.sin(np.radians(h2))], -1)
    return lab1, lab2


def test_ciede2000_matches_colour_science_on_every_hue_relation():
    colour = _colour()
    lab1, lab2 = _hue_pairs()
    np.testing.assert_allclose(ciede2000(lab1, lab2), colour.delta_E(lab1, lab2, method="CIE 2000"), atol=1e-9)


def test_ciede2000_matches_scikit_image():
    skc = pytest.importorskip("skimage.color")
    lab1, lab2 = _hue_pairs()
    np.testing.assert_allclose(ciede2000(lab1, lab2), skc.deltaE_ciede2000(lab1, lab2), atol=1e-6)


# ---------- optimal transport ----------

def _problems(count=60):
    r = np.random.default_rng(7)
    for i in range(count):
        n, m = int(r.integers(1, 25)), int(r.integers(1, 25))
        a, b = r.random(n) + 1e-3, r.random(m) + 1e-3
        cost = r.random((n, m)) * 100 if i % 3 else r.integers(0, 4, (n, m)).astype(float)   # ties: many optimal plans
        yield a / a.sum(), b / b.sum(), cost


def test_transport_cost_matches_pot_network_simplex():
    ot = pytest.importorskip("ot")
    for a, b, cost in _problems():
        mine = transport_plan(a, b, cost)
        want = ot.emd(a, b, cost)
        # Optimal plans need not be unique (ties), but the optimal cost is.
        assert (mine * cost).sum() == pytest.approx((want * cost).sum(), abs=1e-9)
        np.testing.assert_allclose(mine.sum(1), a, atol=1e-12)
        np.testing.assert_allclose(mine.sum(0), b, atol=1e-12)


def test_transport_cost_matches_a_linear_programme():
    linprog = pytest.importorskip("scipy.optimize").linprog
    for a, b, cost in list(_problems(25)):
        n, m = cost.shape
        rows = np.kron(np.eye(n), np.ones(m))
        cols = np.kron(np.ones(n), np.eye(m))
        res = linprog(cost.ravel(), A_eq=np.vstack([rows, cols]), b_eq=np.concatenate([a, b]), bounds=(0, None), method="highs")
        assert res.status == 0
        assert (transport_plan(a, b, cost) * cost).sum() == pytest.approx(res.fun, abs=1e-8)


# ---------- clustering ----------

def test_kmeans_objective_is_as_good_as_scikit_learns():
    km = pytest.importorskip("sklearn.cluster").KMeans
    r = np.random.default_rng(3)
    worse = []
    for trial in range(12):
        centres = r.random((6, 3)) * [100, 160, 160] - [0, 80, 80]
        x = np.concatenate([c + r.normal(0, r.uniform(2, 15), (400, 3)) for c in centres])
        mine, labels, _ = kmeans(x, 6, seed=trial, restarts="auto")   # as palette() and transfer() run it
        inertia = ((x - mine[labels]) ** 2).sum()
        best = km(6, n_init=10, random_state=trial).fit(x).inertia_
        worse.append(inertia / best - 1)
    # Adaptive restarts against scikit-learn's best of ten runs: within 5% on every trial, and as good on the median.
    # (A single run, either library's, lands 18% to 81% worse on some of these trials: a poor local optimum.)
    assert max(worse) < 0.05, worse
    assert np.median(worse) < 0.005, worse


# ---------- filtering ----------

def test_box_mean_matches_scipy():
    nd = pytest.importorskip("scipy.ndimage")
    a = np.random.default_rng(4).random((23, 31, 3))
    for r in (1, 2, 5):
        size = (2 * r + 1, 2 * r + 1, 1)
        # A mean over the part of the window inside the picture: windowed sums of the picture over those of ones.
        want = nd.uniform_filter(a, size, mode="constant") / nd.uniform_filter(np.ones_like(a), size, mode="constant")
        np.testing.assert_allclose(_box(a, r), want, atol=1e-12)


def test_sinkhorn_matches_pot():
    ot = pytest.importorskip("ot")
    for a, b, cost in list(_problems(20)):
        reg = 0.05
        mine = transport_plan(a, b, cost, method="sinkhorn", reg=reg)
        # POT's log-domain Sinkhorn with the same absolute regularisation, iterated to convergence. Palette Thief's
        # last step rounds to exact marginals, which moves the plan by about the stopping tolerance.
        want = ot.sinkhorn(a, b, cost, reg * cost.mean(), method="sinkhorn_log", numItermax=100000, stopThr=1e-12)
        np.testing.assert_allclose(mine, want, atol=1e-6)


def test_unbalanced_sinkhorn_matches_pot():
    ot = pytest.importorskip("ot")
    for a, b, cost in list(_problems(20)):
        for reg, reg_m in ((0.05, 1.0), (0.05, 0.1), (0.1, 10.0)):
            mine = transport_plan(a, b, cost, method="unbalanced", reg=reg, reg_m=reg_m)
            # POT's scaling algorithm with KL to a b^T as the entropic term (reg_type="kl", its default), the same
            # absolute eps and rho, iterated to convergence. Both solve the same strictly convex problem, so the
            # plans agree to the stopping tolerances (measured: 2e-11).
            want = ot.unbalanced.sinkhorn_unbalanced(a, b, cost, reg * cost.mean(), reg_m * cost.mean(), reg_type="kl",
                                                     method="sinkhorn", numItermax=100000, stopThr=1e-13)
            np.testing.assert_allclose(mine, want, atol=1e-9)


def test_partial_transport_matches_pot():
    ot = pytest.importorskip("ot")
    for a, b, cost in list(_problems(30)):
        for mass in (0.1, 0.5, 0.9):
            mine = transport_plan(a, b, cost, method="partial", mass=mass)
            want = ot.partial.partial_wasserstein(a, b, cost, m=mass)
            # Optimal partial plans need not be unique (ties in the integer costs), but the optimal cost is.
            assert (mine * cost).sum() == pytest.approx((want * cost).sum(), abs=1e-9)
            assert mine.sum() == pytest.approx(mass, abs=1e-12)


# ---------- colour-vision deficiency ----------

_MACHADO_NAMES = {"protan": "Protanomaly", "deutan": "Deuteranomaly", "tritan": "Tritanomaly"}


def test_cvd_matrices_match_colour_science():
    colour = _colour()
    from palette_thief.vision import cvd_matrix

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")   # colour-science warns that its tritanomaly model is an approximation
        for kind, name in _MACHADO_NAMES.items():
            for severity in np.round(np.arange(0, 1.01, 0.1), 1):
                # The published severities: the same tabulated matrices (Machado et al. 2009), exactly.
                np.testing.assert_allclose(cvd_matrix(kind, severity), colour.blindness.matrix_cvd_Machado2009(name, severity),
                                           atol=1e-12)
            for lo in np.round(np.arange(0, 0.91, 0.1), 1):
                # Between them, linear interpolation of the two neighbours. colour-science's own matrix_cvd_Machado2009
                # picks the segment above the severity (np.searchsorted gives the first sample >= it) and extrapolates
                # it backwards, which differs by up to 0.02 mid-segment, so the neighbours are taken from it instead.
                a = colour.blindness.matrix_cvd_Machado2009(name, lo)
                b = colour.blindness.matrix_cvd_Machado2009(name, round(lo + 0.1, 1))
                for t in (0.25, 0.5, 0.8):
                    np.testing.assert_allclose(cvd_matrix(kind, lo + 0.1 * t), a + t * (b - a), atol=1e-12)


def test_cvd_simulation_matches_colour_science():
    colour = _colour()
    from palette_thief import simulate_cvd

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for kind, name in _MACHADO_NAMES.items():
            m = colour.blindness.matrix_cvd_Machado2009(name, 1.0)
            lin = colour.cctf_decoding(RGB, function="sRGB") @ m.T
            want = np.clip(colour.cctf_encoding(np.clip(lin, 0, None), function="sRGB"), 0, 1)
            np.testing.assert_allclose(simulate_cvd(RGB, kind, 1.0), want, atol=1e-12)


# ---------- colour differences ----------

LAB_A, LAB_B = rgb_to_lab(RGB), rgb_to_lab(RGB[::-1])
LAB_B[:300] = LAB_A[:300] + np.random.default_rng(7).normal(0, 0.7, (300, 3))   # small differences too


def test_cie94_and_cmc_match_colour_science():
    colour = _colour()
    from palette_thief import colour_difference

    d = colour.difference
    for formula, want in [("cie94", d.delta_E_CIE1994(LAB_A, LAB_B)),
                          ("cie94-textiles", d.delta_E_CIE1994(LAB_A, LAB_B, textiles=True)),
                          ("cmc", d.delta_E_CMC(LAB_A, LAB_B, l=2, c=1)),
                          ("cmc-1:1", d.delta_E_CMC(LAB_A, LAB_B, l=1, c=1)),
                          ("ciede2000", d.delta_E_CIE2000(LAB_A, LAB_B)),
                          ("cie76", d.delta_E_CIE1976(LAB_A, LAB_B))]:
        np.testing.assert_allclose(colour_difference(LAB_A, LAB_B, formula), want, atol=1e-9, err_msg=formula)


def test_cam16_ucs_matches_colour_science():
    colour = _colour()
    from palette_thief import colour_difference, lab_to_cam16_ucs
    from palette_thief.core import _M, _WHITE, _lab_to_linear

    # colour-science's default viewing conditions for sRGB (L_A = 64 / pi * 0.2, Y_b = 20, average surround), with
    # the adopted white given as Palette Thief's sRGB white (colour-science's default is D65 from its chromaticity,
    # which differs by 2e-4 in XYZ; see test_lab_matches_colour_science).
    def ucs(lab):
        return colour.XYZ_to_CAM16UCS(_lab_to_linear(lab) @ _M.T, XYZ_w=_WHITE)

    np.testing.assert_allclose(lab_to_cam16_ucs(LAB_A), ucs(LAB_A), atol=1e-9)
    want = colour.difference.delta_E_CAM16UCS(ucs(LAB_A), ucs(LAB_B))
    np.testing.assert_allclose(colour_difference(LAB_A, LAB_B, "cam16-ucs"), want, atol=1e-9)
    # with colour-science's own default white the space moves by only about 0.01
    np.testing.assert_allclose(lab_to_cam16_ucs(LAB_A), colour.XYZ_to_CAM16UCS(_lab_to_linear(LAB_A) @ _M.T), atol=0.02)


def test_sliced_wasserstein_matches_pot():
    ot = pytest.importorskip("ot")
    from palette_thief import sliced_wasserstein
    from palette_thief.core import sample_pixels

    g = np.random.default_rng(11)
    a, b = g.random((40, 50, 3)), g.random((30, 20, 3)) ** 2   # different sizes and distributions
    theta = g.standard_normal((32, 3))
    theta /= np.linalg.norm(theta, axis=1, keepdims=True)
    mine = sliced_wasserstein(a, b, projections=theta, sample=10 ** 6)
    xa, xb = rgb_to_lab(sample_pixels(a, 10 ** 6)), rgb_to_lab(sample_pixels(b, 10 ** 6))
    want = ot.sliced_wasserstein_distance(xa, xb, projections=theta.T, p=2)
    assert mine == pytest.approx(float(want), rel=1e-9)


# ---------- chromatic adaptation ----------

def test_adaptation_matrices_match_colour_science():
    colour = _colour()
    from palette_thief.icc import _D50, _D65, adaptation_matrix

    whites = [(_D50, _D65), (_D65, _D50), (np.array([1.0985, 1.0, 0.35585]), _D65), (np.array([1.0, 1.0, 1.0]), _D50)]   # A, E
    for ours, theirs in [("bradford", "Bradford"), ("cat02", "CAT02"), ("cat16", "CAT16"), ("von kries", "Von Kries")]:
        for src, dst in whites:
            want = colour.adaptation.matrix_chromatic_adaptation_VonKries(src, dst, transform=theirs)
            np.testing.assert_allclose(adaptation_matrix(src, dst, ours), want, atol=1e-12, err_msg=ours)


# ---------- chromaticity diagram ----------

def test_cmfs_table_matches_colour_science():
    colour = _colour()
    from palette_thief.gamutplot import CMFS_1931, WAVELENGTHS, spectral_locus

    cmfs = colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"]
    want = np.array([cmfs[float(w)] for w in WAVELENGTHS])
    # The table is CIE 015's, to its own significant digits (6 at most), so it agrees to within the rounding.
    np.testing.assert_allclose(CMFS_1931, want, rtol=1e-5, atol=1e-9)
    np.testing.assert_allclose(spectral_locus(), colour.XYZ_to_xy(want), atol=1e-6)
