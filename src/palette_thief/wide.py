"""Wide-gamut colour: Display P3, and pictures whose colours go beyond sRGB.

Phones and many cameras take pictures in Display P3, which holds reds, greens and oranges more
saturated than sRGB can show. Converting such a picture to sRGB as it is loaded clips those colours,
so their palette comes out duller than the picture looks on a phone.

Palette Thief keeps them with *extended sRGB*: the same numbers as sRGB, but allowed to run below 0
and above 1, the way CSS Color 4 and Apple's and Android's graphics libraries do. Within [0, 1] it is
plain sRGB; beyond, the transfer curve is mirrored about 0 and continued above 1. A ``WideImage``
is such a picture: an array that may hold values outside [0, 1] and is accepted wherever pictures
are. Colours are converted to Display P3 only to be written out (``to_display_p3``), and every colour
that must fit sRGB (a hex code, a plain PNG) is gamut-mapped into it the CSS Color 4 way.
"""
from __future__ import annotations

import numpy as np

from .core import _lab_to_linear, _linear_to_oklab, _oklab_to_linear, _sq_dists_rows
from .errors import InvalidImageError, InvalidOptionError

__all__ = ["WideImage", "decode_srgb", "encode_srgb", "lab_to_wide", "to_display_p3", "from_display_p3",
           "in_srgb", "in_display_p3"]

# Linear Display P3 -> CIE XYZ (D65), from the primaries in SMPTE EG 432-1 and the D65 white of
# sRGB, computed the way CSS Color 4 does. Both spaces share D65, so no white-point adaptation.
_P3_PRIMARIES = np.array([[0.680, 0.320], [0.265, 0.690], [0.150, 0.060]])
_D65 = np.array([0.3127, 0.3290])


def _rgb_to_xyz(primaries: np.ndarray, white: np.ndarray) -> np.ndarray:
    """The 3x3 matrix taking linear RGB with these chromaticities (x, y) to XYZ, white at Y = 1."""
    xyz = np.column_stack([primaries[:, 0] / primaries[:, 1], np.ones(3), (1 - primaries.sum(1)) / primaries[:, 1]]).T
    w = np.array([white[0] / white[1], 1.0, (1 - white.sum()) / white[1]])
    return xyz * np.linalg.solve(xyz, w)


_SRGB_TO_XYZ = _rgb_to_xyz(np.array([[0.640, 0.330], [0.300, 0.600], [0.150, 0.060]]), _D65)
_P3_TO_XYZ = _rgb_to_xyz(_P3_PRIMARIES, _D65)
SRGB_TO_P3 = np.linalg.solve(_P3_TO_XYZ, _SRGB_TO_XYZ)     # linear sRGB -> linear Display P3
P3_TO_SRGB = np.linalg.inv(SRGB_TO_P3)

_RANGE = (-1.0, 2.0)   # a WideImage's values stay within this: wider than Rec. 2020 in extended sRGB


class WideImage(np.ndarray):
    """A picture in extended sRGB: floats that may run below 0 and above 1 for colours beyond sRGB.

    Made by ``load_image(..., wide=True)`` and by ``transfer(..., gamut="p3")``; ``WideImage(array)``
    marks an array as one. Every function that takes a picture accepts it. ``save_image`` writes it as
    a Display P3 PNG (or JPEG, WebP, TIFF) with the profile embedded, so the colours survive.
    """

    def __new__(cls, array):
        arr = np.asarray(array, dtype=float)
        if not np.isfinite(arr).all():
            raise InvalidImageError("the image contains NaN or infinite values")
        if arr.size and (arr.min() < _RANGE[0] or arr.max() > _RANGE[1]):
            raise InvalidImageError(f"a wide picture's values must lie between {_RANGE[0]} and {_RANGE[1]}")
        return arr.view(cls)

    def __array_wrap__(self, obj, context=None, return_scalar=False):
        # Arithmetic and ufuncs give plain arrays: a result is only wide if a function says so.
        out = np.asarray(obj)
        return out[()] if return_scalar else out


def decode_srgb(rgb: np.ndarray) -> np.ndarray:
    """(Extended) sRGB -> linear light, the curve mirrored about 0 and continued above 1."""
    rgb = np.asarray(rgb, dtype=float)
    a = np.abs(rgb)
    return np.sign(rgb) * np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def encode_srgb(lin: np.ndarray) -> np.ndarray:
    """Linear light -> (extended) sRGB, not clipped: the inverse of ``decode_srgb``."""
    lin = np.asarray(lin, dtype=float)
    a = np.abs(lin)
    return np.sign(lin) * np.where(a <= 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055)


