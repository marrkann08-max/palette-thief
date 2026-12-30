"""Colour spaces: sRGB, CIELAB and OKLab, and CSS Color 4 gamut mapping into sRGB."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidOptionError

# --- colour spaces (sRGB D65 <-> CIELAB) ---------------------------------

_M = np.array([[0.4124564, 0.3575761, 0.1804375],
               [0.2126729, 0.7151522, 0.0721750],
               [0.0193339, 0.1191920, 0.9503041]])
_M_INV = np.linalg.inv(_M)
# D65 white as this matrix's own image of RGB white, so white converts to exactly L=100, a=b=0.
# (The rounded textbook values 0.95047, 1, 1.08883 leave white at L=100.000004 with a faint tint.)
_WHITE = _M.sum(1)


def _float(a) -> np.ndarray:
    """float32 arrays stay float32 (faster, for whole images); anything else becomes float64."""
    a = np.asarray(a)
    return a if a.dtype == np.float32 else a.astype(np.float64, copy=False)


def _mm(a: np.ndarray, m: np.ndarray) -> np.ndarray:
    """``a @ m`` over the last axis, for the small matrices of colour maths, without BLAS.

    numpy hands ``@`` to BLAS, which splits a large product over its own threads but runs one called from a worker
    thread whole, with other kernels that round differently (seen on ARM64 with NumPy 2.2), and OpenBLAS has also
    hung under calls from several threads at once. ``transfer`` and ``posterise`` run their bands on threads and
    promise the same bytes on any number of them, so their arithmetic must not depend on that. Reversing the inner
    axis of both operands gives the same product but an operand BLAS can't take (a negative stride), so numpy uses its
    own loop, which sums in one fixed order: about 1.5x BLAS's time for these 3-wide products, where np.einsum takes 3x
    to 7x. ``tests/test_core.py`` checks that the result is the same on 1, 2, 5 and all threads."""
    return a[..., ::-1] @ m[::-1]


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB floats in [0, 1], shape (..., 3) -> CIELAB (L in 0..100), same shape.

    Extended sRGB (values beyond [0, 1], for colours beyond sRGB; see ``wide``) converts too.

    float32 input is converted in float32 (about 40% faster, to within 1e-4 in Lab);
    anything else in float64.
    """
    rgb = _float(rgb)
    t = rgb.dtype.type
    lin = rgb / t(12.92)
    np.power((rgb + t(0.055)) / t(1.055), t(2.4), out=lin, where=rgb > 0.04045)   # only where the curve applies
    if rgb.size and rgb.min() < -0.04045:   # extended sRGB (a WideImage): the curve mirrored below 0
        below = rgb < -0.04045
        lin[below] = -(((t(0.055) - rgb[below]) / t(1.055)) ** t(2.4))
    xyz = _mm(lin, (_M.T / _WHITE).astype(rgb.dtype))
    f = (t(24389 / 27) * xyz + 16) / 116
    np.cbrt(xyz, out=f, where=xyz > 216 / 24389)
    lab = np.empty_like(f)
    lab[..., 0] = 116 * f[..., 1] - 16
    lab[..., 1] = 500 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200 * (f[..., 1] - f[..., 2])
    return lab


def _lab_to_linear(lab: np.ndarray) -> np.ndarray:
    """CIELAB -> linear-light sRGB, not clipped: values outside [0, 1] are colours a screen can't show."""
    t = lab.dtype.type
    f = np.empty_like(lab)
    f[..., 1] = (lab[..., 0] + 16) / 116
    f[..., 0] = f[..., 1] + lab[..., 1] / 500
    f[..., 2] = f[..., 1] - lab[..., 2] / 200
    cube = f * f * f
    xyz = (116 * f - 16) / t(24389 / 27)
    np.copyto(xyz, cube, where=cube > 216 / 24389)
    return _mm(xyz, (_M_INV * _WHITE).T.astype(lab.dtype))


def _encode(lin: np.ndarray) -> np.ndarray:
    """Linear-light sRGB -> sRGB, clipped to [0, 1]."""
    t = lin.dtype.type
    lin = np.clip(lin, 0, 1)
    rgb = t(12.92) * lin
    curve = lin > 0.0031308
    np.power(lin, t(1 / 2.4), out=lin, where=curve)
    lin *= t(1.055)
    lin -= t(0.055)
    np.copyto(rgb, lin, where=curve)
    return rgb


