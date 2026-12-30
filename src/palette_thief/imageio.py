"""Reading and writing images as float RGB arrays."""
from __future__ import annotations

import io
import os
import re
import shutil
import struct
import tempfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from functools import wraps
from pathlib import Path
from typing import TypeVar

import numpy as np
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from .errors import InvalidImageError, InvalidOptionError, MissingFileError, UnreadableFileError, UnsupportedFormatError
from .icc import _adaptation_name, display_p3_profile, matrix_profile
from .limits import Limits, pillow_limit, resolve
from .rawio import TONE_MAPS, is_hdr, png_info, read_hdr, read_png, tone_map, write_png16
from .scenes import SCENES
from .warnings import fallback
from .wide import _RANGE, WideImage, encode_srgb, to_display_p3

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
        except FileNotFoundError as e:
            raise _missing(e) from e
        except OSError as e:
            if type(e) is not OSError:   # PermissionError and the like, and our own errors, as they are
                raise
            raise UnreadableFileError(*e.args) from e   # what Pillow raises for a damaged file: same message
        except _DECODE_ERRORS as e:
            raise UnreadableFileError(f"could not read {source}: the file is damaged or not a picture ({type(e).__name__}: {e})") from e

    return wrapper  # type: ignore[return-value]


def _missing(e: FileNotFoundError) -> MissingFileError:
    """``e`` as a ``MissingFileError``, with the same errno, message and file name."""
    if isinstance(e, MissingFileError):
        return e
    return MissingFileError(e.errno, e.strerror, e.filename) if e.errno is not None else MissingFileError(*e.args)

# The formats the library reads through Pillow (a JPEG holding several pictures, as phones write, comes back as
# Pillow's MPO through the JPEG reader). Pillow would otherwise try every format it knows, some of which (a GIMP
# brush, for one) allocate what a few bytes of header claim before any size check.
READ_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "TIFF", "BMP")


class _FileReader(io.FileIO):
    """A file that never reads past its end in one call. Pillow skips the rest of a PNG data chunk with one
    ``read(length)``, where the length comes from the file; Python sets aside that many bytes before finding
    the file is shorter, so a few hundred bytes claiming a 2 GB chunk would allocate 2 GB."""

    def read(self, size: int | None = -1) -> bytes:
        if size is not None and size > 0:
            size = min(size, max(0, os.fstat(self.fileno()).st_size - self.tell()))
            if size == 0:
                return b""
        return super().read(size)


def _open(source, name=None, lim: Limits | None = None) -> Image.Image:
    """``Image.open`` limited to ``READ_FORMATS``; a file in any other format, or one Pillow refuses with a
    ``ValueError`` as it reads the header (such as a colour profile that inflates past its limit), raises
    ``UnreadableFileError`` naming the file. The file's size, the picture's pixels and its colour profile are
    checked against ``lim`` (the limits in force if ``None``) before any pixels are decoded."""
    name = source if name is None else name
    lim = resolve(lim)
    _check_file(source, name, lim)
    try:
        if isinstance(source, (str, os.PathLike)):
            fp = _FileReader(source)
            try:
                img = Image.open(fp, formats=READ_FORMATS)
            except BaseException:
                fp.close()
                raise
            img._exclusive_fp = True   # the image owns the file and closes it, as when Pillow opens the path itself
        else:
            img = Image.open(source, formats=READ_FORMATS)
    except UnidentifiedImageError as e:
        raise UnreadableFileError(f"could not read {name}: not a picture in a supported format ({', '.join(READ_FORMATS)})") from e
    except ValueError as e:
        raise UnreadableFileError(f"could not read {name}: the file is damaged or not a picture ({e})") from e
    try:
        _check_pixels(img.size, name, lim)
        _check_profile(img.info.get("icc_profile"), name, lim)
    except BaseException:
        img.close()
        raise
    return img


def _over(name, what: str) -> UnreadableFileError:
    return UnreadableFileError(f"could not read {name}: {what} (see palette_thief.limits)")


