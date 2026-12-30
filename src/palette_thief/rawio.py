"""High-precision picture files that Pillow reads only in 8 bits: 16-bit PNG and Radiance HDR.

Pillow reduces a 16-bit RGB PNG to 8 bits as it decodes it, and doesn't read Radiance ``.hdr``
files at all. Both formats are simple enough to read with zlib and numpy:

- PNG (ISO/IEC 15948): the image data is zlib-compressed rows, each with a filter byte. The Sub,
  Up, Average and Paeth filters predict each byte from its left, upper and upper-left neighbours,
  so the bytes must be decoded in order; here every pixel on an anti-diagonal is decoded at once,
  since its three neighbours lie on the two diagonals before it. That makes about height + width
  numpy steps instead of a Python loop over every pixel.
- Radiance RGBE (Greg Ward, "Real Pixels", Graphics Gems II, 1991): a text header, then scanlines
  of a shared exponent and three mantissas, usually run-length encoded one channel at a time.
"""
from __future__ import annotations

import math
import re
import struct
import zlib

import numpy as np

from .errors import InvalidOptionError
from .limits import Limits, resolve

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _check_size(w: int, h: int, limits: Limits | None = None) -> None:
    """Refuse pictures with more pixels than ``limits.max_pixels`` allows (by default ``Image.MAX_IMAGE_PIXELS``,
    where Pillow warns of a decompression bomb) before allocating them."""
    from PIL import Image

    limit = resolve(limits).pixels
    if w < 1 or h < 1:
        raise ValueError("the picture has no pixels")
    if limit is not None and w * h > limit:
        raise Image.DecompressionBombError(f"{w} x {h} pixels is more than the {limit} allowed")


_PNG_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}   # colour type -> samples per pixel (grey, RGB, grey+alpha, RGBA)


def _chunks(data: bytes):
    if not data.startswith(_PNG_SIGNATURE):
        raise ValueError("not a PNG file")
    pos = 8
    while pos + 8 <= len(data):
        (length,), kind = struct.unpack_from(">I", data, pos), data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if len(body) != length:
            raise ValueError("the PNG file is cut short")
        yield kind, body
        pos += 12 + length
        if kind == b"IEND":
            return
    raise ValueError("the PNG file has no end")


def png_info(data: bytes) -> dict:
    """Width, height, bit depth, colour type and interlacing from a PNG's header."""
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            return {"width": w, "height": h, "depth": depth, "colour_type": ctype, "interlaced": bool(interlace)}
    raise ValueError("the PNG file has no header")


def _unfilter(rows: np.ndarray, kinds: np.ndarray, h: int, w: int, bpp: int) -> np.ndarray:
    """Undo the PNG row filters: (h, w * bpp) filtered bytes -> (h, w, bpp) bytes."""
    data = rows.reshape(h, w, bpp).astype(np.int32)
    if kinds.max(initial=0) > 4:
        raise ValueError("unknown PNG filter type")
    if not np.isin(kinds, (3, 4)).any():   # only None, Sub and Up: rows can be decoded whole
        out = np.empty_like(data)
        prev = np.zeros((w, bpp), np.int32)
        for y in range(h):
            row = data[y]
            if kinds[y] == 1:
                row = np.cumsum(row, 0)
            elif kinds[y] == 2:
                row = row + prev
            prev = out[y] = row & 255
        return out.astype(np.uint8)
    out = np.zeros((h + 1, w + 1, bpp), np.int32)   # a row and column of zeros above and to the left
    for d in range(h + w - 1):
        y = np.arange(max(0, d - w + 1), min(h, d + 1))
        x = d - y
        a, b, c = out[y + 1, x], out[y, x + 1], out[y, x]
        kind = kinds[y][:, None]
        p = a + b - c
        pa, pb, pc = np.abs(p - a), np.abs(p - b), np.abs(p - c)
        paeth = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c))
        pred = np.select([kind == 1, kind == 2, kind == 3, kind == 4], [a, b, (a + b) >> 1, paeth], 0)
        out[y + 1, x + 1] = (data[y, x] + pred) & 255
    return out[1:, 1:].astype(np.uint8)


