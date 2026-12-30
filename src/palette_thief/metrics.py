"""Colour-difference formulas, and measures of how far one picture is from another.

Colour differences take CIELAB colours (D65, as ``rgb_to_lab`` gives them), shape (..., 3), and give
one number per pair, shape (...). ``colour_difference(lab1, lab2, formula)`` chooses among:

``"cie76"``
    Euclidean distance in CIELAB (CIE 1976): ΔE*ab = sqrt(ΔL*² + Δa*² + Δb*²).

``"cie94"``, ``"cie94-textiles"``
    CIE 116-1995 (CIE94), with the first colour as the reference:

        ΔE*94 = sqrt((ΔL* / (k_L S_L))² + (ΔC*ab / (k_C S_C))² + (ΔH*ab / (k_H S_H))²)
        S_L = 1,  S_C = 1 + K_1 C*_1,  S_H = 1 + K_2 C*_1,  ΔH*ab² = Δa*² + Δb*² - ΔC*ab²

    graphic arts: k_L = 1, K_1 = 0.045, K_2 = 0.015; textiles: k_L = 2, K_1 = 0.048, K_2 = 0.014;
    k_C = k_H = 1.

``"ciede2000"``
    CIE 142-2001 (CIEDE2000), Sharma, Wu and Dalal's implementation notes (2005): ``ciede2000``.

``"cmc"`` (l:c = 2:1, for acceptability), ``"cmc-1:1"`` (for perceptibility)
    The Colour Measurement Committee of the Society of Dyers and Colourists' formula (Clarke, McDonald
    and Rigg, 1984; BS 6923, ISO 105-J03), with the first colour as the reference:

        ΔE_CMC = sqrt((ΔL* / (l S_L))² + (ΔC*ab / (c S_C))² + (ΔH*ab / S_H)²)
        S_L = 0.511 if L*_1 < 16, else 0.040975 L*_1 / (1 + 0.01765 L*_1)
        S_C = 0.0638 C*_1 / (1 + 0.0131 C*_1) + 0.638
        S_H = S_C (F T + 1 - F),  F = sqrt(C*_1⁴ / (C*_1⁴ + 1900))
        T = 0.56 + |0.2 cos(h_1 + 168°)| if 164° <= h_1 <= 345°, else 0.36 + |0.4 cos(h_1 + 35°)|

``"cam16-ucs"``
    Euclidean distance in CAM16-UCS (Li et al., "Comprehensive color solutions: CAM16, CAT16, and
    CAM16-UCS", Color Research & Application 42(6), 2017; the uniform space of Luo, Cui and Li, 2006):

        J' = 1.7 J / (1 + 0.007 J),  M' = ln(1 + 0.0228 M) / 0.0228,  a' = M' cos h,  b' = M' sin h
        ΔE' = sqrt(ΔJ'² + Δa'² + Δb'²)

    See ``lab_to_cam16_ucs`` for the CAM16 model and its viewing conditions.

CIE94 and CMC are not symmetric: they measure the second colour's difference from the first.

The picture measures, for benchmarks: ``sliced_wasserstein`` (how far apart two pictures' colour
distributions are, whatever their layout), ``picture_difference`` (pixel-by-pixel colour difference:
mean, 95th percentile, maximum), ``gamut_clipping`` (how much of a CIELAB picture sRGB or Display P3 can't
show) and ``quantisation_error`` (how much a picture changes when posterised to a palette).
"""
from __future__ import annotations

import numpy as np

from .core import _M, _WHITE, _as_image, _check_colours, _lab_to_linear, ciede2000, posterise, rgb_to_lab, sample_pixels
from .errors import InvalidImageError, InvalidOptionError, InvalidPaletteError
from .wide import SRGB_TO_P3

__all__ = ["FORMULAS", "colour_difference", "lab_to_cam16_ucs", "sliced_wasserstein", "picture_difference", "gamut_clipping",
           "quantisation_error"]

FORMULAS = ("cie76", "cie94", "cie94-textiles", "ciede2000", "cmc", "cmc-1:1", "cam16-ucs")


def _split(lab) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lab = np.asarray(lab, dtype=float)
    if lab.shape[-1:] != (3,):
        raise InvalidPaletteError(f"expected CIELAB colours of shape (..., 3), got {lab.shape}")
    return lab[..., 0], lab[..., 1], lab[..., 2]