def _check_file(source, name, lim: Limits) -> None:
    """Refuse a file (a path; file objects are not checked) larger than ``lim.max_file_bytes``."""
    if lim.max_file_bytes is None or not isinstance(source, (str, os.PathLike)):
        return
    try:
        size = os.stat(source).st_size
    except OSError:
        return   # opening it raises the real error
    if size > lim.max_file_bytes:
        raise _over(name, f"the file is {size} bytes, more than the {lim.max_file_bytes} allowed")


def _check_pixels(size: tuple[int, int], name, lim: Limits) -> None:
    limit = lim.pixels
    if limit is not None and size[0] * size[1] > limit:
        raise _over(name, f"{size[0]} x {size[1]} pixels is more than the {limit} allowed")


def _check_profile(icc, name, lim: Limits) -> None:
    if icc and lim.max_profile_bytes is not None and len(icc) > lim.max_profile_bytes:
        raise _over(name, f"its colour profile is {len(icc)} bytes, more than the {lim.max_profile_bytes} allowed")


def _check_frames(count: int, name, lim: Limits) -> None:
    if lim.max_frames is not None and count > lim.max_frames:
        raise _over(name, f"{count} frames is more than the {lim.max_frames} allowed")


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
def load_image(source: str | Path, max_side: int | None = None, alpha: bool = False, wide: bool = False, *,
               adaptation: str = "bradford", tone_map: str = "reinhard", exposure: float = 0.0,
               white: float | None = None, strict: bool = False, limits: Limits | None = None) -> np.ndarray:
    """Load an image file (or a demo scene such as ``"scene:sunset"``) as floats in [0, 1], in sRGB.

    A picture with an embedded ICC colour profile (Display P3, Adobe RGB, CMYK, ...) is converted to sRGB
    first, so its colours are measured as they look; see ``to_srgb``.

    ``max_side`` shrinks the image, keeping its proportions, so its longest side is at most that many pixels.
    The result is RGB, shape (height, width, 3). With ``alpha=True``, a picture with transparency comes back
    as RGBA, shape (height, width, 4), so transparent pixels can be left out of the palette and kept in repaints.

    16-bit PNGs and 16-bit grey TIFFs keep their precision (Pillow would cut them to 8 bits), and Radiance
    ``.hdr`` pictures are read and tone-mapped to display light: ``tone_map`` is the operator ("reinhard", the
    default, "aces", "hable" or "clip"), ``exposure`` brightens or darkens in stops and ``white`` is the scene
    luminance that becomes white (see ``rawio.tone_map``).

    With ``wide=True`` the result is a ``WideImage``: colours beyond sRGB, from a wide-gamut profile
    (Display P3, Adobe RGB, ProPhoto, Rec. 2020: any matrix/TRC profile, converted in floating point) or
    an HDR picture, are kept in extended sRGB instead of being clipped. Use it with
    ``palette(..., gamut="p3")`` and ``transfer(..., gamut="p3")``.

    ``adaptation`` is the chromatic adaptation that takes a profile's D50 white to sRGB's D65: "bradford"
    (the default, as LittleCMS does), "cat02", "cat16" or "von kries" (see ``icc.adaptation_matrix``). Any
    other than Bradford converts matrix/TRC profiles in floating point, as ``wide=True`` does.

    CMYK pictures (JPEG, including Adobe's inverted CMYK, and TIFF) are converted with their embedded profile
    by LittleCMS. Without one, what the inks look like is unknown, and the naive conversion
    R = (1 - C)(1 - K), G = (1 - M)(1 - K), B = (1 - Y)(1 - K) is used.

    Some pictures can only be read approximately: with ``wide=True``, a profile that only LittleCMS can
    apply (a lookup-table or CMYK profile), which it does in 8 bits, into sRGB; a 16-bit picture Pillow can
    only decode in 8 bits (an interlaced 16-bit PNG, a 16-bit RGB TIFF, a 16-bit PNG with such a profile);
    a colour profile that can't be read or doesn't fit the picture, and so is ignored; a CMYK picture with no
    profile. Each is read anyway with a ``PaletteThiefWarning``, or, with ``strict=True``, refused with a
    ``StrictModeError`` (a ``ValueError``) saying why.

    ``limits`` (a ``palette_thief.limits.Limits``) bounds what the file may ask for: pixels, file size and colour
    profile size; by default the limits in force (``palette_thief.limits.current()``). A file over one raises
    ``UnreadableFileError``.
    """
    lim = resolve(limits)
    with pillow_limit(lim.pixels):
        return _load_image(source, max_side, alpha, wide, adaptation, tone_map, exposure, white, strict, lim)


