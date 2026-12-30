"""Colour differences: CIEDE2000 and the mean difference between two pictures."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidOptionError
from .colourspace import rgb_to_lab


def ciede2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 colour difference between Lab colours, shape (..., 3) -> (...).

    The CIE's 2000 formula corrects CIE76's plain Lab distance where it
    disagrees most with what people see: saturated colours, blues, and
    near-greys. Written from Sharma, Wu and Dalal (2005), whose test pairs
    the tests check against.
    """
    L1, a1, b1 = np.moveaxis(np.asarray(lab1, dtype=float), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(lab2, dtype=float), -1, 0)
    c_bar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    g = 0.5 * (1 - np.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    grey = (c1p * c2p) == 0

    dL, dC = L2 - L1, c2p - c1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(grey, 0, dh)
    dH = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))

    L_bar, cp_bar = (L1 + L2) / 2, (c1p + c2p) / 2
    h_sum = h1p + h2p
    h_bar = np.where(np.abs(h1p - h2p) <= 180, h_sum / 2, np.where(h_sum < 360, (h_sum + 360) / 2, (h_sum - 360) / 2))
    h_bar = np.where(grey, h_sum, h_bar)
    t = (1 - 0.17 * np.cos(np.radians(h_bar - 30)) + 0.24 * np.cos(np.radians(2 * h_bar))
         + 0.32 * np.cos(np.radians(3 * h_bar + 6)) - 0.20 * np.cos(np.radians(4 * h_bar - 63)))
    s_l = 1 + 0.015 * (L_bar - 50) ** 2 / np.sqrt(20 + (L_bar - 50) ** 2)
    s_c = 1 + 0.045 * cp_bar
    s_h = 1 + 0.015 * cp_bar * t
    r_t = (-2 * np.sqrt(cp_bar ** 7 / (cp_bar ** 7 + 25.0 ** 7))
           * np.sin(np.radians(60 * np.exp(-(((h_bar - 275) / 25) ** 2)))))
    return np.sqrt((dL / s_l) ** 2 + (dC / s_c) ** 2 + (dH / s_h) ** 2 + r_t * (dC / s_c) * (dH / s_h))


def delta_e(a: np.ndarray, b: np.ndarray, formula: str = "cie76") -> float:
    """Mean perceptual difference between two RGB images.

    ``formula`` is ``"cie76"`` (straight-line distance in Lab, the default),
    ``"ciede2000"`` (closer to human judgement, about ten times slower) or any
    other of ``metrics.FORMULAS`` (``"cie94"``, ``"cie94-textiles"``, ``"cmc"``,
    ``"cmc-1:1"``, ``"cam16-ucs"``; for CIE94 and CMC, ``a`` is the reference).
    """
    from ..metrics import FORMULAS, colour_difference

    if formula not in FORMULAS:
        raise InvalidOptionError(f"formula must be one of {', '.join(FORMULAS)}")
    la, lb = rgb_to_lab(a), rgb_to_lab(b)
    if formula == "cie76":
        return float(np.linalg.norm(la - lb, axis=-1).mean())
    if formula == "ciede2000":
        return float(ciede2000(la, lb).mean())
    return float(colour_difference(la, lb, formula).mean())