def _cie94(lab1, lab2, textiles: bool) -> np.ndarray:
    k_l, k_1, k_2 = (2.0, 0.048, 0.014) if textiles else (1.0, 0.045, 0.015)
    L1, a1, b1 = _split(lab1)
    L2, a2, b2 = _split(lab2)
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    dc = c1 - c2
    dh2 = np.maximum((a1 - a2) ** 2 + (b1 - b2) ** 2 - dc ** 2, 0)
    return np.sqrt(((L1 - L2) / k_l) ** 2 + (dc / (1 + k_1 * c1)) ** 2 + dh2 / (1 + k_2 * c1) ** 2)


def _cmc(lab1, lab2, l: float, c: float) -> np.ndarray:  # noqa: E741  (the formula's own name)
    L1, a1, b1 = _split(lab1)
    L2, a2, b2 = _split(lab2)
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    s_l = np.where(L1 < 16, 0.511, 0.040975 * L1 / (1 + 0.01765 * L1))
    s_c = 0.0638 * c1 / (1 + 0.0131 * c1) + 0.638
    h1 = np.degrees(np.arctan2(b1, a1)) % 360
    t = np.where((h1 >= 164) & (h1 <= 345), 0.56 + np.abs(0.2 * np.cos(np.radians(h1 + 168))),
                 0.36 + np.abs(0.4 * np.cos(np.radians(h1 + 35))))
    c4 = c1 ** 4
    f = np.sqrt(c4 / (c4 + 1900))
    s_h = s_c * (f * t + 1 - f)
    dc = c1 - c2
    dh2 = np.maximum((a1 - a2) ** 2 + (b1 - b2) ** 2 - dc ** 2, 0)
    return np.sqrt(((L1 - L2) / (l * s_l)) ** 2 + (dc / (c * s_c)) ** 2 + dh2 / s_h ** 2)


# --- CAM16 (Li et al., 2017) --------------------------------------------------------------------------

_M16 = np.array([[0.401288, 0.650173, -0.051461],
                 [-0.250268, 1.204414, 0.045854],
                 [-0.002079, 0.048952, 0.953127]])
# Viewing conditions: those colour-science uses by default for sRGB (CAM_KWARGS_CIECAM02_sRGB), from IEC
# 61966-2-1's reference viewing environment: a display of 80 cd/m² in 64 lux of ambient light, the adapting
# field taken as 20% of white, L_A = 64 / pi * 0.2 = 4.07 cd/m²; background Y_b = 20; an average surround
# (F = 1, c = 0.69, N_c = 1). The adopted white is sRGB's own (the white of rgb_to_lab), not colour-science's
# D65 from its rounded chromaticity, which moves J'a'b' by up to 0.01. In this dim surround adaptation is
# incomplete (D = 0.83), so CAM16 leaves white itself very slightly coloured (a' = -1.9, b' = -1.1).
_L_A = 64 / np.pi * 0.2
_Y_B = 20.0
_F, _C, _N_C = 1.0, 0.69, 1.0
_UCS_C1, _UCS_C2 = 0.007, 0.0228


def _spow(x: np.ndarray, p: float) -> np.ndarray:
    return np.sign(x) * np.abs(x) ** p


def _compress(rgb: np.ndarray, f_l: float) -> np.ndarray:
    """CAM16's post-adaptation cone response compression, mirrored for negative values."""
    t = (f_l * np.abs(rgb) / 100) ** 0.42
    return 400 * np.sign(rgb) * t / (27.13 + t) + 0.1


