"""Write a palette in formats that design and code tools read."""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from html import escape

import numpy as np


def to_hex(colour: Sequence[float]) -> str:
    """RGB floats in [0, 1] -> ``#rrggbb``."""
    return "#" + "".join(f"{int(round(float(np.clip(v, 0, 1)) * 255)):02x}" for v in colour)


def _rgb255(colour: Sequence[float]) -> list[int]:
    return [int(round(float(np.clip(v, 0, 1)) * 255)) for v in colour]


def _hex(colours, shares, name):
    return "\n".join(to_hex(c) for c in colours) + "\n"


def _json(colours, shares, name):
    rows = [{"hex": to_hex(c), "rgb": _rgb255(c), "share": round(float(s), 4)} for c, s in zip(colours, shares)]
    return json.dumps({"name": name, "colours": rows}, indent=2) + "\n"


def _css(colours, shares, name):
    lines = [f"  --{name}-{i}: {to_hex(c)};" for i, c in enumerate(colours, 1)]
    return ":root {\n" + "\n".join(lines) + "\n}\n"


def _scss(colours, shares, name):
    return "".join(f"${name}-{i}: {to_hex(c)};\n" for i, c in enumerate(colours, 1))


def _tailwind(colours, shares, name):
    shades = {str(i): to_hex(c) for i, c in enumerate(colours, 1)}
    return json.dumps({name: shades}, indent=2) + "\n"


def _gpl(colours, shares, name):
    lines = ["GIMP Palette", f"Name: {name}", "Columns: 0", "#"]
    lines += ["{:3d} {:3d} {:3d}\t{}".format(*_rgb255(c), to_hex(c)) for c in colours]
    return "\n".join(lines) + "\n"


def _svg(colours, shares, name, width=600, height=120):
    rects, x = [], 0.0
    for c, s in zip(colours, shares):
        w = width * float(s)
        rects.append(f'  <rect x="{x:.2f}" y="0" width="{w:.2f}" height="{height}" fill="{to_hex(c)}"/>')
        x += w
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}">\n  <title>{escape(name)}</title>\n' + "\n".join(rects) + "\n</svg>\n")


FORMATS: dict[str, Callable] = {
    "hex": _hex,
    "json": _json,
    "css": _css,
    "scss": _scss,
    "tailwind": _tailwind,
    "gpl": _gpl,
    "svg": _svg,
}

# File extensions that pick a format when --format is not given.
EXTENSIONS = {".txt": "hex", ".json": "json", ".css": "css", ".scss": "scss", ".gpl": "gpl", ".svg": "svg"}


def export(colours, shares=None, fmt: str = "hex", name: str = "palette") -> str:
    """Render a palette as text in ``fmt`` (one of :data:`FORMATS`)."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")
    colours = np.asarray(colours, dtype=float)
    if shares is None:
        shares = np.full(len(colours), 1 / len(colours))
    return FORMATS[fmt](colours, np.asarray(shares, dtype=float), name)
