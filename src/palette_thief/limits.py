"""Resource limits for reading pictures that may come from anyone.

A small file can claim a huge picture (a decompression bomb), an animation can claim millions of frames, and an
embedded colour profile can inflate far beyond its compressed size. Every picture the library reads is checked
against the limits in force, before its pixels are allocated where the format allows it::

    from palette_thief import load_image, limits

    load_image("upload.png", limits=limits.Limits(max_pixels=4_000_000))   # one call

    with limits.using(max_pixels=4_000_000, max_frames=500):               # everything in this block, this thread
        frames, info = load_frames("upload.gif")

    limits.set_default(limits.Limits(max_file_bytes=50 << 20))             # the whole process, from now on

The limits (``None`` means no limit):

``max_pixels`` (default ``"pillow"``)
    The most pixels (width x height) one picture or one animation frame may have. ``"pillow"`` follows
    ``PIL.Image.MAX_IMAGE_PIXELS`` at the time of reading (89,478,485 pixels unless changed: the size at which
    Pillow itself warns of a decompression bomb, and above every camera but 100-megapixel medium format), so code
    that sets Pillow's limit keeps working. Repainting needs about 60 MiB a megapixel, so the default caps a
    hostile picture at about 5 GiB. A number replaces it for this library's reads: above the size Pillow refuses
    (twice its limit), Pillow's is raised for the length of the read (and only then; see ``pillow_limit``).
``max_total_frame_pixels`` (default 100,000,000)
    The most pixels all the frames ``load_frames`` holds may have together, after ``max_side`` shrinks them:
    about 2.4 GB of float pixels, or 48 frames of 1080p video. ``"pillow"`` is ``PIL.Image.MAX_IMAGE_PIXELS``.
    ``iter_frames`` and ``transfer_animation`` hold one frame at a time and are not bound by it, so longer videos
    go through them (or ``max_side``).
``max_frames`` (default 10,000)
    The most frames an animation (or pictures a folder of frames) may have, checked before the first is decoded.
    At 25 frames a second that is over six minutes.
``max_profile_bytes`` (default 1 MiB)
    The largest embedded ICC colour profile read. A larger one makes the picture unreadable. (Pillow itself
    stops inflating a PNG's profile at 1 MiB, so for PNGs read through Pillow a larger limit does not help.)
``max_file_bytes`` (default 512 MiB)
    The largest picture file read, by its size on disk; file objects are not checked.
``max_data_file_bytes`` (default 16 MiB)
    The largest palette or transfer-plan file read (``Palette.from_file``, ``load_plan``), by its size on disk,
    checked before it is read. Real ones are a few kilobytes.

A picture over a limit raises ``UnreadableFileError`` (an ``OSError``) naming the file and the limit. The low-level
readers in ``palette_thief.rawio`` raise ``PIL.Image.DecompressionBombError`` instead, as Pillow does.

Limits are held in a ``contextvars.ContextVar``, so ``using`` affects only the current thread (or asyncio task)
and nests. ``iter_frames`` takes the limits in force when it is called, not when each frame is read.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, fields, replace
from typing import Literal

from .errors import InvalidOptionError

__all__ = ["DEFAULT", "PILLOW", "Limits", "current", "pillow_limit", "set_default", "using"]

PILLOW: Literal["pillow"] = "pillow"
"""The value of ``max_pixels`` and ``max_total_frame_pixels`` that follows Pillow's ``MAX_IMAGE_PIXELS``."""

PixelLimit = int | None | Literal["pillow"]


@dataclass(frozen=True)
class Limits:
    """How much a picture file may ask for. See the module's docs for each field; ``None`` is no limit."""

    max_pixels: PixelLimit = PILLOW
    max_total_frame_pixels: PixelLimit = 100_000_000
    max_frames: int | None = 10_000
    max_profile_bytes: int | None = 1 << 20
    max_file_bytes: int | None = 512 << 20
    max_data_file_bytes: int | None = 16 << 20

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if value is None or (value == PILLOW and f.name in ("max_pixels", "max_total_frame_pixels")):
                continue
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                extra = ", 'pillow'" if f.name in ("max_pixels", "max_total_frame_pixels") else ""
                raise InvalidOptionError(f"{f.name} must be a whole number of at least 1{extra} or None, got {value!r}")

    @property
    def pixels(self) -> int | None:
        """``max_pixels`` as a number (``"pillow"`` resolved now), or ``None`` for no limit."""
        return _resolve(self.max_pixels)

    @property
    def total_frame_pixels(self) -> int | None:
        """``max_total_frame_pixels`` as a number (``"pillow"`` resolved now), or ``None`` for no limit."""
        return _resolve(self.max_total_frame_pixels)


