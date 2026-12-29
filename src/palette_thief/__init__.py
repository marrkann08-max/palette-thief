"""Palette Thief: steal the colours of one picture and repaint another with them.

>>> from palette_thief import load_image, palette, transfer
>>> colours, shares = palette(load_image("sunset.jpg"), k=6)
"""
from importlib.metadata import PackageNotFoundError, version

from .core import (
    TransferPlan,
    choose_k,
    ciede2000,
    colour_mask,
    delta_e,
    guided_filter,
    kmeans,
    lab_to_rgb,
    oklab_to_rgb,
    palette,
    plan_transfer,
    posterise,
    rgb_to_lab,
    rgb_to_oklab,
    transfer,
    transfer_frames,
    transport_plan,
)
from .design import best_text_colour, contrast_ratio, contrast_table, harmonies, readable, relative_luminance
from .export import FORMATS, export, to_ase, to_hex
from .imageio import load_frames, load_image, save_frames, save_image

try:
    __version__ = version("palette-thief")
except PackageNotFoundError:  # running from a source checkout without installing
    __version__ = "0.0.0"

__all__ = [
    "FORMATS",
    "TransferPlan",
    "__version__",
    "best_text_colour",
    "choose_k",
    "ciede2000",
    "colour_mask",
    "contrast_ratio",
    "contrast_table",
    "delta_e",
    "export",
    "guided_filter",
    "harmonies",
    "kmeans",
    "lab_to_rgb",
    "load_frames",
    "load_image",
    "oklab_to_rgb",
    "palette",
    "plan_transfer",
    "posterise",
    "readable",
    "relative_luminance",
    "rgb_to_lab",
    "rgb_to_oklab",
    "save_frames",
    "save_image",
    "to_ase",
    "to_hex",
    "transfer",
    "transfer_frames",
    "transport_plan",
]
