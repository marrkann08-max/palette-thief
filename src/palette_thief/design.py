"""Design helpers for a palette: WCAG contrast, readable colour suggestions and colour harmonies.

Contrast follows WCAG 2.2: a ratio of 4.5 is the minimum for body text (level AA), 3 for large
text and interface parts, and 7 for level AAA. Suggestions and harmonies work in OKLCh, so a
changed colour keeps its hue and only gets lighter or darker (or turns around the hue circle),
and every result is brought into the sRGB gamut the way CSS Color 4 specifies.
"""
from __future__ import annotations

import numpy as np

from .core import _check_colours, _map_into_gamut, _oklab_to_linear, rgb_to_oklab
from .errors import InvalidOptionError

AA, AA_LARGE, AAA = 4.5, 3.0, 7.0


def relative_luminance(colours) -> np.ndarray:
    """WCAG relative luminance of sRGB colours (..., 3) in [0, 1]: 0 for black, 1 for white."""
    c = np.asarray(colours, dtype=float)
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return lin @ np.array([0.2126, 0.7152, 0.0722])


def contrast_ratio(a, b) -> np.ndarray:
    """WCAG contrast ratio between colours, from 1 (identical) to 21 (black on white). Broadcasts."""
    la, lb = relative_luminance(a), relative_luminance(b)
    return (np.maximum(la, lb) + 0.05) / (np.minimum(la, lb) + 0.05)


def contrast_table(colours) -> np.ndarray:
    """Contrast ratio of every palette colour against every other, shape (n, n)."""
    c = _check_colours(colours)
    return contrast_ratio(c[:, None], c[None])


def _encode_linear(lin: np.ndarray) -> np.ndarray:
    lin = np.clip(lin, 0, 1)
    return np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055)


def _from_oklch(L, C, h) -> np.ndarray:
    """OKLCh -> sRGB in [0, 1], gamut-mapped (keeps lightness and hue)."""
    ok = np.stack(np.broadcast_arrays(L, C * np.cos(h), C * np.sin(h)), -1).reshape(-1, 3)
    lin = _oklab_to_linear(ok)
    outside = np.any((lin < -1e-7) | (lin > 1 + 1e-7), 1)
    if outside.any():
        lin[outside] = _map_into_gamut(lin[outside])
    return _encode_linear(lin)


def best_text_colour(background) -> np.ndarray:
    """Black or white, whichever reads better on ``background`` (RGB in [0, 1])."""
    bg = np.asarray(background, dtype=float)
    black, white = np.zeros(3), np.ones(3)
    return black if contrast_ratio(black, bg) >= contrast_ratio(white, bg) else white


def _as_hex(c: np.ndarray) -> np.ndarray:
    """The colour as it will be exported: rounded to 8 bits per channel."""
    return np.round(np.clip(c, 0, 1) * 255) / 255


def best_contrast(background) -> float:
    """The highest contrast ratio any colour can reach on ``background``: black's or white's, whichever is higher."""
    bg = np.asarray(background, dtype=float).reshape(3)
    return float(max(contrast_ratio(np.zeros(3), bg), contrast_ratio(np.ones(3), bg)))


def readable(colour, background, ratio: float = AA, strict: bool = False) -> np.ndarray:
    """The colour closest to ``colour`` that reaches ``ratio`` against ``background``.

    Only its lightness changes (in OKLCh), so it keeps its hue and as much colourfulness as
    the gamut allows. It is made darker or lighter, whichever needs the smaller change and can
    reach the ratio. The ratio is checked on the colour rounded to 8 bits, as a hex code will
    have it, and a changed colour is returned rounded so: what is exported is what passed. A
    colour that already passes (as a hex code) is returned unchanged.

    Some ratios can't be reached at all on some backgrounds (no colour reaches 7:1 on a mid
    grey; ``best_contrast`` says what can). Then black or white is returned, whichever contrasts
    more, which does *not* reach ``ratio``; with ``strict=True`` a ``ValueError`` is raised instead.
    """
    if not 1 <= ratio <= 21:
        raise InvalidOptionError("ratio must be between 1 and 21")
    c = np.asarray(colour, dtype=float).reshape(3)
    bg = np.asarray(background, dtype=float).reshape(3)

    def passes(x):
        return contrast_ratio(_as_hex(x), bg) >= ratio

    if passes(c):
        return c
    L, a, b = rgb_to_oklab(c)
    C, h = np.hypot(a, b), np.arctan2(b, a)
    best = None
    for end in (0.0, 1.0):   # darker, then lighter
        if not passes(_from_oklch(end, C, h)[0]):
            continue
        lo, hi = (end, L) if end == 0.0 else (L, end)   # the passing end, and the colour's own lightness
        for _ in range(30):   # binary search for the passing lightness nearest the colour's own
            mid = (lo + hi) / 2
            ok = passes(_from_oklch(mid, C, h)[0])
            if end == 0.0:
                lo, hi = (mid, hi) if ok else (lo, mid)
            else:
                lo, hi = (lo, mid) if ok else (mid, hi)
        found = lo if end == 0.0 else hi
        if best is None or abs(found - L) < abs(best - L):
            best = found
    if best is None:
        if strict:
            raise InvalidOptionError(f"no colour reaches {ratio:g}:1 on this background; the most any can is {best_contrast(bg):.2f}:1")
        return best_text_colour(bg)
    return _as_hex(_from_oklch(best, C, h)[0])   # the 8-bit colour that was checked, so it is exactly what passes


_HARMONIES = {
    "complementary": (180,),
    "analogous": (-30, 30),
    "triadic": (120, 240),
    "split-complementary": (150, 210),
    "tetradic": (90, 180, 270),
}


def harmonies(colour) -> dict[str, np.ndarray]:
    """Classic colour harmonies around ``colour``: the colour itself followed by its partners.

    Partners are the same OKLCh lightness and chroma turned around the hue circle
    (complementary 180 degrees; analogous plus and minus 30; triadic 120 and 240;
    split-complementary 150 and 210; tetradic 90, 180 and 270), so they look equally light,
    which turning in HSL does not give.
    """
    c = np.asarray(colour, dtype=float).reshape(3)
    L, a, b = rgb_to_oklab(c)
    C, h = np.hypot(a, b), np.arctan2(b, a)
    out = {}
    for name, turns in _HARMONIES.items():
        partners = _from_oklch(np.full(len(turns), L), np.full(len(turns), C), h + np.radians(turns))
        out[name] = np.vstack([c, partners])
    return out