def _load_image(source, max_side, alpha, wide, adaptation, tone_map, exposure, white, strict, lim: Limits) -> np.ndarray:
    adaptation = _adaptation_name(adaptation)
    if tone_map not in TONE_MAPS:
        raise InvalidOptionError(f"unknown tone mapping {tone_map!r}: choose from {', '.join(TONE_MAPS)}")
    text = str(source)
    if text.startswith(SCENE_PREFIX):
        name = text[len(SCENE_PREFIX):]
        if name not in SCENES:
            raise InvalidOptionError(f"unknown scene {name!r}; choose from {', '.join(SCENES)}")
        img = Image.fromarray(to_uint8(SCENES[name]()))
        if max_side and max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        arr = np.asarray(img, dtype=float) / 255
        return WideImage(arr) if wide else arr
    precise = _load_precise(source, max_side, alpha, wide, adaptation, (tone_map, exposure, white), strict, lim)
    if precise is not None:
        return precise
    grey16 = None
    with _open(source, lim=lim) as opened:
        if _decoded_in_8_bits(opened):
            fallback(f"{source}: a 16-bit picture that can only be decoded in 8 bits here, so its precision is lost", strict, 5)
        img = ImageOps.exif_transpose(opened)
        transparent = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        keep = alpha and transparent
        icc = img.info.get("icc_profile")
        profile = matrix_profile(icc, adaptation) if icc else None
        if img.mode in _GREY16:   # 16-bit grey: Pillow would clip it to 8 bits as it converts to RGB
            grey16 = np.repeat(np.clip(np.asarray(img, dtype=float) / 65535, 0, 1)[..., None], 3, -1)
            if icc and profile is None:
                problem = _profile_problem(img, icc, False)
                fallback(f"{source}: " + (problem or "its colour profile can't be applied to 16-bit grey pixels, so the greys "
                                          "are taken as sRGB"), strict, 5)
        elif profile is not None and (wide or adaptation != "bradford") and img.mode in ("RGB", "RGBA", "L", "LA", "P", "PA"):
            img = img.convert("RGBA" if keep else "RGB")   # the profile's own numbers, converted below in float
        else:
            problem = _profile_problem(img, icc, wide) if icc else None
            if problem:
                fallback(f"{source}: {problem}", strict, 5)
            elif not icc and img.mode == "CMYK":
                fallback(f"{source}: a CMYK picture with no colour profile, so what its inks look like is unknown; converted "
                         "naively, R = (1 - C)(1 - K) and likewise for G and B", strict, 5)
            img, profile = to_srgb(img, keep_alpha=keep), None
    if grey16 is not None:
        arr = _resize(grey16, max_side)
    else:
        if max_side and max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        arr = np.asarray(img, dtype=float) / 255
    if profile is not None and not profile.is_srgb():
        arr = np.concatenate([_apply_profile(profile, arr[..., :3], source, strict, 6), arr[..., 3:]], -1)
    if not wide:
        return arr if profile is None else np.clip(arr, 0, 1)
    return WideImage(np.clip(arr, *_RANGE))


_GREY16 = ("I;16", "I;16B", "I;16L", "I;16N")


def _decoded_in_8_bits(img: Image.Image) -> bool:
    """Whether Pillow will cut this picture's 16-bit samples to 8 bits as it decodes it (16-bit RGB(A) TIFFs and
    interlaced PNGs; 16-bit grey comes as an I;16 picture, read in full)."""
    if img.mode in _GREY16:
        return False
    for tile in getattr(img, "tile", None) or ():
        rawmode = tile[3][0] if isinstance(tile[3], tuple) else tile[3]
        if isinstance(rawmode, str) and ";16" in rawmode:
            return True
    return False


