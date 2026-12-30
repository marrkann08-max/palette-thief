"""Write a palette in formats that design and code tools read."""
from __future__ import annotations

import json
import re
import struct
from collections.abc import Callable, Sequence
from html import escape

import numpy as np

from .errors import InvalidPaletteError, UnsupportedFormatError


def _fit_srgb(colours) -> np.ndarray:
    """Colours (..., 3) as they are; a wide palette's colours beyond sRGB gamut-mapped into it (keeping
    lightness and hue, as CSS Color 4 does), not clipped channel by channel."""
    if not _beyond_srgb(colours):
        return np.asarray(colours, dtype=float)
    from .core import rgb_to_lab
    from .wide import lab_to_wide

    return np.clip(lab_to_wide(rgb_to_lab(np.asarray(colours, dtype=float)), "srgb"), 0, 1)


def _beyond_srgb(colours) -> bool:
    """Whether a wide palette (a ``WideImage``) holds colours beyond sRGB. Plain arrays are taken as sRGB,
    with values outside [0, 1] clipped, as before."""
    from .wide import WideImage

    if not isinstance(colours, WideImage):
        return False
    c = np.asarray(colours, dtype=float)
    return bool(c.size) and (c.min() < -1e-6 or c.max() > 1 + 1e-6)


def to_hex(colour: Sequence[float] | np.ndarray) -> str:
    """RGB floats in [0, 1] -> ``#rrggbb``. A colour beyond sRGB (extended sRGB, from a wide palette)
    gets the nearest hex code, found by gamut mapping."""
    colour = _fit_srgb(colour)
    return "#" + "".join(f"{int(round(float(np.clip(v, 0, 1)) * 255)):02x}" for v in colour)


def _p3(colour) -> list[float]:
    from .wide import to_display_p3

    return [round(float(np.clip(v, 0, 1)), 4) for v in to_display_p3(np.asarray(colour, dtype=float))]


def _p3_css(colour) -> str:
    return "color(display-p3 " + " ".join(f"{v:g}" for v in _p3(colour)) + ")"


def _rgb255(colour: Sequence[float] | np.ndarray) -> list[int]:
    return [int(round(float(np.clip(v, 0, 1)) * 255)) for v in _fit_srgb(colour)]


def _slug(name: str) -> str:
    """The palette name as a CSS custom-property / SCSS variable name: ASCII letters, digits, '_' and '-' are
    kept and any other run of characters becomes one '-'; "palette" if no letter, digit or '_' is left. A name
    that is already such an identifier is kept as it is."""
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", str(name))
    return slug if re.search(r"[A-Za-z0-9_]", slug) else "palette"