def _cam16_jmh(xyz: np.ndarray, white: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """CIE XYZ (Y of white = 100), shape (..., 3) -> CAM16 lightness J, colourfulness M and hue h (degrees)."""
    k = 1 / (5 * _L_A + 1)
    f_l = 0.2 * k ** 4 * (5 * _L_A) + 0.1 * (1 - k ** 4) ** 2 * np.cbrt(5 * _L_A)
    n = _Y_B / white[1]
    z = 1.48 + np.sqrt(n)
    n_bb = n_cb = 0.725 * n ** -0.2
    d = float(np.clip(_F * (1 - (1 / 3.6) * np.exp((-_L_A - 42) / 92)), 0, 1))
    rgb_w = _M16 @ white
    d_rgb = d * white[1] / rgb_w + 1 - d

    def achromatic(ra):
        return (2 * ra[..., 0] + ra[..., 1] + ra[..., 2] / 20 - 0.305) * n_bb

    a_w = achromatic(_compress(d_rgb * rgb_w, f_l))
    ra = _compress(xyz @ (_M16.T * d_rgb), f_l)
    a = ra[..., 0] - 12 * ra[..., 1] / 11 + ra[..., 2] / 11
    b = (ra[..., 0] + ra[..., 1] - 2 * ra[..., 2]) / 9
    h = np.degrees(np.arctan2(b, a)) % 360
    e_t = (np.cos(np.radians(h) + 2) + 3.8) / 4
    j = 100 * _spow(achromatic(ra) / a_w, _C * z)
    denom = ra[..., 0] + ra[..., 1] + 21 * ra[..., 2] / 20
    t = np.divide(50000 / 13 * _N_C * n_cb * e_t * np.hypot(a, b), denom, out=np.zeros_like(denom), where=denom != 0)
    c = _spow(t, 0.9) * _spow(j / 100, 0.5) * (1.64 - 0.29 ** n) ** 0.73
    return j, c * f_l ** 0.25, h


def lab_to_cam16_ucs(lab) -> np.ndarray:
    """CIELAB (D65), shape (..., 3) -> CAM16-UCS J'a'b', same shape.

    CAM16 (Li et al., 2017) predicts how a colour looks in given viewing conditions: cone responses
    (the CAT16 matrix M16) are adapted to the white with degree D = F (1 - e^((-L_A - 42) / 92) / 3.6),
    compressed, R'_a = 400 (F_L R_c / 100)^0.42 / (27.13 + (F_L R_c / 100)^0.42) + 0.1, and combined into
    opponent signals a = R'_a - 12 G'_a / 11 + B'_a / 11, b = (R'_a + G'_a - 2 B'_a) / 9, from which come
    lightness J = 100 (A / A_w)^(c z), chroma C = t^0.9 sqrt(J / 100) (1.64 - 0.29^n)^0.73 and colourfulness
    M = C F_L^0.25. CAM16-UCS then makes the space uniform (see the module's notes).

    The viewing conditions are colour-science's defaults for sRGB: IEC 61966-2-1's reference viewing
    environment, L_A = 64 / pi * 0.2 cd/m², Y_b = 20, average surround; the adopted white is sRGB's D65.
    """
    lab = np.asarray(lab, dtype=float)
    xyz = _lab_to_linear(lab) @ _M.T * 100
    j, m, h = _cam16_jmh(xyz, _WHITE * 100)
    m_p = np.log1p(_UCS_C2 * m) / _UCS_C2
    hr = np.radians(h)
    return np.stack([(1 + 100 * _UCS_C1) * j / (1 + _UCS_C1 * j), m_p * np.cos(hr), m_p * np.sin(hr)], -1)


def colour_difference(lab1, lab2, formula: str = "ciede2000") -> np.ndarray:
    """The colour difference between CIELAB colours, shape (..., 3) -> (...), by ``formula``: one of
    ``FORMULAS`` ("cie76", "cie94", "cie94-textiles", "ciede2000", "cmc", "cmc-1:1", "cam16-ucs").

    The module's notes give each formula. For CIE94 and CMC, ``lab1`` is the reference colour.
    """
    if formula == "cie76":
        return np.linalg.norm(np.asarray(lab1, dtype=float) - np.asarray(lab2, dtype=float), axis=-1)
    if formula in ("cie94", "cie94-textiles"):
        return _cie94(lab1, lab2, formula == "cie94-textiles")
    if formula == "ciede2000":
        return ciede2000(lab1, lab2)
    if formula in ("cmc", "cmc-2:1", "cmc-1:1"):
        return _cmc(lab1, lab2, 1.0 if formula == "cmc-1:1" else 2.0, 1.0)
    if formula == "cam16-ucs":
        return np.linalg.norm(lab_to_cam16_ucs(lab1) - lab_to_cam16_ucs(lab2), axis=-1)
    raise InvalidOptionError(f"unknown colour-difference formula {formula!r}: choose from {', '.join(FORMULAS)}")


# --- pictures ------------------------------------------------------------------------------------------


def _w2_1d(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Squared 2-Wasserstein distance between equally weighted 1-D samples, per column: u (n, k), v (m, k).

    In one dimension the optimal plan pairs quantiles: W_2² = ∫_0^1 (F_u⁻¹(t) - F_v⁻¹(t))² dt, and with n and
    m equally weighted points both quantile functions are steps, constant between the merged breakpoints
    i / n and j / m, so the integral is a finite sum."""
    u, v = np.sort(u, 0), np.sort(v, 0)
    n, m = len(u), len(v)
    t = np.union1d(np.arange(1, n + 1) / n, np.arange(1, m + 1) / m)
    t[-1] = 1.0
    dt = np.diff(t, prepend=0.0)
    mid = t - dt / 2   # inside each interval, away from the breakpoints' rounding
    iu = np.minimum((mid * n).astype(int), n - 1)
    iv = np.minimum((mid * m).astype(int), m - 1)
    return (dt[:, None] * (u[iu] - v[iv]) ** 2).sum(0)


def sliced_wasserstein(a, b, projections: int | np.ndarray = 64, sample: int = 20000, seed: int = 0) -> float:
    """Sliced 2-Wasserstein distance between two pictures' colour distributions in CIELAB.

    Rabin, Peyré, Delon and Bernot, "Wasserstein Barycenter and its Application to Texture Mixing" (SSVM
    2011); Bonneel, Rabin, Peyré and Pfister, "Sliced and Radon Wasserstein Barycenters of Measures" (JMIV
    2015). The colours are projected onto directions θ on the unit sphere, and the one-dimensional
    2-Wasserstein distances (exact, by matching quantiles) are averaged:

        SW_2(a, b) = sqrt(mean_θ W_2²(θ·a, θ·b))

    It is in CIELAB units, 0 for pictures with the same colours in the same proportions, wherever they are.
    ``projections`` is a number of random directions (drawn with ``seed``, so results repeat) or the
    directions themselves, shape (k, 3), normalised here. Up to ``sample`` opaque pixels of each picture are
    used (``sample_pixels``, with ``seed``), so a picture is at distance 0 from itself; the pictures need not be
    the same size.
    """
    pa = rgb_to_lab(sample_pixels(a, sample, seed))
    pb = rgb_to_lab(sample_pixels(b, sample, seed))
    if isinstance(projections, (int, np.integer)):
        if projections < 1:
            raise InvalidOptionError("projections must be at least 1")
        theta = np.random.default_rng(seed).standard_normal((int(projections), 3))
    else:
        theta = np.asarray(projections, dtype=float)
        if theta.ndim != 2 or theta.shape[1] != 3 or len(theta) == 0:
            raise InvalidOptionError("projections must be a count or directions of shape (k, 3)")
    norms = np.linalg.norm(theta, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise InvalidOptionError("a projection direction is zero")
    theta = theta / norms
    return float(np.sqrt(_w2_1d(pa @ theta.T, pb @ theta.T).mean()))


def picture_difference(a, b, formula: str = "ciede2000") -> dict[str, float]:
    """Pixel-by-pixel colour difference between two pictures of the same size: its mean, 95th percentile and
    maximum, as ``{"mean": ..., "p95": ..., "max": ...}``. The 95th percentile shows a change confined to a
    small part of the picture, which the mean hides. Pixels transparent in both pictures (alpha < 0.5) are
    left out. ``formula`` is any of ``FORMULAS``."""
    ra, aa = _as_image(a)
    rb, ab = _as_image(b)
    if ra.shape != rb.shape:
        raise InvalidImageError(f"the pictures differ in size: {ra.shape[:2]} and {rb.shape[:2]}")
    opaque = np.ones(ra.shape[:2], bool)
    keep = (opaque if aa is None else aa >= 0.5) | (opaque if ab is None else ab >= 0.5)
    if not keep.any():
        raise InvalidImageError("the pictures have no opaque pixels to compare")
    d = colour_difference(rgb_to_lab(ra[keep]), rgb_to_lab(rb[keep]), formula)
    return {"mean": float(d.mean()), "p95": float(np.percentile(d, 95)), "max": float(d.max())}


def gamut_clipping(lab, gamut: str = "srgb", tol: float = 1e-6) -> float:
    """The percentage (0 to 100) of CIELAB colours, shape (..., 3), that ``gamut`` ("srgb" or "p3", Display
    P3) can't show: converted to linear RGB, a channel falls below 0 or above 1 by more than ``tol``."""
    into = {"srgb": np.eye(3), "p3": SRGB_TO_P3}.get(gamut)
    if into is None:
        raise InvalidOptionError("gamut must be 'srgb' or 'p3'")
    lab = np.asarray(lab, dtype=float)
    if lab.shape[-1:] != (3,) or lab.size == 0:
        raise InvalidPaletteError(f"expected CIELAB colours of shape (..., 3), got {lab.shape}")
    lin = _lab_to_linear(lab.reshape(-1, 3)) @ into.T
    return float(np.any((lin < -tol) | (lin > 1 + tol), 1).mean() * 100)


def quantisation_error(img, colours, formula: str = "ciede2000") -> float:
    """The mean colour difference (CIEDE2000 by default) between a picture and ``posterise(img, colours)``:
    how much of the picture a palette loses. Mostly transparent pixels (alpha < 0.5) are left out."""
    colours = _check_colours(colours)
    rgb, alpha = _as_image(img)
    out = posterise(rgb, colours)
    keep = np.ones(rgb.shape[:2], bool) if alpha is None else alpha >= 0.5
    if not keep.any():
        raise InvalidImageError("the image has no opaque pixels")
    return float(colour_difference(rgb_to_lab(rgb[keep]), rgb_to_lab(out[keep]), formula).mean())