def _profile_problem(img: Image.Image, icc: bytes, wide: bool) -> str | None:
    """Why ``to_srgb`` would apply this picture's embedded profile only approximately, or not at all; ``None``
    if it applies it as well as it can be (an sRGB profile, or LittleCMS converting into sRGB when sRGB is
    the goal)."""
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
    except (ImageCms.PyCMSError, OSError, ValueError) as e:
        return f"its colour profile can't be read ({e}), so the colours are taken as sRGB"
    if _is_srgb(source):
        return None
    try:
        ImageCms.buildTransform(source, _SRGB, "CMYK" if img.mode == "CMYK" else "RGB", "RGB",
                                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC)
    except (ImageCms.PyCMSError, OSError, ValueError) as e:
        return f"its colour profile doesn't fit its {img.mode} pixels ({e}), so it is ignored and the colours are taken as sRGB"
    if wide:
        return ("its colour profile is not a matrix/TRC profile, which only LittleCMS can apply: in 8 bits and into sRGB, "
                "so colours beyond sRGB are clipped")
    return None


_ORIENT = {2: (False, True, 0), 3: (False, False, 2), 4: (True, False, 0), 5: (False, True, 1),
           6: (False, False, 3), 7: (False, True, 3), 8: (False, False, 1)}   # EXIF orientation: (flip ud, flip lr, rot90 k)


def _orient(arr: np.ndarray, orientation: int) -> np.ndarray:
    """Apply an EXIF orientation to an array the way ``ImageOps.exif_transpose`` does to a picture."""
    if orientation not in _ORIENT:
        return arr
    ud, lr, k = _ORIENT[orientation]
    if ud:
        arr = arr[::-1]
    if lr:
        arr = arr[:, ::-1]
    return np.rot90(arr, k) if k else arr


def _resize(arr: np.ndarray, max_side: int | None) -> np.ndarray:
    """Shrink float channels with Lanczos so the longest side is at most ``max_side``, as ``thumbnail`` does."""
    h, w = arr.shape[:2]
    if not max_side or max(h, w) <= max_side:
        return arr
    scale = max_side / max(h, w)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    chans = [np.asarray(Image.fromarray(arr[..., i].astype(np.float32), "F").resize(size, Image.Resampling.LANCZOS))
             for i in range(arr.shape[2])]
    return np.stack(chans, -1).astype(float)


def _apply_profile(profile, rgb: np.ndarray, source, strict: bool, stacklevel: int) -> np.ndarray:
    """``rgb`` converted to sRGB with a matrix/TRC profile; if that gives NaN or infinite values (a profile that
    parses but is nonsense), the profile is ignored like any unusable one: a warning, or with ``strict`` an error."""
    out = profile.to_srgb(rgb)
    if np.isfinite(out).all():
        return out
    fallback(f"{source}: its colour profile turns some colours into NaN or infinite values, so it is ignored and the "
             "colours are taken as sRGB", strict, stacklevel)
    return rgb


def _load_precise(source, max_side, alpha: bool, wide: bool, adaptation: str = "bradford",
                  tone: tuple = ("reinhard", 0.0, None), strict: bool = False, lim: Limits | None = None) -> np.ndarray | None:
    """16-bit PNGs and Radiance HDR pictures, read without Pillow's 8-bit limit; ``None`` for other files.
    ``tone`` is (operator, exposure, white) for ``tone_map``."""
    lim = resolve(lim)
    try:
        _check_file(source, source, lim)
        with open(source, "rb") as f:
            head = f.read(32)
            kind = "hdr" if is_hdr(head) else "png16" if head.startswith(b"\x89PNG") and len(head) > 24 and head[24] == 16 else None
            if kind is None:
                return None
            data = head + f.read()
    except (TypeError, AttributeError):   # not a path (a file object): leave it to Pillow
        return None
    try:
        if kind == "hdr":
            rgb, icc, orientation, a = read_hdr(data, limits=lim), None, 1, None   # scene light, tone-mapped below
        else:
            info = png_info(data)
            _check_pixels((info["width"], info["height"]), source, lim)
            if info["interlaced"]:
                return None   # Pillow reads it, in 8 bits
            px, icc = read_png(data, limits=lim)
            with _open(io.BytesIO(data), source, lim) as opened:
                orientation = opened.getexif().get(0x0112, 1)
            ch = px.shape[2]
            rgb = np.repeat(px[..., :1], 3, -1) if ch in (1, 2) else px[..., :3]
            a = px[..., -1] if ch in (2, 4) else None
    except (ValueError, Image.DecompressionBombError) as e:
        raise UnreadableFileError(f"could not read {source}: {e}") from e
    if kind == "hdr":   # outside the try: a bad tone-mapping option is the caller's error, not the file's
        operator, exposure, white = tone
        rgb = encode_srgb(tone_map(rgb, white, operator, exposure))
    if icc:
        profile = matrix_profile(icc, adaptation)
        if profile is None:
            return None   # a profile only LittleCMS can apply: Pillow's path, in 8 bits
        if not profile.is_srgb():
            rgb = _apply_profile(profile, rgb, source, strict, 7)
    if not np.isfinite(rgb).all():
        raise UnreadableFileError(f"could not read {source}: it decodes to NaN or infinite pixels")
    arr = np.concatenate([rgb, a[..., None]], -1) if alpha and a is not None else rgb
    arr = _resize(_orient(arr, orientation), max_side)
    if wide:
        return WideImage(np.clip(arr, *_RANGE))
    return np.clip(arr, 0, 1)