def _sq_dists_rows(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return ((a - b) ** 2).sum(-1)


def lab_to_rgb(lab: np.ndarray, gamut: str = "clip") -> np.ndarray:
    """CIELAB, shape (..., 3) -> sRGB floats in [0, 1]. float32 stays float32, as in rgb_to_lab.

    ``gamut`` says what to do with colours a screen can't show: ``"clip"`` (the default) clips
    each channel, which can shift hue and lightness; ``"map"`` keeps lightness and hue and
    reduces only colourfulness until the colour fits (CSS Color 4's gamut mapping, in OKLCh).
    """
    if gamut not in ("clip", "map"):
        raise InvalidOptionError("gamut must be 'clip' or 'map'")
    lab = _float(lab)
    lin = _lab_to_linear(lab)
    if gamut == "map":
        flat = lin.reshape(-1, 3)
        outside = np.flatnonzero(np.any((flat < -1e-7) | (flat > 1 + 1e-7), 1))
        if len(outside):
            flat[outside] = _map_into_gamut(flat[outside])
    return _encode(lin)


# --- OKLab (Ottosson, 2020) ------------------------------------------------------

_OK_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                   [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
_OK_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                   [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
_OK_M1_INV, _OK_M2_INV = np.linalg.inv(_OK_M1), np.linalg.inv(_OK_M2)


_GAMUT_JND = 0.02     # OKLab distance below which clipping is as good as reducing chroma (CSS Color 4's value)
_GAMUT_STEPS = 14     # binary-search steps: chroma to within 2^-14 of the edge


def _linear_to_oklab(lin: np.ndarray) -> np.ndarray:
    return _mm(np.cbrt(_mm(lin, _OK_M1.T)), _OK_M2.T)


def _oklab_to_linear(ok: np.ndarray) -> np.ndarray:
    return _mm(_mm(ok, _OK_M2_INV.T) ** 3, _OK_M1_INV.T)


def _map_into_gamut(lin: np.ndarray) -> np.ndarray:
    """Linear sRGB colours (n, 3) a screen can't show -> the nearest it can, keeping lightness and hue.

    This is CSS Color 4's gamut mapping: in OKLCh, chroma is binary-searched down towards the
    edge of the sRGB gamut, but as soon as clipping the current candidate lands within a
    just-noticeable difference of it, the clipped colour is used, so colours only slightly
    out of gamut keep most of their colourfulness. Lighter than white is white; darker than
    black is black.
    """
    ok = _linear_to_oklab(lin.astype(np.float64))
    out = np.clip(_oklab_to_linear(ok), 0, 1)
    done = ok[:, 0] >= 1 - 1e-12        # the round trip from L = 1 can land a few ulps below it
    out[done] = 1
    dark = ok[:, 0] <= 1e-12
    out[dark] = 0
    done |= dark | (_sq_dists_rows(_linear_to_oklab(out), ok) < _GAMUT_JND ** 2)   # clipping is already indistinguishable
    lo, hi = np.zeros(len(ok)), np.ones(len(ok))
    for _ in range(_GAMUT_STEPS):
        todo = np.flatnonzero(~done)
        if not len(todo):
            break
        mid = (lo[todo] + hi[todo]) / 2
        cand = ok[todo] * np.stack([np.ones_like(mid), mid, mid], 1)
        lin_c = _oklab_to_linear(cand)
        clipped = np.clip(lin_c, 0, 1)
        inside = np.all(lin_c == clipped, 1)
        near = _sq_dists_rows(_linear_to_oklab(clipped), cand) < _GAMUT_JND ** 2
        out[todo[inside | near]] = clipped[inside | near]
        done[todo[near & ~inside]] = True   # clipping here is indistinguishable: stop
        lo[todo[inside]] = mid[inside]
        hi[todo[~inside]] = mid[~inside]
    return out.astype(lin.dtype)


def rgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB floats in [0, 1], shape (..., 3) -> OKLab (L in 0..1), a newer perceptual space than CIELAB."""
    rgb = np.asarray(rgb, dtype=float)
    a = np.abs(rgb)   # extended sRGB (colours beyond sRGB) mirrors the curve below 0
    lin = np.sign(rgb) * np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return _linear_to_oklab(lin)


def oklab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """OKLab, shape (..., 3) -> sRGB floats clipped to [0, 1]."""
    lin = _oklab_to_linear(np.asarray(lab, dtype=float))
    rgb = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.clip(lin, 0, None) ** (1 / 2.4) - 0.055)
    return np.clip(rgb, 0, 1)


_SPACES = {"lab": (rgb_to_lab, lab_to_rgb), "oklab": (rgb_to_oklab, oklab_to_rgb), "rgb": (lambda x: x, lambda x: np.clip(x, 0, 1))}