def read_png(data: bytes, *, limits: Limits | None = None) -> tuple[np.ndarray, bytes | None]:
    """A non-interlaced 8- or 16-bit grey, grey+alpha, RGB or RGBA PNG -> (floats in [0, 1] of shape
    (h, w, channels), the embedded ICC profile or ``None``). A grey or RGB picture with a ``tRNS``
    transparent colour gets an alpha channel (0 for that colour, 1 elsewhere).

    ``limits`` (``palette_thief.limits``; those in force by default) bounds the pixels, raising
    ``PIL.Image.DecompressionBombError``, and the inflated colour profile, raising ``ValueError``."""
    lim = resolve(limits)
    max_profile = lim.max_profile_bytes
    info, idat, icc, trns = None, [], None, None
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            info = png_info(data)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"iCCP":
            name_end = body.index(b"\0")
            if max_profile is None:
                icc = zlib.decompress(body[name_end + 2:])
            else:
                icc = _inflate(body[name_end + 2:], max_profile + 1)
                if len(icc) > max_profile:
                    raise ValueError(f"its colour profile is more than the {max_profile} bytes allowed")
        elif kind == b"tRNS":
            trns = body
    if info is None or not idat:
        raise ValueError("the PNG file has no image data")
    if info["interlaced"] or info["depth"] not in (8, 16) or info["colour_type"] not in _PNG_CHANNELS:
        raise ValueError("only non-interlaced 8- and 16-bit grey or RGB(A) PNGs are read here")
    w, h, ch = info["width"], info["height"], _PNG_CHANNELS[info["colour_type"]]
    _check_size(w, h, lim)
    size = info["depth"] // 8
    bpp, stride = ch * size, w * ch * size
    raw = _inflate(b"".join(idat), h * (stride + 1))   # never more than the header says the picture holds
    if len(raw) < h * (stride + 1):
        raise ValueError("the PNG image data is cut short")
    rows = np.frombuffer(raw, np.uint8, h * (stride + 1)).reshape(h, stride + 1)
    out = _unfilter(rows[:, 1:], rows[:, 0], h, w, bpp)
    if size == 2:
        ints = out.reshape(h, w * bpp).view(">u2").reshape(h, w, ch).astype(np.int64)
        top = 65535.0
    else:
        ints, top = out.reshape(h, w, ch).astype(np.int64), 255.0
    px = ints / top
    if trns is not None and ch in (1, 3):
        # tRNS for grey or RGB: one colour (a sample per channel, stored in 16 bits) that is fully transparent
        need = 2 * ch
        if len(trns) < need:
            raise ValueError("the PNG transparency chunk is too short")
        key = np.array(struct.unpack(f">{ch}H", trns[:need]), dtype=np.int64)
        alpha = np.where(np.all(ints == key, -1), 0.0, 1.0)
        px = np.concatenate([px, alpha[..., None]], -1)
    return px, icc


def _inflate(data: bytes, limit: int) -> bytes:
    """zlib-decompress at most ``limit`` bytes, so a small hostile file can't expand into gigabytes. Anything
    beyond what the header promises is ignored, as Pillow does."""
    return zlib.decompressobj().decompress(data, limit)


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def write_png16(img: np.ndarray, icc: bytes | None = None) -> bytes:
    """Floats in [0, 1] of shape (h, w), (h, w, 3) or (h, w, 4) -> a 16-bit PNG, with ``icc`` embedded."""
    a = np.asarray(img, dtype=float)
    if a.ndim == 2:
        a = a[..., None]
    ctype = {1: 0, 2: 4, 3: 2, 4: 6}[a.shape[2]]
    h, w, _ = a.shape
    q = (np.clip(a, 0, 1) * 65535 + 0.5).astype(">u2").reshape(h, -1)
    raw = np.concatenate([np.zeros((h, 1), np.uint8), q.view(np.uint8)], 1).tobytes()
    out = _PNG_SIGNATURE + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, ctype, 0, 0, 0))
    if icc:
        out += _chunk(b"iCCP", b"ICC profile\0\0" + zlib.compress(icc))
    return out + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")


# --- Radiance HDR --------------------------------------------------------------------------------


def is_hdr(data: bytes) -> bool:
    return data.startswith(b"#?RADIANCE") or data.startswith(b"#?RGBE")


