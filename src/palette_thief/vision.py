"""Colour-vision deficiency: how a picture or a palette looks to people with anomalous colour vision.

About 8% of men and 0.5% of women see colour differently from most people, nearly all through a
cone type whose sensitivity is shifted or missing: the long-wavelength (L) cones in *protan* vision,
the medium (M) cones in *deutan* vision, and, rarely, the short (S) cones in *tritan* vision. The
milder forms (protanomaly, deuteranomaly, tritanomaly) shade into the complete ones (protanopia,
deuteranopia, tritanopia) as the shift grows.

The simulation is Machado, Oliveira and Fernandes's physiologically based model:

    G. M. Machado, M. M. Oliveira and L. A. F. Fernandes, "A Physiologically-based Model for Simulation
    of Color Vision Deficiency", IEEE Transactions on Visualization and Computer Graphics 15(6),
    1291-1298, 2009. doi:10.1109/TVCG.2009.113

It shifts the spectral sensitivity of the affected cone, by up to 20 nm for protan and deutan vision
(where 20 nm makes the two kinds of cone the same, a dichromat) and by a shift standing in for the
missing S cones for tritan vision, then projects the result back into an opponent-colour space fitted
to normal vision. For a display the whole model becomes one 3x3 matrix in *linear* RGB per severity.
The authors published those matrices for severities 0, 0.1, ..., 1 (their supplementary page, also
reproduced in colour-science's ``CVD_MATRICES_MACHADO2010``); they are tabulated below and linearly
interpolated between, as the paper recommends:

    M(s) = M(s0) + (s - s0) / 0.1 * (M(s0 + 0.1) - M(s0)),    s0 = floor(10 s) / 10

    rgb_linear' = M(s) rgb_linear

Each matrix's rows sum to 1, so greys (and white) are left as they are. As the authors note, their
tritan matrices are an approximation: tritanopia is modelled less well than the red-green forms.

``cvd_confusions`` uses the simulation to find pairs of palette colours that become hard to tell
apart: their CIEDE2000 difference falls below a threshold under the simulated vision although it is
above it for normal vision.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np

from .core import _as_image, _check_colours, _with_alpha, ciede2000, rgb_to_lab
from .errors import InvalidOptionError
from .wide import _RANGE, WideImage, decode_srgb, encode_srgb

__all__ = ["CVD_TYPES", "CvdPair", "cvd_matrix", "simulate_cvd", "cvd_confusions"]

CVD_TYPES = ("protan", "deutan", "tritan")

# Machado et al. (2009), supplementary material: the matrix for severity 0, 0.1, ..., 1.0, row by row.
_MACHADO = {
    "protan": [
        (1.000000, 0.000000, -0.000000, 0.000000, 1.000000, 0.000000, -0.000000, -0.000000, 1.000000),
        (0.856167, 0.182038, -0.038205, 0.029342, 0.955115, 0.015544, -0.002880, -0.001563, 1.004443),
        (0.734766, 0.334872, -0.069637, 0.051840, 0.919198, 0.028963, -0.004928, -0.004209, 1.009137),
        (0.630323, 0.465641, -0.095964, 0.069181, 0.890046, 0.040773, -0.006308, -0.007724, 1.014032),
        (0.539009, 0.579343, -0.118352, 0.082546, 0.866121, 0.051332, -0.007136, -0.011959, 1.019095),
        (0.458064, 0.679578, -0.137642, 0.092785, 0.846313, 0.060902, -0.007494, -0.016807, 1.024301),
        (0.385450, 0.769005, -0.154455, 0.100526, 0.829802, 0.069673, -0.007442, -0.022190, 1.029632),
        (0.319627, 0.849633, -0.169261, 0.106241, 0.815969, 0.077790, -0.007025, -0.028051, 1.035076),
        (0.259411, 0.923008, -0.182420, 0.110296, 0.804340, 0.085364, -0.006276, -0.034346, 1.040622),
        (0.203876, 0.990338, -0.194214, 0.112975, 0.794542, 0.092483, -0.005222, -0.041043, 1.046265),
        (0.152286, 1.052583, -0.204868, 0.114503, 0.786281, 0.099216, -0.003882, -0.048116, 1.051998),
    ],
    "deutan": [
        (1.000000, 0.000000, -0.000000, 0.000000, 1.000000, 0.000000, -0.000000, -0.000000, 1.000000),
        (0.866435, 0.177704, -0.044139, 0.049567, 0.939063, 0.011370, -0.003453, 0.007233, 0.996220),
        (0.760729, 0.319078, -0.079807, 0.090568, 0.889315, 0.020117, -0.006027, 0.013325, 0.992702),
        (0.675425, 0.433850, -0.109275, 0.125303, 0.847755, 0.026942, -0.007950, 0.018572, 0.989378),
        (0.605511, 0.528560, -0.134071, 0.155318, 0.812366, 0.032316, -0.009376, 0.023176, 0.986200),
        (0.547494, 0.607765, -0.155259, 0.181692, 0.781742, 0.036566, -0.010410, 0.027275, 0.983136),
        (0.498864, 0.674741, -0.173604, 0.205199, 0.754872, 0.039929, -0.011131, 0.030969, 0.980162),
        (0.457771, 0.731899, -0.189670, 0.226409, 0.731012, 0.042579, -0.011595, 0.034333, 0.977261),
        (0.422823, 0.781057, -0.203881, 0.245752, 0.709602, 0.044646, -0.011843, 0.037423, 0.974421),
        (0.392952, 0.823610, -0.216562, 0.263559, 0.690210, 0.046232, -0.011910, 0.040281, 0.971630),
        (0.367322, 0.860646, -0.227968, 0.280085, 0.672501, 0.047413, -0.011820, 0.042940, 0.968881),
    ],
    "tritan": [
        (1.000000, 0.000000, -0.000000, 0.000000, 1.000000, 0.000000, -0.000000, -0.000000, 1.000000),
        (0.926670, 0.092514, -0.019184, 0.021191, 0.964503, 0.014306, 0.008437, 0.054813, 0.936750),
        (0.895720, 0.133330, -0.029050, 0.029997, 0.945400, 0.024603, 0.013027, 0.104707, 0.882266),
        (0.905871, 0.127791, -0.033662, 0.026856, 0.941251, 0.031893, 0.013410, 0.148296, 0.838294),
        (0.948035, 0.089490, -0.037526, 0.014364, 0.946792, 0.038844, 0.010853, 0.193991, 0.795156),
        (1.017277, 0.027029, -0.044306, -0.006113, 0.958479, 0.047634, 0.006379, 0.248708, 0.744913),
        (1.104996, -0.046633, -0.058363, -0.032137, 0.971635, 0.060503, 0.001336, 0.317922, 0.680742),
        (1.193214, -0.109812, -0.083402, -0.058496, 0.979410, 0.079086, -0.002346, 0.403492, 0.598854),
        (1.257728, -0.139648, -0.118081, -0.078003, 0.975409, 0.102594, -0.003316, 0.501214, 0.502102),
        (1.278864, -0.125333, -0.153531, -0.084748, 0.957674, 0.127074, -0.000989, 0.601151, 0.399838),
        (1.255528, -0.076749, -0.178779, -0.078411, 0.930809, 0.147602, 0.004733, 0.691367, 0.303900),
    ],
}
_TABLES = {kind: np.array(rows).reshape(-1, 3, 3) for kind, rows in _MACHADO.items()}


def _kind(kind: str) -> str:
    """Accept 'protan', 'protanopia', 'protanomaly' (and the same for deutan and tritan)."""
    k = str(kind).lower()
    for name in CVD_TYPES:
        if k.startswith(name[:4]):
            return name
    raise InvalidOptionError(f"unknown colour-vision deficiency {kind!r}: choose from {', '.join(CVD_TYPES)}")


def _severity(severity: float) -> float:
    s = float(severity)
    if not 0 <= s <= 1:
        raise InvalidOptionError("severity must be between 0 (normal vision) and 1 (dichromacy)")
    return s


def cvd_matrix(kind: str = "deutan", severity: float = 1.0) -> np.ndarray:
    """Machado et al.'s 3x3 matrix for linear sRGB, for ``kind`` ('protan', 'deutan' or 'tritan') at
    ``severity`` from 0 (normal vision: the identity) to 1 (protanopia, deuteranopia, tritanopia).

    Between the published severities (0, 0.1, ..., 1) the matrix is interpolated linearly."""
    table = _TABLES[_kind(kind)]
    pos = _severity(severity) * 10
    i = min(int(np.floor(pos)), 9)
    t = pos - i
    return table[i] + t * (table[i + 1] - table[i])


def simulate_cvd(img, kind: str = "deutan", severity: float = 1.0) -> np.ndarray:
    """How a picture (or a palette, shape (n, 3)) looks with a colour-vision deficiency.

    The colours are decoded to linear sRGB, multiplied by ``cvd_matrix(kind, severity)`` and encoded
    again. A colour the deficiency would show outside sRGB (rare, and only slightly) is clipped; a
    ``WideImage`` stays wide. Alpha, if any, is kept. A float array of shape (n, 3) is taken as a palette."""
    m = cvd_matrix(kind, severity)
    arr = np.asarray(img)
    if arr.ndim == 2 and arr.shape[-1] == 3 and np.issubdtype(arr.dtype, np.floating):
        rgb, alpha = _check_colours(img), None   # a palette, (n, 3)
    else:
        rgb, alpha = _as_image(img)
    out = encode_srgb(decode_srgb(rgb) @ m.T)
    if isinstance(img, WideImage):
        return WideImage(_with_alpha(np.clip(out, *_RANGE), alpha))
    return _with_alpha(np.clip(out, 0, 1), alpha)


class CvdPair(NamedTuple):
    """Two palette colours (by index) that a colour-vision deficiency makes hard to tell apart."""

    i: int
    j: int
    normal: float     # their CIEDE2000 difference for normal vision
    simulated: float  # and for the deficiency


def cvd_confusions(colours, kinds=CVD_TYPES, severity: float = 1.0, threshold: float = 10.0) -> dict[str, list[CvdPair]]:
    """Pairs of palette colours that become hard to tell apart for each colour-vision deficiency.

    For each kind in ``kinds``, the palette is simulated (``simulate_cvd``) and every pair whose CIEDE2000
    difference is at least ``threshold`` for normal vision but below it simulated is listed, closest pair
    first. Pairs already closer than ``threshold`` for normal vision are not listed: they are close for
    everybody.

    The default threshold of 10 is a conservative bar for colours that must be told apart at a glance in a
    chart or a user interface (about five times the difference most people can just notice, CIEDE2000 1-2);
    lower it to find only the pairs that look nearly identical.

    Returns ``{kind: [CvdPair(i, j, normal, simulated), ...]}``.
    """
    wide = isinstance(colours, WideImage)
    colours = _check_colours(colours)
    if wide:
        colours = WideImage(colours)
    if isinstance(kinds, str):
        kinds = (kinds,)
    if threshold <= 0:
        raise InvalidOptionError("threshold must be positive")
    i, j = np.triu_indices(len(colours), 1)
    lab = rgb_to_lab(colours)
    normal = ciede2000(lab[i], lab[j])
    out: dict[str, list[CvdPair]] = {}
    for kind in kinds:
        name = _kind(kind)
        sim = rgb_to_lab(simulate_cvd(colours, name, severity))
        d = ciede2000(sim[i], sim[j])
        hit = np.flatnonzero((normal >= threshold) & (d < threshold))
        hit = hit[np.argsort(d[hit], kind="stable")]
        out[name] = [CvdPair(int(i[h]), int(j[h]), float(normal[h]), float(d[h])) for h in hit]
    return out
