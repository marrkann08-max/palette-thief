"""Pictures of where a palette's colours lie: the CIE 1931 chromaticity diagram, and an OKLCh hue wheel, as SVG.

``gamut_svg`` plots colours by their chromaticity (x, y) in the CIE 1931 xy diagram,

    x = X / (X + Y + Z),    y = Y / (X + Y + Z),

inside the spectral locus (the chromaticities of monochromatic light, 380-780 nm, closed by the line of
purples), with the triangles of the sRGB and Display P3 primaries and the D65 white point. A colour outside
the sRGB triangle is one sRGB can't show. Lightness is not shown: a colour and a darker one of the same hue
and saturation land on the same point.

``hue_wheel_svg`` plots colours by hue and chroma in OKLCh (Ottosson's OKLab in polar form,
C = sqrt(a² + b²), h = atan2(b, a)): hue as the angle, counter-clockwise from the +a axis (pinkish red), and
chroma as the distance from the centre, so greys sit in the middle and the most colourful colours at the rim.

The spectral locus comes from the CIE 1931 2° standard observer's colour-matching functions, tabulated
below every 5 nm from 380 to 780 nm as published in CIE 015:2018 *Colorimetry*, 4th ed., Table 6 (the
same values as the CVRL database, cvrl.org, and colour-science's ``MSDS_CMFS``).
"""
from __future__ import annotations

from html import escape

import numpy as np

from .core import _M, _as_image, oklab_to_rgb, rgb_to_oklab, sample_pixels
from .errors import InvalidPaletteError
from .wide import _P3_PRIMARIES, WideImage, decode_srgb

__all__ = ["WAVELENGTHS", "CMFS_1931", "spectral_locus", "chromaticity", "oklch", "gamut_svg", "hue_wheel_svg"]

WAVELENGTHS = np.arange(380, 781, 5)
# x̄(λ), ȳ(λ), z̄(λ) for λ = 380, 385, ..., 780 nm (CIE 015:2018, Table 6).
CMFS_1931 = np.array([
    0.001368, 3.9e-05, 0.00645, 0.002236, 6.4e-05, 0.01055, 0.004243, 0.00012, 0.02005, 0.00765, 0.000217, 0.03621,
    0.01431, 0.000396, 0.06785, 0.02319, 0.00064, 0.1102, 0.04351, 0.00121, 0.2074, 0.07763, 0.00218, 0.3713,
    0.13438, 0.004, 0.6456, 0.21477, 0.0073, 1.03905, 0.2839, 0.0116, 1.3856, 0.3285, 0.01684, 1.62296,
    0.34828, 0.023, 1.74706, 0.34806, 0.0298, 1.7826, 0.3362, 0.038, 1.77211, 0.3187, 0.048, 1.7441,
    0.2908, 0.06, 1.6692, 0.2511, 0.0739, 1.5281, 0.19536, 0.09098, 1.28764, 0.1421, 0.1126, 1.0419,
    0.09564, 0.13902, 0.81295, 0.05795, 0.1693, 0.6162, 0.03201, 0.20802, 0.46518, 0.0147, 0.2586, 0.3533,
    0.0049, 0.323, 0.272, 0.0024, 0.4073, 0.2123, 0.0093, 0.503, 0.1582, 0.0291, 0.6082, 0.1117,
    0.06327, 0.71, 0.07825, 0.1096, 0.7932, 0.05725, 0.1655, 0.862, 0.04216, 0.22575, 0.91485, 0.02984,
    0.2904, 0.954, 0.0203, 0.3597, 0.9803, 0.0134, 0.43345, 0.99495, 0.00875, 0.51205, 1.0, 0.00575,
    0.5945, 0.995, 0.0039, 0.6784, 0.9786, 0.00275, 0.7621, 0.952, 0.0021, 0.8425, 0.9154, 0.0018,
    0.9163, 0.87, 0.00165, 0.9786, 0.8163, 0.0014, 1.0263, 0.757, 0.0011, 1.0567, 0.6949, 0.001,
    1.0622, 0.631, 0.0008, 1.0456, 0.5668, 0.0006, 1.0026, 0.503, 0.00034, 0.9384, 0.4412, 0.00024,
    0.85445, 0.381, 0.00019, 0.7514, 0.321, 0.0001, 0.6424, 0.265, 5e-05, 0.5419, 0.217, 3e-05,
    0.4479, 0.175, 2e-05, 0.3608, 0.1382, 1e-05, 0.2835, 0.107, 0.0, 0.2187, 0.0816, 0.0,
    0.1649, 0.061, 0.0, 0.1212, 0.04458, 0.0, 0.0874, 0.032, 0.0, 0.0636, 0.0232, 0.0,
    0.04677, 0.017, 0.0, 0.0329, 0.01192, 0.0, 0.0227, 0.00821, 0.0, 0.01584, 0.005723, 0.0,
    0.0113592, 0.004102, 0.0, 0.00811092, 0.002929, 0.0, 0.00579035, 0.002091, 0.0, 0.00410946, 0.001484, 0.0,
    0.00289933, 0.001047, 0.0, 0.00204919, 0.00074, 0.0, 0.00143997, 0.00052, 0.0, 0.000999949, 0.0003611, 0.0,
    0.000690079, 0.0002492, 0.0, 0.000476021, 0.0001719, 0.0, 0.000332301, 0.00012, 0.0, 0.000234826, 8.48e-05, 0.0,
    0.00016615, 6e-05, 0.0, 0.000117413, 4.24e-05, 0.0, 8.30753e-05, 3e-05, 0.0, 5.87065e-05, 2.12e-05, 0.0,
    4.15099e-05, 1.499e-05, 0.0,
]).reshape(-1, 3)

