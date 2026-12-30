"""ICC colour profiles as matrices and curves: reading a picture's profile in float, and writing Display P3.

LittleCMS (through Pillow's ImageCms) converts pictures in 8 bits and into sRGB, so a colour beyond
sRGB is clipped on the way in. Most camera, phone and design-tool profiles (Display P3, Adobe RGB,
ProPhoto RGB, Rec. 2020) are *matrix/TRC* profiles: a tone curve per channel and a 3x3 matrix to the
profile connection space. Those are read here and applied in floating point, so nothing is clipped
and 16-bit pictures keep their precision. Other profiles (CMYK, lookup tables) are left to LittleCMS.

ICC.1:2022 (profile version 4.4) describes the format. The profile connection space is CIE XYZ under
D50; colours are brought to sRGB's D65 by a chromatic adaptation transform: Bradford by default, as
LittleCMS does for the relative colorimetric intent, or CAT02, CAT16 or von Kries (``adaptation_matrix``).
"""
from __future__ import annotations

import struct

import numpy as np

from .errors import InvalidOptionError
from .wide import _P3_TO_XYZ, _SRGB_TO_XYZ, encode_srgb

_BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])
# XYZ -> cone-like responses for each chromatic adaptation transform:
#   Bradford: Lam (1985), linearised as in ICC.1 Annex E and Lindbloom's tables;
#   CAT02: CIE 159:2004 (CIECAM02), Moroney et al. (2002);
#   CAT16: Li et al., "Comprehensive color solutions: CAM16, CAT16, and CAM16-UCS" (2017);
#   von Kries: the Hunt-Pointer-Estevez cone fundamentals normalised to equal-energy white, as in Fairchild,
#   Color Appearance Models (3rd ed., 2013), eq. 9.5, and colour-science's "Von Kries".
CAT_MATRICES = {
    "bradford": _BRADFORD,
    "cat02": np.array([[0.7328, 0.4296, -0.1624], [-0.7036, 1.6975, 0.0061], [0.0030, 0.0136, 0.9834]]),
    "cat16": np.array([[0.401288, 0.650173, -0.051461], [-0.250268, 1.204414, 0.045854], [-0.002079, 0.048952, 0.953127]]),
    "von kries": np.array([[0.40024, 0.70760, -0.08081], [-0.22630, 1.16532, 0.04570], [0.0, 0.0, 0.91822]]),
}
ADAPTATIONS = tuple(CAT_MATRICES)
_D50 = np.array([0.9642, 1.0, 0.8249])      # the ICC profile connection space's white (ICC.1, 7.2.16)
_D65 = _SRGB_TO_XYZ.sum(1)


def _adaptation_name(method: str) -> str:
    name = str(method).lower().replace("_", " ").replace("-", " ")
    name = {"vonkries": "von kries", "von kries": "von kries"}.get(name, name)
    if name not in CAT_MATRICES:
        raise InvalidOptionError(f"unknown chromatic adaptation {method!r}: choose from {', '.join(ADAPTATIONS)}")
    return name


def adaptation_matrix(src_white, dst_white, method: str = "bradford") -> np.ndarray:
    """The 3x3 von Kries-type chromatic adaptation matrix taking XYZ seen under ``src_white`` to the
    corresponding XYZ under ``dst_white`` (whites as XYZ, any common scale).

    With M the transform's matrix ("bradford", "cat02", "cat16" or "von kries"; see ``CAT_MATRICES``), the
    cone-like responses of the two whites, ρ_s = M w_s and ρ_d = M w_d, are scaled channel by channel:

        A = M⁻¹ diag(ρ_d / ρ_s) M

    (complete adaptation, D = 1; the linear form of Bradford, as ICC profiles and LittleCMS use it).
    """
    m = CAT_MATRICES[_adaptation_name(method)]
    s, d = m @ np.asarray(src_white, dtype=float), m @ np.asarray(dst_white, dtype=float)
    return np.linalg.inv(m) @ np.diag(d / s) @ m


def _adapt(src_white: np.ndarray, dst_white: np.ndarray, method: str = "bradford") -> np.ndarray:
    """Chromatic adaptation matrix (XYZ under src_white -> XYZ under dst_white); Bradford by default."""
    return adaptation_matrix(src_white, dst_white, method)


_D50_TO_D65 = _adapt(_D50, _D65)


def _s15(data: bytes, offset: int, n: int) -> np.ndarray:
    return np.array(struct.unpack_from(f">{n}i", data, offset), dtype=float) / 65536