def to_uint8(img: np.ndarray) -> np.ndarray:
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)


_PROFILE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}


def save_image(img: np.ndarray, path: str | Path, depth: int = 8) -> None:
    """Save a float RGB or RGBA image; the format comes from the file extension.

    Formats without transparency (such as JPEG) get RGBA images flattened onto white. ``depth=16`` writes
    a 16-bit PNG. A ``WideImage`` (from ``load_image(..., wide=True)`` or ``transfer(..., gamut="p3")``)
    is written in Display P3 with the profile embedded, so colours beyond sRGB survive; PNG, JPEG, WebP
    and TIFF can hold the profile.
    """
    suffix = Path(path).suffix.lower()
    if depth not in (8, 16):
        raise InvalidOptionError("depth must be 8 or 16")
    if depth == 16 and suffix != ".png":
        raise UnsupportedFormatError("16-bit pictures are saved as PNG: use a .png file name")
    is_wide = isinstance(img, WideImage)
    if is_wide and suffix not in _PROFILE_TYPES:
        kinds = ", ".join(sorted(_PROFILE_TYPES))
        raise UnsupportedFormatError(f"a wide-gamut picture needs a format that holds a colour profile ({kinds})")
    arr = np.asarray(img, dtype=float)
    icc = None
    if is_wide:
        colour = arr[..., :3] if arr.ndim == 3 else np.repeat(arr[..., None], 3, -1)
        arr = np.concatenate([np.clip(to_display_p3(colour), 0, 1), arr[..., 3:] if arr.ndim == 3 else colour[..., :0]], -1)
        icc = display_p3_profile()
    if depth == 16:
        with _atomic(path) as tmp:
            Path(tmp).write_bytes(write_png16(arr, icc))
        return
    fmt = _format_for(suffix)
    out = Image.fromarray(to_uint8(arr))
    if out.mode == "RGBA" and suffix in (".jpg", ".jpeg", ".bmp"):
        flat = Image.new("RGB", out.size, (255, 255, 255))
        flat.paste(out, mask=out.getchannel("A"))
        out = flat
    with _atomic(path) as tmp:
        if icc:
            out.save(tmp, format=fmt, icc_profile=icc)
        else:
            out.save(tmp, format=fmt)


def _format_for(suffix: str) -> str:
    """Pillow's format name for a file extension (the file itself is written under a temporary name)."""
    fmt = Image.registered_extensions().get(suffix.lower())
    if fmt is None:
        raise UnsupportedFormatError(f"unknown picture format {suffix!r}: use .png, .jpg, .webp, .tif, .bmp or .gif")
    return fmt


def _naming(e: OSError, path: Path) -> OSError:
    """``e`` (same type and errno) naming the output ``path`` rather than the temporary file it was written as."""
    if e.errno is None:
        return OSError(f"could not write {path}: {e}")
    try:
        return type(e)(e.errno, e.strerror, str(path))
    except TypeError:   # an OSError subclass that takes other arguments
        return OSError(e.errno, e.strerror, str(path))


