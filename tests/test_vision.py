"""Colour-vision deficiency simulation (Machado, Oliveira and Fernandes 2009) and palette checks."""
from __future__ import annotations

import numpy as np
import pytest

from palette_thief import CvdPair, WideImage, ciede2000, cvd_confusions, cvd_matrix, rgb_to_lab, simulate_cvd
from palette_thief.vision import CVD_TYPES

RED, GREEN, BLUE, YELLOW = [0.85, 0.1, 0.1], [0.1, 0.6, 0.1], [0.1, 0.2, 0.9], [0.95, 0.85, 0.1]


@pytest.mark.parametrize("kind", CVD_TYPES)
def test_severity_zero_is_normal_vision(kind):
    assert np.allclose(cvd_matrix(kind, 0), np.eye(3), atol=1e-12)
    img = np.random.default_rng(0).random((6, 7, 3))
    assert np.allclose(simulate_cvd(img, kind, 0), img, atol=1e-12)


@pytest.mark.parametrize("kind", CVD_TYPES)
@pytest.mark.parametrize("severity", [0.0, 0.35, 0.5, 1.0])
def test_greys_are_unchanged(kind, severity):
    # every row of every matrix sums to 1 (to the table's 6 decimals): greys, black and white stay as they are
    assert np.allclose(cvd_matrix(kind, severity).sum(1), 1, atol=2e-6)
    greys = np.linspace(0, 1, 11)[:, None].repeat(3, 1)
    assert np.allclose(simulate_cvd(greys, kind, severity), greys, atol=1e-5)


def test_interpolates_between_published_severities():
    for kind in CVD_TYPES:
        a, b = cvd_matrix(kind, 0.3), cvd_matrix(kind, 0.4)
        assert np.allclose(cvd_matrix(kind, 0.35), (a + b) / 2, atol=1e-12)
        assert np.allclose(cvd_matrix(kind, 0.325), 0.75 * a + 0.25 * b, atol=1e-12)
    # the published value for deuteranopia (Machado et al., 2009, severity 1.0), first row
    assert np.allclose(cvd_matrix("deutan", 1)[0], [0.367322, 0.860646, -0.227968])
    assert np.allclose(cvd_matrix("deuteranopia"), cvd_matrix("deutan", 1.0))
    assert np.allclose(cvd_matrix("Protanomaly", 0.6), cvd_matrix("protan", 0.6))


def test_bad_kind_or_severity():
    with pytest.raises(ValueError, match="unknown colour-vision"):
        cvd_matrix("achromat")
    for s in (-0.1, 1.01, float("nan")):
        with pytest.raises(ValueError, match="severity"):
            cvd_matrix("protan", s)


def test_red_and_green_converge_for_red_green_deficiencies():
    lab = rgb_to_lab(np.array([RED, GREEN]))
    normal = float(ciede2000(lab[0], lab[1]))
    gaps = []
    for severity in (0.0, 0.25, 0.5, 0.75, 1.0):
        sim = rgb_to_lab(simulate_cvd(np.array([RED, GREEN]), "deutan", severity))
        gaps.append(float(ciede2000(sim[0], sim[1])))
    assert gaps[0] == pytest.approx(normal)
    assert all(b < a for a, b in zip(gaps, gaps[1:]))   # more severe, harder to tell apart
    # blue and yellow stay far apart for a deuteranope: their difference is mostly on the blue-yellow axis
    sim = rgb_to_lab(simulate_cvd(np.array([BLUE, YELLOW]), "deutan"))
    assert ciede2000(sim[0], sim[1]) > 40


def test_pictures_keep_alpha_shape_and_type():
    rng = np.random.default_rng(1)
    rgba = rng.random((5, 4, 4))
    out = simulate_cvd(rgba, "protan")
    assert out.shape == rgba.shape and np.array_equal(out[..., 3], rgba[..., 3])
    assert out.min() >= 0 and out.max() <= 1
    u8 = (rng.random((3, 3, 3)) * 255).astype(np.uint8)
    assert np.allclose(simulate_cvd(u8, "tritan"), simulate_cvd(u8 / 255, "tritan"))
    grey = rng.random((4, 4))
    assert simulate_cvd(grey, "deutan").shape == (4, 4, 3)
    wide = WideImage(np.array([[[1.2, -0.1, 0.0], [0.5, 0.5, 0.5]]]))
    w = simulate_cvd(wide, "deutan")
    assert isinstance(w, WideImage) and w.shape == wide.shape
    # a palette, shape (n, 3)
    assert simulate_cvd(np.array([RED, GREEN]), "deutan").shape == (2, 3)


def test_confusions_find_red_green_pairs():
    pal = np.array([RED, GREEN, BLUE, YELLOW])
    found = cvd_confusions(pal)
    assert set(found) == set(CVD_TYPES)
    pairs = {(p.i, p.j) for p in found["deutan"]}
    assert (0, 1) in pairs                     # red and green
    assert (2, 3) not in pairs                 # blue and yellow
    for ps in found.values():
        for p in ps:
            assert isinstance(p, CvdPair) and p.i < p.j
            assert p.normal >= 10 > p.simulated
        assert [p.simulated for p in ps] == sorted(p.simulated for p in ps)
    # one kind, as a string; a severity of 0 confuses nothing
    assert list(cvd_confusions(pal, kinds="protan")) == ["protan"]
    assert cvd_confusions(pal, severity=0) == {k: [] for k in CVD_TYPES}


def test_confusions_skip_pairs_close_for_everyone():
    pal = np.array([[0.5, 0.5, 0.5], [0.52, 0.5, 0.5], RED, GREEN])
    found = cvd_confusions(pal, kinds=["deutan"])["deutan"]
    assert (0, 1) not in {(p.i, p.j) for p in found}
    # a tiny threshold: nothing becomes that close
    assert cvd_confusions(pal, threshold=0.01)["deutan"] == []
    with pytest.raises(ValueError):
        cvd_confusions(pal, threshold=0)
    with pytest.raises(ValueError):
        cvd_confusions(np.zeros((0, 3)))