_SRGB_PRIMARIES = np.array([[0.640, 0.330], [0.300, 0.600], [0.150, 0.060]])
_D65 = np.array([0.3127, 0.3290])
_LABELLED = (460, 480, 490, 500, 520, 540, 560, 580, 600, 620, 700)


def spectral_locus() -> np.ndarray:
    """The chromaticities (x, y) of monochromatic light at ``WAVELENGTHS``, shape (81, 2)."""
    return CMFS_1931[:, :2] / CMFS_1931.sum(1, keepdims=True)


def chromaticity(rgb) -> np.ndarray:
    """(Extended) sRGB colours (..., 3) -> CIE 1931 chromaticity (x, y), shape (..., 2). Black, which has
    none, gets D65's."""
    xyz = decode_srgb(np.asarray(rgb, dtype=float)) @ _M.T
    total = xyz.sum(-1, keepdims=True)
    safe = np.where(np.abs(total) > 1e-12, total, 1.0)
    return np.where(np.abs(total) > 1e-12, xyz[..., :2] / safe, _D65)


def _hex(rgb) -> str:
    r, g, b = (int(round(v * 255)) for v in np.clip(np.asarray(rgb, dtype=float), 0, 1))
    return f"#{r:02x}{g:02x}{b:02x}"


def _colours(colours, shares):
    wide = isinstance(colours, WideImage)
    colours = np.asarray(colours, dtype=float)
    if colours.ndim != 2 or colours.shape[1] != 3 or not len(colours) or not np.isfinite(colours).all():
        raise InvalidPaletteError(f"expected palette colours of shape (n, 3), got {colours.shape}")
    lo, hi = (-1.0, 2.0) if wide else (0.0, 1.0)
    if colours.min() < lo - 1e-9 or colours.max() > hi + 1e-9:
        raise InvalidPaletteError("palette colours must be RGB floats in [0, 1] (or a WideImage)")
    if shares is None:
        shares = np.full(len(colours), 1 / len(colours))
    shares = np.asarray(shares, dtype=float)
    if shares.shape != (len(colours),) or not np.isfinite(shares).all() or shares.min() < 0:
        raise InvalidPaletteError("shares must be one non-negative number per colour")
    return colours, shares


def _samples(image, samples: int, seed: int) -> np.ndarray:
    if image is None or samples <= 0:
        return np.zeros((0, 3))
    _as_image(image)   # checks it
    return sample_pixels(image, samples, seed)


def _f(v) -> str:
    return f"{float(v):.2f}"