def read_hdr(data: bytes, *, limits: Limits | None = None) -> np.ndarray:
    """A Radiance RGBE (.hdr) file -> linear-light floats (h, w, 3), unbounded (scene light). ``limits``
    (``palette_thief.limits``; those in force by default) bounds the pixels, raising ``PIL.Image.DecompressionBombError``."""
    if not is_hdr(data):
        raise ValueError("not a Radiance HDR file")
    end = data.find(b"\n\n")
    if end < 0:
        raise ValueError("the HDR header has no end")
    header = data[:end].decode("ascii", "replace")
    if "FORMAT=" in header and "32-bit_rle_rgbe" not in header:
        raise ValueError("only RGBE HDR files are read (not XYZE)")
    exposure = 1.0
    for m in re.finditer(r"^EXPOSURE=\s*([0-9.eE+-]+)", header, re.M):
        try:
            value = float(m.group(1))
        except ValueError:
            continue
        if math.isfinite(value) and value > 0:   # zero, negative or not a number would make every pixel NaN or infinite
            exposure *= value
    if not (math.isfinite(exposure) and exposure > 0):   # the product of several over- or underflowed
        exposure = 1.0
    line_end = data.index(b"\n", end + 2)
    size = data[end + 2:line_end].decode("ascii", "replace").split()
    if len(size) != 4 or size[0] != "-Y" or size[2] != "+X":
        raise ValueError("only top-to-bottom, left-to-right HDR files are read")
    h, w = int(size[1]), int(size[3])
    _check_size(w, h, limits)
    # The fewest bytes a scanline can take (flat, or run-length coded in runs of at most 127): checked before
    # allocating, so a header claiming a huge picture in a tiny file is refused at once.
    if len(data) - line_end - 1 < h * min(4 * w, 4 + 8 * -(-w // 127)):
        raise ValueError("the HDR file is too short for its size")
    buf, pos = memoryview(data), line_end + 1
    out = np.empty((h, w, 4), np.uint8)
    for y in range(h):
        if 8 <= w < 32768 and data[pos:pos + 2] == b"\x02\x02" and not data[pos + 2] & 0x80:
            if (data[pos + 2] << 8 | data[pos + 3]) != w:
                raise ValueError("an HDR scanline has the wrong width")
            pos += 4
            for ch in range(4):   # each channel run-length encoded on its own
                x = 0
                while x < w:
                    if pos >= len(data):
                        raise ValueError("the HDR file is cut short")
                    n = data[pos]
                    if n > 128:
                        n -= 128
                        if x + n > w:
                            raise ValueError("an HDR run overflows its scanline")
                        out[y, x:x + n, ch] = data[pos + 1]
                        pos += 2
                    else:
                        if n == 0 or x + n > w or pos + 1 + n > len(data):
                            raise ValueError("a bad HDR run")
                        out[y, x:x + n, ch] = np.frombuffer(buf[pos + 1:pos + 1 + n], np.uint8)
                        pos += 1 + n
                    x += n
        else:   # a flat scanline (old-style run-length encoding is not read)
            if pos + 4 * w > len(data):
                raise ValueError("the HDR file is cut short")
            out[y] = np.frombuffer(buf[pos:pos + 4 * w], np.uint8).reshape(w, 4)
            pos += 4 * w
    e = out[..., 3].astype(np.int32)
    scale = np.where(e == 0, 0.0, np.ldexp(1.0, e - 136))   # (mantissa + 0.5) / 256 * 2^(e - 128)
    rgb = (out[..., :3] + 0.5) * scale[..., None]
    rgb[e == 0] = 0
    with np.errstate(over="ignore"):   # checked just below
        rgb /= exposure
    if not np.isfinite(rgb).all():
        raise ValueError("the HDR picture's exposure makes its pixels too bright to represent")
    return rgb


def write_hdr(img: np.ndarray) -> bytes:
    """Linear floats (h, w, 3), non-negative -> a Radiance RGBE file (flat scanlines, readable anywhere)."""
    rgb = np.maximum(np.asarray(img, dtype=float), 0)
    h, w, _ = rgb.shape
    top = rgb.max(-1)
    mant, exp = np.frexp(top)
    rgbe = np.zeros((h, w, 4), np.uint8)
    ok = top > 1e-32
    scale = np.where(ok, mant * 256 / np.where(ok, top, 1), 0)
    rgbe[..., :3] = np.clip(rgb * scale[..., None], 0, 255).astype(np.uint8)
    rgbe[..., 3] = np.where(ok, exp + 128, 0)
    head = f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y {h} +X {w}\n".encode()
    return head + rgbe.tobytes()


TONE_MAPS = ("reinhard", "aces", "hable", "clip")

# Hable's filmic curve ("Filmic Tonemapping Operators", 2010, the Uncharted 2 constants): shoulder strength A,
# linear strength B, linear angle C, toe strength D, toe numerator E and denominator F; white W; exposure bias.
_HABLE = (0.15, 0.50, 0.10, 0.20, 0.02, 0.30)
_HABLE_WHITE = 11.2
_HABLE_BIAS = 2.0
_ACES_SCALE = 0.6   # Narkowicz's exposure adjustment, so the fit matches the ACES reference at the same exposure


def _hable(x):
    a, b, c, d, e, f = _HABLE
    return (x * (a * x + c * b) + d * e) / (x * (a * x + b) + d * f) - e / f


def _aces(x):
    return x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14)


def tone_map(lin: np.ndarray, white: float | None = None, operator: str = "reinhard", exposure: float = 0.0) -> np.ndarray:
    """Scene light (linear, unbounded) -> display light, mostly within [0, 1].

    Exposure is set so the 99th percentile of luminance Y lands at 1, then multiplied by 2^``exposure``
    (``exposure`` in stops: +1 is twice as bright). The operator then compresses luminance, L = 2^exposure Y / Y_99:

    ``"reinhard"`` (the default)
        Reinhard et al., "Photographic Tone Reproduction for Digital Images" (SIGGRAPH 2002), eq. 4, the
        extended operator: L_d = L (1 + L / L_white²) / (1 + L), with ``white`` (by default the brightest pixel,
        at least 1) mapping to 1.
    ``"aces"``
        Krzysztof Narkowicz's fit to the ACES reference rendering transform ("ACES Filmic Tone Mapping Curve",
        2016): with x = 0.6 L, L_d = x (2.51 x + 0.03) / (x (2.43 x + 0.59) + 0.14), clipped to [0, 1]. A soft toe
        and shoulder, more contrast than Reinhard's. If ``white`` is given, it is the L that maps to 1.
    ``"hable"``
        John Hable's filmic curve for Uncharted 2 ("Filmic Tonemapping Operators", 2010):
        f(x) = (x (A x + C B) + D E) / (x (A x + B) + D F) - E / F with A = 0.15, B = 0.50, C = 0.10, D = 0.20,
        E = 0.02, F = 0.30; L_d = f(2 L) / f(W), clipped to [0, 1]: Hable's exposure bias of 2, and ``white`` W = 11.2
        by default (so L = W / 2 maps to 1).
    ``"clip"``
        No compression: L_d = min(L / white, 1), ``white`` 1 by default. Highlights burn out.

    Colours are scaled by the change in luminance, L_d / L, so hue and saturation are kept and colours beyond
    sRGB stay (the curves above are usually applied to each channel, which desaturates bright colours).
    """
    if operator not in TONE_MAPS:
        raise InvalidOptionError(f"unknown tone mapping {operator!r}: choose from {', '.join(TONE_MAPS)}")
    exposure = float(exposure)
    if not np.isfinite(exposure):
        raise InvalidOptionError("exposure must be a finite number of stops")
    if white is not None and not (np.isfinite(white) and white > 0):
        raise InvalidOptionError("white must be a positive number")
    lin = np.maximum(np.asarray(lin, dtype=float), 0)
    lum = lin @ np.array([0.2126, 0.7152, 0.0722])
    key = np.percentile(lum, 99) if lum.size else 1.0
    if key <= 0:
        return np.zeros_like(lin)
    lum_s = lum / key
    if exposure:
        lum_s = lum_s * 2.0 ** exposure
    if operator == "reinhard":
        white = max(float(lum_s.max()), 1.0) if white is None else white
        mapped = lum_s * (1 + lum_s / white ** 2) / (1 + lum_s)
    elif operator == "aces":
        mapped = _aces(_ACES_SCALE * lum_s)
        if white is not None:
            mapped = mapped / _aces(_ACES_SCALE * white)
        mapped = np.clip(mapped, 0, 1)
    elif operator == "hable":
        w = _HABLE_WHITE if white is None else white
        mapped = np.clip(_hable(_HABLE_BIAS * lum_s) / _hable(np.float64(w)), 0, 1)
    else:
        mapped = np.minimum(lum_s / (1.0 if white is None else white), 1)
    ratio = np.divide(mapped, lum, out=np.zeros_like(lum), where=lum > 0)
    return lin * ratio[..., None]
