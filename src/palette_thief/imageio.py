"""Reading and writing images as float RGB arrays."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .scenes import SCENES

SCENE_PREFIX = "scene:"


def load_image(source: str | Path, max_side: int | None = None) -> np.ndarray:
    """Load an image file (or a demo scene such as ``"scene:sunset"``) as floats in [0, 1].

    ``max_side`` shrinks the image, keeping its proportions, so its longest side is at most that many pixels.
    """
    text = str(source)
    if text.startswith(SCENE_PREFIX):
        name = text[len(SCENE_PREFIX):]
        if name not in SCENES:
            raise ValueError(f"unknown scene {name!r}; choose from {', '.join(SCENES)}")
        img = Image.fromarray(to_uint8(SCENES[name]()))
    else:
        with Image.open(source) as opened:
            img = ImageOps.exif_transpose(opened).convert("RGB")
    if max_side and max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return np.asarray(img, dtype=float) / 255


def to_uint8(img: np.ndarray) -> np.ndarray:
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)


def save_image(img: np.ndarray, path: str | Path) -> None:
    """Save a float RGB image; the format comes from the file extension."""
    Image.fromarray(to_uint8(img)).save(path)
