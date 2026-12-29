"""Reading and writing images as float RGB arrays."""
from __future__ import annotations

import io
import struct
import zlib
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import TypeVar

import numpy as np
from PIL import Image, ImageCms, ImageOps

from .scenes import SCENES

SCENE_PREFIX = "scene:"

# What Pillow's decoders raise on a damaged file besides OSError: found by fuzzing (tests/test_fuzz.py).
_DECODE_ERRORS = (struct.error, zlib.error, SyntaxError, EOFError, IndexError, KeyError, TypeError, ZeroDivisionError,
                  OverflowError, MemoryError, Image.DecompressionBombError)

F = TypeVar("F", bound=Callable)


def _readable(fn: F) -> F:
    """A damaged or hostile file raises OSError naming the file, whatever the decoder tripped over inside."""

    @wraps(fn)
    def wrapper(source, *args, **kwargs):
        try:
            return fn(source, *args, **kwargs)
        except _DECODE_ERRORS as e:
            raise OSError(f"could not read {source}: the file is damaged or not a picture ({type(e).__name__}: {e})") from e

    return wrapper  # type: ignore[return-value]

_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))


def _is_srgb(profile: ImageCms.ImageCmsProfile) -> bool:
    description = ImageCms.getProfileDescription(profile) or ""
    return "srgb" in description.lower().replace(" ", "")


def to_srgb(img: Image.Image, keep_alpha: bool = False) -> Image.Image:
    """Convert a picture to sRGB (RGB, or RGBA with ``keep_alpha``) using its embedded ICC colour profile.

    Pictures from cameras, phones and design tools are often in a wider colour space (Display P3, Adobe RGB,
    ProPhoto RGB) or in CMYK. Read as plain numbers, their colours come out duller or shifted, so a picture
    with a profile is converted to sRGB (relative colorimetric, the way browsers show it) before any colour
    maths. Pictures with no profile, or an sRGB one, are taken as sRGB already; so is a profile that cannot
    be read.
    """
    mode = "RGBA" if keep_alpha else "RGB"
    icc = img.info.get("icc_profile")
    if icc:
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            if not _is_srgb(source):
                if img.mode not in ("RGB", "RGBA", "CMYK"):
                    img = img.convert("RGBA" if keep_alpha else "RGB")
                alpha = img.getchannel("A") if img.mode == "RGBA" else None
                base = img.convert("RGB") if img.mode == "RGBA" else img
                out = ImageCms.profileToProfile(
                    base, source, _SRGB, renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC, outputMode="RGB"
                )
                assert out is not None
                if alpha is not None and keep_alpha:
                    out.putalpha(alpha)
                return out.convert(mode)
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass
    return img.convert(mode)


@_readable
def load_image(source: str | Path, max_side: int | None = None, alpha: bool = False) -> np.ndarray:
    """Load an image file (or a demo scene such as ``"scene:sunset"``) as floats in [0, 1], in sRGB.

    A picture with an embedded ICC colour profile (Display P3, Adobe RGB, CMYK, ...) is converted to sRGB
    first, so its colours are measured as they look; see ``to_srgb``.

    ``max_side`` shrinks the image, keeping its proportions, so its longest side is at most that many pixels.
    The result is RGB, shape (height, width, 3). With ``alpha=True``, a picture with transparency comes back
    as RGBA, shape (height, width, 4), so transparent pixels can be left out of the palette and kept in repaints.
    """
    text = str(source)
    if text.startswith(SCENE_PREFIX):
        name = text[len(SCENE_PREFIX):]
        if name not in SCENES:
            raise ValueError(f"unknown scene {name!r}; choose from {', '.join(SCENES)}")
        img = Image.fromarray(to_uint8(SCENES[name]()))
    else:
        with Image.open(source) as opened:
            img = ImageOps.exif_transpose(opened)
            transparent = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
            img = to_srgb(img, keep_alpha=alpha and transparent)
    if max_side and max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return np.asarray(img, dtype=float) / 255


def to_uint8(img: np.ndarray) -> np.ndarray:
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)


def save_image(img: np.ndarray, path: str | Path) -> None:
    """Save a float RGB or RGBA image; the format comes from the file extension.

    Formats without transparency (such as JPEG) get RGBA images flattened onto white.
    """
    out = Image.fromarray(to_uint8(img))
    if out.mode == "RGBA" and Path(path).suffix.lower() in (".jpg", ".jpeg", ".bmp"):
        flat = Image.new("RGB", out.size, (255, 255, 255))
        flat.paste(out, mask=out.getchannel("A"))
        out = flat
    out.save(path)


_FRAME_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


@_readable
def load_frames(source: str | Path, max_side: int | None = None) -> tuple[list[np.ndarray], dict]:
    """Every frame of an animated GIF, WebP or PNG, or every picture in a folder (sorted by name).

    Returns the frames as float RGB and a dict of what ``save_frames`` needs to write them back
    the same way (frame durations and looping).
    """
    path = Path(source)
    frames = []
    if path.is_dir():
        files = sorted(p for p in path.iterdir() if p.suffix.lower() in _FRAME_TYPES)
        if not files:
            raise ValueError(f"no pictures in {path}")
        frames = [load_image(f, max_side=max_side) for f in files]
        return frames, {"duration": [100] * len(frames), "loop": 0}
    durations = []
    with Image.open(path) as img:
        n = getattr(img, "n_frames", 1)
        for i in range(n):
            img.seek(i)
            frame = to_srgb(img.copy())
            if max_side and max(frame.size) > max_side:
                frame.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            frames.append(np.asarray(frame, dtype=float) / 255)
            durations.append(int(img.info.get("duration", 100)) or 100)
        loop = int(img.info.get("loop", 0))
    return frames, {"duration": durations, "loop": loop}


def save_frames(frames: list[np.ndarray], target: str | Path, info: dict | None = None) -> None:
    """Write frames as an animation (.gif, .webp or .png, by extension) or, for a folder, as numbered PNGs."""
    info = info or {"duration": [100] * len(frames), "loop": 0}
    path = Path(target)
    if path.suffix.lower() in (".gif", ".webp", ".png"):
        images = [Image.fromarray(to_uint8(f)) for f in frames]
        extra: dict = {"lossless": True} if path.suffix.lower() == ".webp" else {}
        images[0].save(path, save_all=True, append_images=images[1:], duration=info["duration"], loop=info["loop"], **extra)
        return
    path.mkdir(parents=True, exist_ok=True)
    width = max(4, len(str(len(frames))))
    for i, f in enumerate(frames, 1):
        save_image(f, path / f"frame-{i:0{width}d}.png")