def in_srgb(rgb: np.ndarray, tol: float = 1e-6) -> np.ndarray:
    """Whether each (extended) sRGB colour (..., 3) is one sRGB can show."""
    rgb = np.asarray(rgb, dtype=float)
    return np.all((rgb >= -tol) & (rgb <= 1 + tol), -1)


def in_display_p3(rgb: np.ndarray, tol: float = 1e-6) -> np.ndarray:
    """Whether each (extended) sRGB colour (..., 3) is one Display P3 can show."""
    p3 = decode_srgb(rgb) @ SRGB_TO_P3.T
    return np.all((p3 >= -tol) & (p3 <= 1 + tol), -1)


def to_display_p3(rgb: np.ndarray) -> np.ndarray:
    """(Extended) sRGB -> Display P3 values (its own transfer curve is sRGB's). Not clipped."""
    return encode_srgb(decode_srgb(rgb) @ SRGB_TO_P3.T)


def from_display_p3(p3: np.ndarray) -> np.ndarray:
    """Display P3 values -> extended sRGB."""
    return encode_srgb(decode_srgb(p3) @ P3_TO_SRGB.T)


_JND = 0.02
_STEPS = 14


def _map_into(lin: np.ndarray, into: np.ndarray) -> np.ndarray:
    """Linear sRGB colours (n, 3) -> the nearest colours inside the RGB space that ``into`` (linear
    sRGB -> that space's linear RGB) leads to, as linear sRGB. CSS Color 4's gamut mapping: chroma
    is reduced in OKLCh, keeping lightness and hue, stopping as soon as clipping is indistinguishable."""
    back = np.linalg.inv(into)
    ok = _linear_to_oklab(lin)

    def clip(x):   # linear sRGB -> clipped into the target space, back as linear sRGB
        return np.clip(x @ into.T, 0, 1) @ back.T

    out = clip(_oklab_to_linear(ok))
    done = ok[:, 0] >= 1
    out[done] = 1
    dark = ok[:, 0] <= 0
    out[dark] = 0
    done |= dark | (_sq_dists_rows(_linear_to_oklab(out), ok) < _JND ** 2)
    lo, hi = np.zeros(len(ok)), np.ones(len(ok))
    for _ in range(_STEPS):
        todo = np.flatnonzero(~done)
        if not len(todo):
            break
        mid = (lo[todo] + hi[todo]) / 2
        cand = ok[todo] * np.stack([np.ones_like(mid), mid, mid], 1)
        lin_c = _oklab_to_linear(cand)
        inside = np.all((lin_c @ into.T >= -1e-12) & (lin_c @ into.T <= 1 + 1e-12), 1)
        clipped = np.where(inside[:, None], lin_c, clip(lin_c))
        near = _sq_dists_rows(_linear_to_oklab(clipped), cand) < _JND ** 2
        out[todo[inside | near]] = clipped[inside | near]
        done[todo[near & ~inside]] = True
        lo[todo[inside]] = mid[inside]
        hi[todo[~inside]] = mid[~inside]
    return out


def lab_to_wide(lab: np.ndarray, gamut: str = "p3") -> np.ndarray:
    """CIELAB (..., 3) -> extended sRGB, gamut-mapped into Display P3 (``"p3"``) or sRGB (``"srgb"``).

    With ``"srgb"`` this equals ``lab_to_rgb(lab, gamut="map")``; with ``"p3"`` colours that sRGB can't
    show but Display P3 can are kept, so the result may run outside [0, 1]. With ``"srgb"`` the result is clipped
    to [0, 1], so rounding and colours within the mapping's tolerance never leave it."""
    into = {"p3": SRGB_TO_P3, "srgb": np.eye(3)}.get(gamut)
    if into is None:
        raise InvalidOptionError("gamut must be 'p3' or 'srgb'")
    lab = np.asarray(lab, dtype=float)
    lin = _lab_to_linear(lab).reshape(-1, 3)
    t = lin @ into.T
    outside = np.flatnonzero(np.any((t < -1e-7) | (t > 1 + 1e-7), 1))
    if len(outside):
        lin[outside] = _map_into(lin[outside], into)
    out = encode_srgb(lin).reshape(lab.shape)
    return np.clip(out, 0.0, 1.0) if gamut == "srgb" else out