class _Curve:
    """A tone curve from a 'curv' or 'para' tag: encoded value in [0, 1] -> linear light."""

    params: tuple[float, ...] | None
    table: np.ndarray | None

    def __init__(self, data: bytes, offset: int):
        kind = data[offset:offset + 4]
        if kind == b"curv":
            (n,) = struct.unpack_from(">I", data, offset + 8)
            if n == 0:
                self.params, self.table = (1.0,), None
            elif n == 1:
                (g,) = struct.unpack_from(">H", data, offset + 12)
                if g == 0:
                    raise ValueError("a tone curve has a gamma of 0")
                self.params, self.table = (g / 256,), None
            else:
                self.table = np.array(struct.unpack_from(f">{n}H", data, offset + 12), dtype=float) / 65535
                self.params = None
        elif kind == b"para":
            (fn,) = struct.unpack_from(">H", data, offset + 8)
            count = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}.get(fn)
            if count is None:
                raise ValueError(f"unknown parametric curve type {fn}")
            p = _s15(data, offset + 12, count)
            g, a, b, c, d, e, f = (list(p) + [0.0] * 7)[:7]
            if not g > 0:   # Y = X^g with g <= 0 is infinite (or undefined) at black
                raise ValueError(f"a tone curve has a gamma of {g}, not a positive number")
            if fn in (1, 2) and a == 0:
                raise ValueError("a tone curve's threshold -b/a divides by zero")
            if fn == 0:
                self.params = (g,)
            elif fn == 1:     # Y = (aX + b)^g for X >= -b/a, else 0
                self.params = (g, a, b, 0.0, -b / a, 0.0, 0.0)
            elif fn == 2:     # Y = (aX + b)^g + c for X >= -b/a, else c
                self.params = (g, a, b, 0.0, -b / a, c, c)
            elif fn == 3:     # Y = (aX + b)^g for X >= d, else cX
                self.params = (g, a, b, c, d, 0.0, 0.0)
            else:             # Y = (aX + b)^g + e for X >= d, else cX + f
                self.params = (g, a, b, c, d, e, f)
            self.table = None
        else:
            raise ValueError(f"unsupported curve type {kind!r}")

    def __call__(self, x: np.ndarray) -> np.ndarray:
        """Encoded -> linear. Values beyond [0, 1] (extended encodings) mirror about 0, like extended sRGB."""
        sign, x = np.sign(x), np.abs(x)
        if self.table is not None:
            t = self.table
            y = np.interp(np.minimum(x, 1) * (len(t) - 1), np.arange(len(t)), t)
            return sign * y
        assert self.params is not None
        if len(self.params) == 1:
            return sign * x ** self.params[0]
        g, a, b, c, d, e, f = self.params
        return sign * np.where(x >= d, np.maximum(a * x + b, 0) ** g + e, c * x + f)


class MatrixProfile:
    """A matrix/TRC RGB profile: per-channel tone curves, then a matrix to XYZ (D50).

    ``adaptation`` is the chromatic adaptation from the connection space's D50 to sRGB's D65 (see
    ``adaptation_matrix``); Bradford, the default, is what LittleCMS uses."""

    def __init__(self, data: bytes, adaptation: str = "bradford"):
        if len(data) < 132 or data[36:40] != b"acsp":
            raise ValueError("not an ICC profile")
        if data[16:20] != b"RGB " or data[20:24] != b"XYZ ":
            raise ValueError("not an RGB profile with an XYZ connection space")
        (count,) = struct.unpack_from(">I", data, 128)
        tags = {}
        for i in range(count):
            sig, off, size = struct.unpack_from(">4sII", data, 132 + 12 * i)
            if off + size > len(data):
                raise ValueError("a tag runs past the end of the profile")
            tags[sig] = off
        need = [b"rXYZ", b"gXYZ", b"bXYZ", b"rTRC", b"gTRC", b"bTRC"]
        if not all(t in tags for t in need) or b"A2B0" in tags:
            raise ValueError("not a matrix/TRC profile")
        cols = []
        for t in need[:3]:
            if data[tags[t]:tags[t] + 4] != b"XYZ ":
                raise ValueError("a colorant tag is not XYZ")
            cols.append(_s15(data, tags[t] + 8, 3))
        self.matrix = np.column_stack(cols)                       # linear RGB -> XYZ (D50)
        if not np.all(np.isfinite(self.matrix)) or abs(np.linalg.det(self.matrix)) < 1e-6:
            raise ValueError("the profile's colorants are degenerate")
        self.curves = [_Curve(data, tags[t]) for t in need[3:]]
        # linear RGB -> linear sRGB, through XYZ D50 -> D65, as relative colorimetric does
        cat = _D50_TO_D65 if adaptation == "bradford" else _adapt(_D50, _D65, adaptation)
        self.to_linear_srgb = np.linalg.solve(_SRGB_TO_XYZ, cat @ self.matrix)

    def linear(self, rgb: np.ndarray) -> np.ndarray:
        """Encoded values (..., 3) -> the profile's linear RGB."""
        return np.stack([c(rgb[..., i]) for i, c in enumerate(self.curves)], -1)

    def to_srgb(self, rgb: np.ndarray) -> np.ndarray:
        """Encoded values (..., 3) in this profile -> extended sRGB, not clipped."""
        return encode_srgb(self.linear(np.asarray(rgb, dtype=float)) @ self.to_linear_srgb.T)

    def is_srgb(self, tol: float = 2e-3) -> bool:
        """Whether converting with this profile leaves sRGB values (nearly) as they are."""
        x = np.linspace(0, 1, 18)
        grid = np.stack(np.meshgrid(x, x, x), -1).reshape(-1, 3)
        return bool(np.abs(self.to_srgb(grid) - grid).max() < tol)