@contextmanager
def _atomic(path: str | Path):
    """Write to a temporary file beside ``path`` and move it into place only when writing finished, so a crash or
    an error never leaves a half-written file (or a damaged old one) behind."""
    path = Path(path)
    try:
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".part", dir=path.parent if str(path.parent) else ".")
    except OSError as e:
        raise _naming(e, path) from e
    os.close(fd)
    try:
        yield tmp
        try:
            os.replace(tmp, path)
        except OSError as e:
            raise _naming(e, path) from e
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


_FRAME_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


def _natural(p: Path):
    """Sort key: names by their text and numbers by value, so frame-2.png comes before frame-10.png."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", p.name)]


def _frame_files(path: Path) -> list[Path]:
    files = sorted((p for p in path.iterdir() if p.suffix.lower() in _FRAME_TYPES), key=_natural)
    if not files:
        raise InvalidImageError(f"no pictures in {path}")
    return files


def _frames(source: str | Path, max_side: int | None, pixels: bool = True,
            alpha: bool = False, lim: Limits | None = None) -> Iterator[tuple[np.ndarray | None, int]]:
    """(frame, duration in ms) one at a time; frame is None with ``pixels=False``. With ``alpha`` every frame
    is RGBA (opaque frames get alpha 1), so an animation's frames all have the same shape. ``lim``: the limits
    (those in force when the generator starts if ``None``)."""
    lim = resolve(lim)
    with pillow_limit(lim.pixels):
        yield from _frames_within(source, max_side, pixels, alpha, lim)


def _frames_within(source, max_side, pixels: bool, alpha: bool, lim: Limits) -> Iterator[tuple[np.ndarray | None, int]]:
    path = Path(source)
    if path.is_dir():
        files = _frame_files(path)
        _check_frames(len(files), path, lim)
        for f in files:
            if not pixels:
                yield None, 100
                continue
            frame = load_image(f, max_side=max_side, alpha=alpha, limits=lim)
            if alpha and frame.shape[-1] == 3:
                frame = np.concatenate([frame, np.ones(frame.shape[:2] + (1,))], -1)
            yield frame, 100
        return
    with _open(path, lim=lim) as img:
        count = getattr(img, "n_frames", 1)
        _check_frames(count, path, lim)
        for i in range(count):
            img.seek(i)
            _check_pixels(img.size, path, lim)
            if img.format == "WEBP":   # Pillow before 12 gives a WebP frame's duration only once it is decoded
                img.load()
            duration = int(img.info.get("duration") or 100) or 100
            if not pixels:
                yield None, duration
                continue
            frame = to_srgb(img.copy(), keep_alpha=alpha)
            if max_side and max(frame.size) > max_side:
                frame.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            yield np.asarray(frame, dtype=float) / 255, duration


def _loop(img: Image.Image) -> int | None:
    """How an animation repeats, as ``save_frames`` takes it: 0 forever, None once, n as GIF's loop count.

    A GIF without a loop count plays once; an animated PNG or WebP stores the number of plays, 1 meaning once."""
    loop = img.info.get("loop")
    if loop is None:
        return None if img.format == "GIF" else 0
    loop = int(loop)
    return None if loop == 1 and img.format in ("PNG", "WEBP") else loop


def _transparent(path: Path, lim: Limits) -> bool:
    """Whether any frame has transparent pixels. Pillow opens WebP and APNG in RGBA even when every pixel is
    opaque, so the alpha values themselves are checked (frame by frame; one frame in memory)."""
    if path.is_dir():
        return False
    with pillow_limit(lim.pixels), _open(path, lim=lim) as img:
        if not (img.mode in ("RGBA", "LA", "PA", "P") or "transparency" in img.info):
            return False
        for i in range(getattr(img, "n_frames", 1)):
            img.seek(i)
            frame = img.convert("RGBA") if img.mode != "RGBA" else img
            low = frame.getchannel("A").getextrema()[0]
            if isinstance(low, (int, float)) and low < 255:
                return True
    return False


@_readable
def frame_info(source: str | Path, *, limits: Limits | None = None) -> dict:
    """What ``save_frames`` needs to write an animation back the same way, without keeping its pictures:
    ``{"count": frames, "duration": [ms per frame], "loop": 0 forever, None once, "transparent": bool}``.
    ``limits`` as for ``load_frames``."""
    path = Path(source)
    lim = resolve(limits)
    durations = [d for _, d in _frames(path, None, pixels=False, lim=lim)]
    loop: int | None = 0
    if not path.is_dir():
        with pillow_limit(lim.pixels), _open(path, lim=lim) as img:
            loop = _loop(img)
    return {"count": len(durations), "duration": durations, "loop": loop, "transparent": _transparent(path, lim)}


def iter_frames(source: str | Path, max_side: int | None = None, alpha: bool = False, *,
                limits: Limits | None = None) -> Iterator[np.ndarray]:
    """The frames of an animated GIF, WebP or PNG, or the pictures in a folder (by name), one at a time, as float RGB.

    Only the current frame is held in memory, so a long animation can be processed in the memory of one frame;
    ``frame_info`` gives the count and timing. With ``alpha=True`` frames are RGBA, keeping transparency.
    A damaged file raises ``OSError`` when the bad frame is reached.

    ``limits`` (a ``palette_thief.limits.Limits``; by default those in force when ``iter_frames`` is called) bounds
    each frame's pixels, the number of frames, the file's size and its colour profile.
    """
    lim = resolve(limits)   # now, not when the first frame is asked for
    return _iter_frames(source, max_side, alpha, lim)


def _iter_frames(source, max_side, alpha: bool, lim: Limits) -> Iterator[np.ndarray]:
    try:
        for frame, _ in _frames(source, max_side, alpha=alpha, lim=lim):
            assert frame is not None
            yield frame
    except FileNotFoundError as e:
        raise _missing(e) from e
    except OSError as e:
        if type(e) is not OSError:
            raise
        raise UnreadableFileError(*e.args) from e
    except _DECODE_ERRORS as e:
        raise UnreadableFileError(f"could not read {source}: the file is damaged or not a picture ({type(e).__name__}: {e})") from e


@_readable
def load_frames(source: str | Path, max_side: int | None = None, alpha: bool = False, *,
                limits: Limits | None = None) -> tuple[list[np.ndarray], dict]:
    """Every frame of an animated GIF, WebP or PNG, or every picture in a folder (sorted by name, numbers by value).

    Returns the frames as float RGB (RGBA with ``alpha=True``) and a dict of what ``save_frames`` needs to write
    them back the same way (frame durations and looping: 0 forever, None once). As every frame is held, their
    pixels together (after ``max_side``) may not exceed ``limits.max_total_frame_pixels`` (by default
    100,000,000, about 48 frames of 1080p video): a longer animation raises ``OSError``. For long
    animations, ``iter_frames`` reads one frame at a time instead.

    ``limits`` (a ``palette_thief.limits.Limits``; by default those in force) also bounds each frame's pixels,
    the number of frames, the file's size and its colour profile.
    """
    path = Path(source)
    lim = resolve(limits)
    frames, durations = [], []
    limit, total = lim.total_frame_pixels, 0
    for frame, duration in _frames(path, max_side, alpha=alpha, lim=lim):
        assert frame is not None
        total += frame.shape[0] * frame.shape[1]
        if limit is not None and total > limit:   # the per-picture limit is per frame; all of them are held here
            raise _over(source, f"its frames hold more than the {limit} pixels allowed in all; iter_frames reads them one at a time")
        frames.append(frame)
        durations.append(duration)
    loop: int | None = 0
    if not path.is_dir():
        with pillow_limit(lim.pixels), _open(path, lim=lim) as img:
            loop = _loop(img)
    return frames, {"duration": durations, "loop": loop}


def save_frames(frames: Iterable[np.ndarray], target: str | Path, info: dict | None = None) -> None:
    """Write frames as an animation (.gif, .webp or .png, by extension) or, for a folder, as numbered PNGs.

    ``frames`` can be a list or an iterator (as ``transfer_frames`` and ``iter_frames`` give): each frame is
    converted to 8-bit as it arrives, so no float copy of the whole animation is made.
    """
    path = Path(target)
    if isinstance(frames, list):
        info = info or {"duration": [100] * len(frames), "loop": 0}
        count = len(frames)
    else:
        count = (info or {}).get("count") or len((info or {}).get("duration", [])) or 0
    images = (Image.fromarray(to_uint8(f)) for f in frames)
    if path.suffix.lower() in (".gif", ".webp", ".png"):
        first = next(images, None)
        if first is None:
            raise InvalidImageError("no frames to save")
        durations = (info or {}).get("duration") or 100
        suffix = path.suffix.lower()
        extra: dict = {"lossless": True} if suffix == ".webp" else {}
        loop = (info or {}).get("loop", 0)
        if loop is None:   # play once: GIF says so by having no loop count, the others by playing once
            if suffix != ".gif":
                extra["loop"] = 1
        else:
            extra["loop"] = loop
        if suffix == ".gif" and first.mode == "RGBA":
            extra["disposal"] = 2   # clear each frame before the next, so transparent parts don't show the last one
        # Pillow's animated-PNG writer reads the frames twice (once to check their modes), so for .png the 8-bit
        # frames are gathered first: an eighth of the memory of float frames. GIF and WebP take them as they come.
        rest = list(images) if suffix == ".png" else images
        with _atomic(path) as tmp:
            first.save(tmp, format=_format_for(suffix), save_all=True, append_images=rest, duration=durations, **extra)
        return
    # Every frame goes to a hidden folder beside the target first, and they are moved in only once all of them are
    # written: an error part-way (a damaged frame, a full disk) leaves the target as it was, not half-replaced.
    path.mkdir(parents=True, exist_ok=True)
    try:
        staging = Path(tempfile.mkdtemp(prefix=f".{path.name}.", suffix=".part", dir=path.parent if str(path.parent) else "."))
    except OSError as e:
        raise _naming(e, path) from e
    try:
        written = []
        for i, img in enumerate(images, 1):
            final = _frame_path(path, i, count)
            img.save(staging / final.name, format="PNG")
            written.append(final)
        for final in written:
            try:
                os.replace(staging / final.name, final)
            except OSError as e:
                raise _naming(e, final) from e
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _frame_path(folder: Path, i: int, count: int) -> Path:
    """The name ``save_frames`` gives frame ``i`` (from 1) of ``count`` in a folder."""
    return Path(folder) / f"frame-{i:0{max(4, len(str(count)))}d}.png"


def output_files(target: str | Path, count: int) -> list[Path]:
    """Every file ``save_frames`` (and so ``transfer_animation``) writes for ``count`` frames at ``target``: the
    animation itself, or the numbered frames in a folder. For checking them before anything is written."""
    path = Path(target)
    if path.suffix.lower() in (".gif", ".webp", ".png"):
        return [path]
    return [_frame_path(path, i, count) for i in range(1, count + 1)]


def input_files(source: str | Path) -> list[Path]:
    """The files read for ``source``: the file itself, or a folder's frames."""
    path = Path(source)
    return _frame_files(path) if path.is_dir() else [path]