def _resolve(value: PixelLimit) -> int | None:
    if value != PILLOW:
        return value   # type: ignore[return-value]
    return _pillow_base()   # where Pillow warns of a bomb; it refuses only at twice this


def _pillow_base() -> int | None:
    """Pillow's ``MAX_IMAGE_PIXELS`` as its owner set it (not as ``pillow_limit`` may have raised it for a read)."""
    from PIL import Image

    with _lock:
        return _saved if _raised else Image.MAX_IMAGE_PIXELS


DEFAULT = Limits()
"""The limits a fresh process starts with."""

_default = DEFAULT
_current: ContextVar[Limits | None] = ContextVar("palette_thief_limits", default=None)


def current() -> Limits:
    """The limits in force here: the innermost ``using`` block's, or else the process default."""
    found = _current.get()
    return _default if found is None else found


def set_default(limits: Limits) -> Limits:
    """Make ``limits`` the process-wide default (outside any ``using`` block); returns the previous default."""
    global _default
    if not isinstance(limits, Limits):
        raise InvalidOptionError(f"expected a Limits, got {type(limits).__name__}")
    old, _default = _default, limits
    return old


@contextmanager
def using(limits: Limits | None = None, /, **changes) -> Iterator[Limits]:
    """Limits for the code in the ``with`` block (this thread or task only): ``limits``, or the ones in force,
    with ``changes`` (field names of ``Limits``) applied. Yields the limits in force inside."""
    base = current() if limits is None else limits
    if not isinstance(base, Limits):
        raise InvalidOptionError(f"expected a Limits, got {type(base).__name__}")
    unknown = set(changes) - {f.name for f in fields(Limits)}
    if unknown:
        raise InvalidOptionError(f"unknown limit(s) {', '.join(sorted(unknown))}; Limits has "
                                 f"{', '.join(f.name for f in fields(Limits))}")
    chosen = replace(base, **changes) if changes else base
    token = _current.set(chosen)
    try:
        yield chosen
    finally:
        _current.reset(token)


def resolve(limits: Limits | None) -> Limits:
    """``limits``, or the ones in force when it is ``None``."""
    if limits is None:
        return current()
    if not isinstance(limits, Limits):
        raise InvalidOptionError(f"limits must be a palette_thief.limits.Limits, got {type(limits).__name__}")
    return limits


# Pillow checks each picture against its own module-wide MAX_IMAGE_PIXELS as it opens it (and as it seeks to an
# animation's frames). A limit lower than Pillow's needs nothing from Pillow (the library checks the size itself
# right after opening, before any pixels are decoded). A higher one needs Pillow's raised: that is done for as long
# as some read needs it, counted so overlapping reads in several threads restore it only when the last one ends.
_lock = threading.Lock()
_raised = 0
_saved: int | None = None


@contextmanager
def pillow_limit(pixels: int | None) -> Iterator[None]:
    """Let Pillow open pictures of up to ``pixels`` (``None``: any size) for the ``with`` block.

    Pillow's ``MAX_IMAGE_PIXELS`` is changed only if it would refuse such a picture, and put back when the last
    overlapping block ends. While it is raised, other code in the process using Pillow sees the raised limit too.
    It is raised to ``pixels`` itself, so Pillow neither warns (``DecompressionBombWarning``) about nor refuses a
    picture within the limit; the library checks the limit itself.
    """
    global _raised, _saved
    from PIL import Image

    with _lock:
        limit = _saved if _raised else Image.MAX_IMAGE_PIXELS
        needed = limit is not None and (pixels is None or pixels > limit)
        if needed:
            if not _raised:
                _saved = Image.MAX_IMAGE_PIXELS
            _raised += 1
            want = pixels
            if Image.MAX_IMAGE_PIXELS is not None and (want is None or want > Image.MAX_IMAGE_PIXELS):
                Image.MAX_IMAGE_PIXELS = want
    try:
        yield
    finally:
        if needed:
            with _lock:
                _raised -= 1
                if not _raised:
                    Image.MAX_IMAGE_PIXELS = _saved
