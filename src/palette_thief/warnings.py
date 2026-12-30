"""Warnings and errors for pictures that can't be read exactly as they are.

Some files can only be read approximately: a colour profile that LittleCMS applies in 8 bits when the
picture was meant to keep colours beyond sRGB, a 16-bit picture Pillow decodes in 8 bits, a colour
profile that is damaged, a CMYK picture with no profile to say what its inks look like. By default
``load_image`` reads them anyway and says so with a ``PaletteThiefWarning``; with ``strict=True`` it
raises ``StrictModeError`` instead.

Silence the warnings with the standard ``warnings`` module::

    import warnings
    from palette_thief import PaletteThiefWarning

    warnings.simplefilter("ignore", PaletteThiefWarning)
"""
from __future__ import annotations

import warnings as _warnings

from .errors import PaletteThiefError

__all__ = ["PaletteThiefWarning", "StrictModeError"]


class PaletteThiefWarning(UserWarning):
    """A picture was read approximately: colours clipped, precision lost, or a profile ignored."""


class StrictModeError(PaletteThiefError, ValueError):
    """Raised by ``load_image(..., strict=True)`` where it would otherwise read a picture approximately."""


def fallback(message: str, strict: bool, stacklevel: int = 3) -> None:
    """Raise ``StrictModeError`` (strict) or warn with ``PaletteThiefWarning`` about an approximate read."""
    if strict:
        raise StrictModeError(message + " (strict=True; without it the picture is read anyway, with a warning)")
    _warnings.warn(message, PaletteThiefWarning, stacklevel=stacklevel)