def gamut_svg(colours, shares=None, image=None, samples: int = 1500, seed: int = 0, size: int = 560) -> str:
    """An SVG of the palette ``colours`` (n, 3) in the CIE 1931 xy chromaticity diagram, with the spectral
    locus, the sRGB and Display P3 gamuts and the D65 white point. Each colour is a dot in its own colour,
    its area following ``shares`` if given. With ``image``, up to ``samples`` of its pixels (chosen with
    ``seed``) are shown as small dots behind the palette.

    The plot spans x from 0 to 0.8 and y from 0 to 0.9; every dot carries its chromaticity in ``data-x`` and
    ``data-y`` attributes."""
    colours, shares = _colours(colours, shares)
    pad, w = 48.0, float(size)
    h = w * 0.9 / 0.8

    def at(xy):
        xy = np.asarray(xy, dtype=float)
        return pad + xy[..., 0] / 0.8 * w, pad + (0.9 - xy[..., 1]) / 0.9 * h

    def points(xy):
        px, py = at(xy)
        return " ".join(f"{_f(a)},{_f(b)}" for a, b in zip(px, py))

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_f(w + 2 * pad)} {_f(h + 2 * pad)}" '
           f'width="{_f(w + 2 * pad)}" height="{_f(h + 2 * pad)}" font-family="sans-serif" font-size="11">',
           "<title>Palette in the CIE 1931 xy chromaticity diagram</title>",
           f'<rect x="0" y="0" width="{_f(w + 2 * pad)}" height="{_f(h + 2 * pad)}" fill="#ffffff"/>']
    for t in np.round(np.arange(0, 0.81, 0.1), 1):   # grid and labels
        x0, _ = at([t, 0])
        out.append(f'<line class="grid" x1="{_f(x0)}" y1="{_f(pad)}" x2="{_f(x0)}" y2="{_f(pad + h)}" stroke="#eeeeee"/>')
        out.append(f'<text x="{_f(x0)}" y="{_f(pad + h + 16)}" text-anchor="middle" fill="#666666">{t:g}</text>')
    for t in np.round(np.arange(0, 0.91, 0.1), 1):
        _, y0 = at([0, t])
        out.append(f'<line class="grid" x1="{_f(pad)}" y1="{_f(y0)}" x2="{_f(pad + w)}" y2="{_f(y0)}" stroke="#eeeeee"/>')
        out.append(f'<text x="{_f(pad - 8)}" y="{_f(y0 + 4)}" text-anchor="end" fill="#666666">{t:g}</text>')
    out.append(f'<text x="{_f(pad + w / 2)}" y="{_f(pad + h + 34)}" text-anchor="middle">x</text>')
    out.append(f'<text x="{_f(pad - 34)}" y="{_f(pad + h / 2)}" text-anchor="middle">y</text>')
    locus = spectral_locus()
    out.append(f'<polygon id="spectral-locus" points="{points(locus)}" fill="#fafafa" stroke="#333333" stroke-width="1.2"/>')
    for wl in _LABELLED:
        px, py = at(locus[(wl - 380) // 5])
        out.append(f'<text class="wavelength" x="{_f(px + 5)}" y="{_f(py - 3)}" fill="#555555" font-size="9">{wl}</text>')
    out.append(f'<polygon id="display-p3" points="{points(_P3_PRIMARIES)}" fill="none" stroke="#d1495b" stroke-width="1.2" '
               'stroke-dasharray="5 3"/>')
    out.append(f'<polygon id="srgb" points="{points(_SRGB_PRIMARIES)}" fill="none" stroke="#333333" stroke-width="1.2"/>')
    for px_ in _samples(image, samples, seed):
        cx, cy = at(chromaticity(px_))
        x, y = chromaticity(px_)
        out.append(f'<circle class="sample" cx="{_f(cx)}" cy="{_f(cy)}" r="1.6" fill="{_hex(px_)}" fill-opacity="0.6" '
                   f'data-x="{x:.5f}" data-y="{y:.5f}"/>')
    dx, dy = at(_D65)
    out.append(f'<circle id="d65" cx="{_f(dx)}" cy="{_f(dy)}" r="3" fill="none" stroke="#000000"/>')
    out.append(f'<text x="{_f(dx + 6)}" y="{_f(dy + 12)}">D65</text>')
    biggest = shares.max() if shares.max() > 0 else 1.0
    for i in np.argsort(-shares, kind="stable"):
        c = colours[i]
        x, y = chromaticity(c)
        cx, cy = at([x, y])
        r = 4 + 8 * np.sqrt(shares[i] / biggest)
        out.append(f'<circle class="swatch" cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="{_hex(c)}" stroke="#000000" '
                   f'data-x="{x:.5f}" data-y="{y:.5f}" data-hex="{_hex(c)}"><title>{escape(_hex(c))} '
                   f'x={x:.4f} y={y:.4f}</title></circle>')
    lx = pad + w - 130
    out.append(f'<line x1="{_f(lx)}" y1="{_f(pad + 10)}" x2="{_f(lx + 24)}" y2="{_f(pad + 10)}" stroke="#333333"/>'
               f'<text x="{_f(lx + 30)}" y="{_f(pad + 14)}">sRGB</text>')
    out.append(f'<line x1="{_f(lx)}" y1="{_f(pad + 28)}" x2="{_f(lx + 24)}" y2="{_f(pad + 28)}" stroke="#d1495b" '
               f'stroke-dasharray="5 3"/><text x="{_f(lx + 30)}" y="{_f(pad + 32)}">Display P3</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


_WHEEL_CHROMA = 0.4   # OKLCh chroma at the rim: beyond Display P3's most colourful colours (about 0.37)


def oklch(rgb) -> np.ndarray:
    """(Extended) sRGB (..., 3) -> OKLCh: lightness L (0-1), chroma C, hue h in degrees [0, 360)."""
    ok = rgb_to_oklab(np.asarray(rgb, dtype=float))
    return np.stack([ok[..., 0], np.hypot(ok[..., 1], ok[..., 2]), np.degrees(np.arctan2(ok[..., 2], ok[..., 1])) % 360], -1)


def hue_wheel_svg(colours, shares=None, image=None, samples: int = 1500, seed: int = 0, size: int = 480) -> str:
    """An SVG of the palette ``colours`` (n, 3) on an OKLCh hue/chroma wheel: hue as the angle (0° along +a,
    counter-clockwise), chroma as the distance from the centre, the rim at chroma 0.4. Rings mark chroma
    0.1, 0.2 and 0.3, and a band of hues runs round the outside. Each colour is a dot in its own colour, its
    area following ``shares``; with ``image``, up to ``samples`` of its pixels are shown behind. Every dot
    carries ``data-l``, ``data-c`` and ``data-h``."""
    colours, shares = _colours(colours, shares)
    pad = 30.0
    radius = size / 2 - pad
    cx0 = cy0 = size / 2

    def at(c, h):
        a = np.radians(h)
        return cx0 + c / _WHEEL_CHROMA * radius * np.cos(a), cy0 - c / _WHEEL_CHROMA * radius * np.sin(a)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
           'font-family="sans-serif" font-size="11">', "<title>Palette on an OKLCh hue and chroma wheel</title>",
           f'<rect x="0" y="0" width="{size}" height="{size}" fill="#ffffff"/>']
    for k in range(36):   # the hue band: OKLCh L = 0.75, C = 0.12, each 10° wedge
        h0, h1 = k * 10, (k + 1) * 10
        mid = np.radians(h0 + 5)
        rgb = oklab_to_rgb(np.array([0.75, 0.12 * np.cos(mid), 0.12 * np.sin(mid)]))
        r_in, r_out = radius + 4, radius + 14
        p = [at(_WHEEL_CHROMA * r_in / radius, h0), at(_WHEEL_CHROMA * r_out / radius, h0),
             at(_WHEEL_CHROMA * r_out / radius, h1), at(_WHEEL_CHROMA * r_in / radius, h1)]
        out.append(f'<polygon class="hue-band" points="{" ".join(f"{_f(a)},{_f(b)}" for a, b in p)}" fill="{_hex(rgb)}"/>')
    for c in (0.1, 0.2, 0.3, 0.4):
        out.append(f'<circle class="ring" cx="{_f(cx0)}" cy="{_f(cy0)}" r="{_f(c / _WHEEL_CHROMA * radius)}" fill="none" '
                   f'stroke="#dddddd"/>')
        out.append(f'<text x="{_f(cx0 + 3)}" y="{_f(cy0 - c / _WHEEL_CHROMA * radius + 11)}" fill="#999999" font-size="9">{c:g}</text>')
    for h in range(0, 360, 30):
        x, y = at(_WHEEL_CHROMA, h)
        out.append(f'<line class="spoke" x1="{_f(cx0)}" y1="{_f(cy0)}" x2="{_f(x)}" y2="{_f(y)}" stroke="#f0f0f0"/>')
    for px_ in _samples(image, samples, seed):
        lv, c, h = oklch(px_)
        x, y = at(min(c, _WHEEL_CHROMA * 1.05), h)
        out.append(f'<circle class="sample" cx="{_f(x)}" cy="{_f(y)}" r="1.6" fill="{_hex(px_)}" fill-opacity="0.6" '
                   f'data-l="{lv:.4f}" data-c="{c:.4f}" data-h="{h:.2f}"/>')
    biggest = shares.max() if shares.max() > 0 else 1.0
    for i in np.argsort(-shares, kind="stable"):
        lv, c, h = oklch(colours[i])
        x, y = at(min(c, _WHEEL_CHROMA * 1.05), h)
        r = 5 + 9 * np.sqrt(shares[i] / biggest)
        hx = _hex(colours[i])
        out.append(f'<circle class="swatch" cx="{_f(x)}" cy="{_f(y)}" r="{_f(r)}" fill="{hx}" stroke="#000000" '
                   f'data-l="{lv:.4f}" data-c="{c:.4f}" data-h="{h:.2f}" data-hex="{hx}"><title>{escape(hx)} '
                   f'L={lv:.3f} C={c:.3f} h={h:.1f}</title></circle>')
    out.append("</svg>")
    return "\n".join(out) + "\n"
