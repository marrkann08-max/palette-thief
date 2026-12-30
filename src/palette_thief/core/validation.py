"""Checking what callers pass in: pictures, palette colours and masks."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidImageError, InvalidOptionError, InvalidPaletteError


def _as_image(img) -> tuple[np.ndarray, np.ndarray | None]:
    """Split an image into float RGB (h, w, 3) and alpha (h, w), or ``None`` if it has no alpha.

    Accepts grey (h, w), grey + alpha (h, w, 2), RGB (h, w, 3) and RGBA (h, w, 4).
    Integer arrays (8- or 16-bit) are scaled to [0, 1] and must not be negative; float arrays must already be in
    [0, 1], except a ``WideImage`` (extended sRGB), whose colours may go beyond it. Other data types (complex numbers,
    strings, objects) are refused.
    """
    from ..wide import _RANGE, WideImage

    lo_ok, hi_ok = _RANGE if isinstance(img, WideImage) else (0.0, 1.0)
    arr = np.asarray(img)
    if arr.size == 0:
        raise InvalidImageError("the image is empty")
    if arr.ndim == 2:
        arr = arr[..., None]
    if arr.ndim != 3 or arr.shape[-1] not in (1, 2, 3, 4):
        raise InvalidImageError(f"expected an image of shape (height, width), (height, width, 3) or (height, width, 4), got {arr.shape}")
    if arr.dtype == bool:
        arr = arr.astype(float)
    elif np.issubdtype(arr.dtype, np.integer):
        if np.issubdtype(arr.dtype, np.signedinteger) and arr.min() < 0:
            raise InvalidImageError("integer images cannot have negative values")
        arr = arr / float(np.iinfo(arr.dtype).max)
    elif not np.issubdtype(arr.dtype, np.floating):
        raise InvalidImageError(f"unsupported image data type {arr.dtype}: pass whole numbers (such as uint8 or uint16) "
                                "or floats in [0, 1]")
    else:
        arr = arr.astype(float, copy=False)   # float64 input is used as it is, not copied
        lo, hi = arr.min(), arr.max()
        if not (np.isfinite(lo) and np.isfinite(hi)):
            raise InvalidImageError("the image contains NaN or infinite values")
        if lo < lo_ok - 1e-6 or hi > hi_ok + 1e-6:
            raise InvalidImageError("float images must have values in [0, 1]; pass 0-255 images as uint8 "
                             "(or a picture with colours beyond sRGB as a WideImage)")
        if lo < lo_ok or hi > hi_ok:
            arr = np.clip(arr, lo_ok, hi_ok)
    colour = arr[..., :-1] if arr.shape[-1] in (2, 4) else arr
    alpha = arr[..., -1] if arr.shape[-1] in (2, 4) else None
    if colour.shape[-1] == 1:
        colour = np.repeat(colour, 3, -1)
    return colour, alpha


def _check_image(img: np.ndarray) -> np.ndarray:
    return _as_image(img)[0]


def _check_colours(colours) -> np.ndarray:
    """Palette colours as (n, 3) floats: in [0, 1], or within a ``WideImage``'s range for a wide palette."""
    from ..wide import _RANGE, WideImage

    lo, hi = _RANGE if isinstance(colours, WideImage) else (0.0, 1.0)
    colours = np.asarray(colours, dtype=float)
    if colours.ndim != 2 or colours.shape[1] != 3 or len(colours) == 0:
        raise InvalidPaletteError(f"expected palette colours of shape (n, 3), got {colours.shape}")
    if not np.isfinite(colours).all() or colours.min() < lo or colours.max() > hi:
        raise InvalidPaletteError("palette colours must be RGB floats in [0, 1] (or a WideImage, from palette(..., gamut='p3'))")
    return colours


def _check_mask(mask, h: int, w: int) -> np.ndarray:
    m = np.asarray(mask, dtype=np.float32)
    if m.shape != (h, w):
        raise InvalidOptionError(f"mask must have the picture's height and width, {(h, w)}, got {m.shape}")
    if not np.isfinite(m).all() or m.min() < 0 or m.max() > 1:
        raise InvalidOptionError("mask values must be between 0 (leave as it is) and 1 (repaint fully)")
    return m
