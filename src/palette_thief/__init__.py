"""Palette Thief: steal the colours of one picture and repaint another with them.

>>> from palette_thief import load_image, palette, transfer
>>> colours, shares = palette(load_image("sunset.jpg"), k=6)
"""
from importlib.metadata import PackageNotFoundError, version

from .core import (
    ciede2000,
    delta_e,
    guided_filter,
    kmeans,
    lab_to_rgb,
    oklab_to_rgb,
    palette,
    posterise,
    rgb_to_lab,
    rgb_to_oklab,
    transfer,
    transport_plan,
)
from .export import FORMATS, export, to_hex
from .imageio import load_image, save_image

try:
    __version__ = version("palette-thief")
except PackageNotFoundError:  # running from a source checkout without installing
    __version__ = "0.0.0"

__all__ = [
    "FORMATS",
    "__version__",
    "ciede2000",
    "delta_e",
    "export",
    "guided_filter",
    "transport_plan",
    "kmeans",
    "lab_to_rgb",
    "load_image",
    "oklab_to_rgb",
    "palette",
    "posterise",
    "rgb_to_lab",
    "rgb_to_oklab",
    "save_image",
    "to_hex",
    "transfer",
]
