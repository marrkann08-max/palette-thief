"""The exceptions Palette Thief raises, so callers can tell its errors apart from everything else.

Each one also subclasses the built-in exception the library raised before it had its own, so code that
catches ``ValueError`` or ``OSError`` keeps working::

    PaletteThiefError
    ├── InvalidImageError      (also ValueError)  a picture of the wrong shape, type or range
    ├── InvalidPaletteError    (also ValueError)  palette colours or shares that are not usable
    ├── UnsupportedFormatError (also ValueError)  a file or export format the library does not know
    ├── PlanFormatError        (also ValueError)  a saved transfer plan that cannot be read
    ├── InvalidOptionError     (also ValueError)  an option out of range or unknown (k, strength, match, a method name)
    ├── PluginError            (also RuntimeError) a plugin that failed to load or returned something unusable
    └── UnreadableFileError    (also OSError)     a file that is missing, damaged or not what it claims
        └── MissingFileError   (also FileNotFoundError) a picture file that does not exist
"""
from __future__ import annotations

__all__ = ["InvalidImageError", "InvalidOptionError", "InvalidPaletteError", "MissingFileError", "PaletteThiefError",
           "PlanFormatError", "PluginError", "UnreadableFileError", "UnsupportedFormatError"]


class PaletteThiefError(Exception):
    """The base of every exception Palette Thief raises on purpose."""


class InvalidImageError(PaletteThiefError, ValueError):
    """A picture that is empty, the wrong shape, or holds values out of range (or NaN)."""


class InvalidPaletteError(PaletteThiefError, ValueError):
    """Palette colours or shares that are the wrong shape, out of range, or do not match each other."""


class UnreadableFileError(PaletteThiefError, OSError):
    """A file that cannot be read: missing, damaged, or not the kind of file its name says."""


class MissingFileError(UnreadableFileError, FileNotFoundError):
    """A file that does not exist. Also a ``FileNotFoundError``, so ``except FileNotFoundError`` still catches it."""


class UnsupportedFormatError(PaletteThiefError, ValueError):
    """A file format or export format that Palette Thief does not read or write."""


class PlanFormatError(PaletteThiefError, ValueError):
    """A saved transfer plan that is damaged, of another kind, or from a newer version of the format."""


class InvalidOptionError(PaletteThiefError, ValueError):
    """An option outside its range or not one of its choices: ``k``, ``strength``, ``match``, a plugin's name, ..."""


class PluginError(PaletteThiefError, RuntimeError):
    """A clustering or matching plugin that could not be loaded, or whose result is not usable."""