def matrix_profile(data: bytes, adaptation: str = "bradford") -> MatrixProfile | None:
    """The profile as matrices and curves, or ``None`` if it isn't a readable matrix/TRC RGB profile.

    ``adaptation`` is the chromatic adaptation from D50 to D65 (``adaptation_matrix``); an unknown one raises
    ``InvalidOptionError`` (a ``ValueError``)."""
    adaptation = _adaptation_name(adaptation)
    try:
        return MatrixProfile(data, adaptation)
    except (ValueError, struct.error, ZeroDivisionError, np.linalg.LinAlgError):
        return None


# --- writing --------------------------------------------------------------------------------------


def _xyz_tag(v) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(struct.pack(">i", round(float(c) * 65536)) for c in v)


def _mluc(text: str) -> bytes:
    body = text.encode("utf-16-be")
    return b"mluc\0\0\0\0" + struct.pack(">II", 1, 12) + b"enUS" + struct.pack(">II", len(body), 28) + body


def _pad(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


def display_p3_profile() -> bytes:
    """An ICC v4 Display P3 profile (D65 white, sRGB tone curve), for embedding in saved pictures.

    Matrix/TRC, as Apple's own Display P3 profile is: the colorants are the P3 primaries adapted to the
    D50 connection space with Bradford, with a 'chad' tag recording that adaptation, and the tone curve
    is sRGB's, written as a parametric curve."""
    chad = np.linalg.inv(_D50_TO_D65)   # adaptation from the D65 white to the D50 connection space
    colorants = chad @ _P3_TO_XYZ
    curve = b"para\0\0\0\0" + struct.pack(">HH", 3, 0) + b"".join(
        struct.pack(">i", round(v * 65536)) for v in (2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045))
    tags = [
        (b"desc", _mluc("Display P3")),
        (b"cprt", _mluc("No copyright, use freely")),
        (b"wtpt", _xyz_tag(_D50)),
        (b"chad", b"sf32\0\0\0\0" + b"".join(struct.pack(">i", round(float(v) * 65536)) for v in chad.reshape(-1))),
        (b"rXYZ", _xyz_tag(colorants[:, 0])),
        (b"gXYZ", _xyz_tag(colorants[:, 1])),
        (b"bXYZ", _xyz_tag(colorants[:, 2])),
        (b"rTRC", curve),
        (b"gTRC", curve),
        (b"bTRC", curve),
    ]
    offset = 128 + 4 + 12 * len(tags)
    table, data, seen = b"", b"", {}
    for sig, body in tags:
        if body in seen:   # the three curves share one copy, as profiles usually do
            table += sig + struct.pack(">II", *seen[body])
            continue
        seen[body] = (offset + len(data), len(body))
        table += sig + struct.pack(">II", offset + len(data), len(body))
        data += _pad(body)
    size = offset + len(data)
    header = (struct.pack(">I", size) + b"\0\0\0\0" + struct.pack(">I", 0x04400000) + b"mntrRGB XYZ "
              + b"\0" * 12 + b"acsp" + b"\0" * 4 + b"\0" * 4 + b"\0" * 8 + b"\0" * 8 + struct.pack(">I", 0)
              + b"".join(struct.pack(">i", round(float(c) * 65536)) for c in _D50) + b"\0" * 4)
    header += b"\0" * (128 - len(header))
    return header + struct.pack(">I", len(tags)) + table + data