def _one_line(name: str) -> str:
    """The name with line breaks and other control characters made spaces, for one-line headers (GPL's Name:)."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", str(name)).strip()


# Characters XML 1.0 does not allow: most control characters, lone surrogates, U+FFFE and U+FFFF.
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _xml_text(name: str) -> str:
    """The name escaped for XML text, without the characters XML 1.0 does not allow."""
    return escape(_NOT_XML.sub("", str(name)))


def _hex(colours, shares, name):
    return "\n".join(to_hex(c) for c in colours) + "\n"


def _json(colours, shares, name):
    wide = _beyond_srgb(colours)
    rows = []
    for c, s in zip(colours, shares):
        row = {"hex": to_hex(c), "rgb": _rgb255(_fit_srgb(c)), "share": round(float(s), 4)}
        if wide:
            row["display_p3"] = _p3(c)
        rows.append(row)
    return json.dumps({"name": name, "colours": rows}, indent=2) + "\n"


def _css(colours, shares, name):
    name = _slug(name)
    lines = [f"  --{name}-{i}: {to_hex(c)};" for i, c in enumerate(colours, 1)]
    css = ":root {\n" + "\n".join(lines) + "\n}\n"
    if _beyond_srgb(colours):   # wide-gamut screens get the real colours; others keep the hex fallback
        wide = [f"    --{name}-{i}: {_p3_css(c)};" for i, c in enumerate(colours, 1)]
        css += "\n@media (color-gamut: p3) {\n  :root {\n" + "\n".join(wide) + "\n  }\n}\n"
    return css


def _scss(colours, shares, name):
    name = _slug(name)
    if name[0].isdigit():   # a Sass variable name cannot start with a digit
        name = "palette-" + name
    return "".join(f"${name}-{i}: {to_hex(c)};\n" for i, c in enumerate(colours, 1))


def _tailwind(colours, shares, name):
    shades = {str(i): to_hex(c) for i, c in enumerate(colours, 1)}
    return json.dumps({name: shades}, indent=2) + "\n"


def _gpl(colours, shares, name):
    lines = ["GIMP Palette", f"Name: {_one_line(name)}", "Columns: 0", "#"]
    lines += ["{:3d} {:3d} {:3d}\t{}".format(*_rgb255(c), to_hex(c)) for c in colours]
    return "\n".join(lines) + "\n"


def _svg(colours, shares, name, width=600, height=120):
    # Bars are widths of the strip, so shares that don't add to 1 are scaled to (equal widths if all are 0).
    shares = np.asarray(shares, dtype=float)
    top = shares.max()
    shares = shares / top / (shares / top).sum() if top > 0 else np.full(len(shares), 1 / len(shares))
    rects, x = [], 0.0
    for c, s in zip(colours, shares):
        w = width * float(s)
        rects.append(f'  <rect x="{x:.2f}" y="0" width="{w:.2f}" height="{height}" fill="{to_hex(c)}"/>')
        x += w
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}">\n  <title>{_xml_text(name)}</title>\n' + "\n".join(rects) + "\n</svg>\n")


def _tokens(colours, shares, name):
    """W3C Design Tokens (DTCG 2025.10): a group of colour tokens, read by token tools such as
    Style Dictionary and Tokens Studio for Figma."""
    group: dict = {"$type": "color", "$description": f"Palette Thief palette: {name}"}
    wide = _beyond_srgb(colours)   # a wide palette is written in Display P3, with the nearest hex as fallback
    for i, (c, s) in enumerate(zip(colours, shares), 1):
        group[str(i)] = {
            "$value": ({"colorSpace": "display-p3", "components": _p3(c), "hex": to_hex(c)} if wide else
                       {"colorSpace": "srgb", "components": [round(float(np.clip(v, 0, 1)), 4) for v in c], "hex": to_hex(c)}),
            "$description": f"{float(s) * 100:.1f}% of the picture",
        }
    return json.dumps({name: group}, indent=2) + "\n"


FORMATS: dict[str, Callable] = {
    "hex": _hex,
    "json": _json,
    "css": _css,
    "scss": _scss,
    "tailwind": _tailwind,
    "gpl": _gpl,
    "svg": _svg,
    "tokens": _tokens,
}

# File extensions that pick a format when --format is not given.
EXTENSIONS = {".txt": "hex", ".json": "json", ".css": "css", ".scss": "scss", ".gpl": "gpl", ".svg": "svg",
              ".tokens.json": "tokens", ".ase": "ase"}


def _ase_text(text: str) -> bytes:
    data = (text + "\0").encode("utf-16-be")
    return struct.pack(">H", len(data) // 2) + data


def to_ase(colours, name: str = "palette") -> bytes:
    """Adobe Swatch Exchange (.ase) bytes: one named group of RGB swatches, for Photoshop,
    Illustrator, InDesign and other tools that read ASE."""
    colours = _fit_srgb(_check(colours)[0])
    blocks = []
    group = _ase_text(name)
    blocks.append(struct.pack(">HI", 0xC001, len(group)) + group)
    for c in colours:
        body = _ase_text(to_hex(c)) + b"RGB " + struct.pack(">3f", *(float(np.clip(v, 0, 1)) for v in c)) + struct.pack(">H", 2)
        blocks.append(struct.pack(">HI", 0x0001, len(body)) + body)
    blocks.append(struct.pack(">HI", 0xC002, 0))
    return b"ASEF" + struct.pack(">HHI", 1, 0, len(blocks)) + b"".join(blocks)


def export(colours, shares=None, fmt: str = "hex", name: str = "palette") -> str:
    """Render a palette as text in ``fmt`` (one of :data:`FORMATS`). For Adobe's binary ASE, see ``to_ase``."""
    if fmt not in FORMATS:
        raise UnsupportedFormatError(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")
    colours, shares = _check(colours, shares)
    return FORMATS[fmt](colours, shares, name)


def _check(colours, shares=None):
    """Palette colours (n, 3) and shares (n,), validated: finite, in range, one non-negative share per colour."""
    from .core import _check_colours
    from .wide import WideImage

    wide = isinstance(colours, WideImage)
    checked = _check_colours(colours)   # shape (n, 3), finite, in [0, 1] (or a wide palette's range)
    colours = WideImage(checked) if wide else checked
    if shares is None:
        return colours, np.full(len(colours), 1 / len(colours))
    shares = np.asarray(shares, dtype=float).reshape(-1)
    if len(shares) != len(colours):
        raise InvalidPaletteError(f"expected one share per colour: {len(colours)} colours but {len(shares)} shares")
    if not np.all(np.isfinite(shares)) or shares.min() < 0:
        raise InvalidPaletteError("shares must be finite and not negative")
    return colours, shares