def transfer_animation(source: str | Path, target: str | Path, source_colours, source_shares=None, max_side: int | None = None,
                       smooth: bool = True, gamut: str = "map", progress=None, scenes: bool | float = False,
                       limits: Limits | None = None, **options) -> int:
    """Repaint an animation (or a folder of frames) file to file, holding one frame in memory at a time.

    Two passes over ``source``: the first samples every frame's colours for one shared plan (so nothing
    flickers, as with ``transfer_frames``), the second repaints each frame with it and writes it to
    ``target`` straight away. The result equals ``transfer_frames`` on the loaded frames. ``options``
    are ``plan_transfer``'s; ``progress(done, total)`` is called after each frame. Returns the frame count.
    ``scenes`` makes one plan per scene, as in ``transfer_frames``, in the same two passes. ``limits`` bounds
    each frame as in ``iter_frames``.
    """
    from .temporal import _frame_plans

    lim = resolve(limits)
    info = frame_info(source, limits=lim)
    keep = info["transparent"]   # transparent animations keep their transparency, frame by frame
    plan_of = _frame_plans(iter_frames(source, max_side, alpha=keep, limits=lim), source_colours, source_shares, info["count"],
                           scenes, **options)
    total = info["count"]

    def repainted():
        for i, frame in enumerate(iter_frames(source, max_side, alpha=keep, limits=lim), 1):
            yield plan_of(i - 1).apply(frame, smooth=smooth, gamut=gamut)
            if progress:
                progress(i, total)

    save_frames(repainted(), target, info)
    return total
