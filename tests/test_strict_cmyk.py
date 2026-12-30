"""Approximate reads (warned about, or refused with strict=True), 16-bit grey TIFFs, and CMYK pictures."""
from __future__ import annotations

import io
import struct
import warnings
import zlib

import numpy as np
import pytest
from PIL import Image, ImageCms

from palette_thief import PaletteThiefWarning, StrictModeError, WideImage, load_image, rgb_to_lab
from palette_thief.icc import display_p3_profile
from palette_thief.rawio import _chunk, write_hdr, write_png16

ADAM7 = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))


# ---------- writing test files that Pillow can't ----------

def _interlaced_png16(img16: np.ndarray, icc: bytes | None = None) -> bytes:
    """An Adam7-interlaced 16-bit PNG (every row unfiltered)."""
    a = img16 if img16.ndim == 3 else img16[..., None]
    h, w, ch = a.shape
    raw = b""
    for x0, y0, dx, dy in ADAM7:
        sub = a[y0::dy, x0::dx]
        if sub.size:
            raw += b"".join(b"\0" + row.tobytes() for row in sub.astype(">u2"))
    out = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, {1: 0, 2: 4, 3: 2, 4: 6}[ch], 0, 0, 1))
    if icc:
        out += _chunk(b"iCCP", b"p\0\0" + zlib.compress(icc))
    return out + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def _tiff16_rgb(img16: np.ndarray) -> bytes:
    """An uncompressed little-endian 16-bit RGB TIFF, one strip."""
    h, w, _ = img16.shape
    data = img16.astype("<u2").tobytes()
    n = 10
    bps_at = 8 + 2 + 12 * n + 4
    data_at = bps_at + 6

    def entry(tag, kind, count, value):
        return struct.pack("<HHI", tag, kind, count) + value

    short, long_ = (lambda v: struct.pack("<HH", v, 0)), (lambda v: struct.pack("<I", v))
    entries = [entry(256, 4, 1, long_(w)), entry(257, 4, 1, long_(h)), entry(258, 3, 3, long_(bps_at)), entry(259, 3, 1, short(1)),
               entry(262, 3, 1, short(2)), entry(273, 4, 1, long_(data_at)), entry(277, 3, 1, short(3)), entry(278, 4, 1, long_(h)),
               entry(279, 4, 1, long_(len(data))), entry(284, 3, 1, short(1))]
    ifd = struct.pack("<H", n) + b"".join(entries) + struct.pack("<I", 0)
    return b"II*\0" + struct.pack("<I", 8) + ifd + struct.pack("<3H", 16, 16, 16) + data


def _s15(v: float) -> bytes:
    return struct.pack(">i", round(v * 65536))


def lut_profile(space: bytes, corner_lab, name: str = "Test LUT profile") -> bytes:
    """A minimal ICC v2 input profile whose only transform is an A2B0 'mft2' lookup table with two grid points
    per channel: device values -> CIELAB (D50) at each corner of the device cube, ``corner_lab(corner)``,
    interpolated between. ``space`` is b"RGB " or b"CMYK"."""
    ch = 4 if space == b"CMYK" else 3
    corners = np.array(np.meshgrid(*[[0, 1]] * ch, indexing="ij")).reshape(ch, -1).T   # first channel slowest
    lab = np.array([corner_lab(c) for c in corners], dtype=float)
    enc = np.stack([lab[:, 0] * 652.8, (lab[:, 1] + 128) * 256, (lab[:, 2] + 128) * 256], -1)   # v2 16-bit Lab
    clut = np.clip(np.round(enc), 0, 65535).astype(">u2").tobytes()
    identity = b"".join(_s15(v) for v in (1, 0, 0, 0, 1, 0, 0, 0, 1))
    ramp = struct.pack(">2H", 0, 65535)
    a2b0 = (b"mft2\0\0\0\0" + bytes([ch, 3, 2, 0]) + identity + struct.pack(">HH", 2, 2) + ramp * ch + clut + ramp * 3)
    text = name.encode("ascii") + b"\0"
    desc = b"desc\0\0\0\0" + struct.pack(">I", len(text)) + text + b"\0" * 4 + b"\0" * 4 + b"\0" * 3 + b"\0" * 67
    tags = [(b"desc", desc), (b"wtpt", b"XYZ \0\0\0\0" + _s15(0.9642) + _s15(1.0) + _s15(0.8249)),
            (b"cprt", b"text\0\0\0\0no copyright\0"), (b"A2B0", a2b0)]
    offset = 128 + 4 + 12 * len(tags)
    table, body = b"", b""
    for sig, data in tags:
        table += sig + struct.pack(">II", offset + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    size = offset + len(body)
    header = (struct.pack(">I", size) + b"\0" * 4 + struct.pack(">I", 0x02100000) + b"scnr" + space + b"Lab "
              + b"\0" * 12 + b"acsp" + b"\0" * 24 + struct.pack(">I", 0) + _s15(0.9642) + _s15(1.0) + _s15(0.8249))
    header += b"\0" * (128 - len(header))
    return header + struct.pack(">I", len(tags)) + table + body


def _naive_cmyk(cmyk: np.ndarray) -> np.ndarray:
    c = np.asarray(cmyk, dtype=float) / 255
    return (1 - c[..., :3]) * (1 - c[..., 3:])


def _tinted_cmyk_lab(corner):
    """The naive CMYK colour at the corner, made warmer (a* + 8), so the profile's effect is visible."""
    lab = rgb_to_lab(_naive_cmyk(np.array(corner) * 255))
    return lab + [0, 8, 0]


RGB_LUT = lut_profile(b"RGB ", lambda c: rgb_to_lab(np.array(c, float)), "Test RGB LUT")
CMYK_LUT = lut_profile(b"CMYK", _tinted_cmyk_lab, "Test CMYK LUT")


def _quiet(fn, *args, **kwargs):
    """Call, failing if any warning at all is raised."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return fn(*args, **kwargs)


def test_warning_and_error_types():
    assert issubclass(PaletteThiefWarning, UserWarning)
    assert issubclass(StrictModeError, ValueError)


def test_ordinary_files_raise_no_warnings(tmp_path):
    rng = np.random.default_rng(0)
    px = (rng.random((6, 7, 3)) * 255).astype(np.uint8)
    Image.fromarray(px).save(tmp_path / "plain.png")
    Image.fromarray(px).save(tmp_path / "p3.png", icc_profile=display_p3_profile())
    Image.fromarray(px).save(tmp_path / "rgb-lut.png", icc_profile=RGB_LUT)   # LittleCMS, into sRGB: what was asked
    (tmp_path / "a16.png").write_bytes(write_png16(rng.random((5, 5, 3)), display_p3_profile()))
    (tmp_path / "a.hdr").write_bytes(write_hdr(rng.random((5, 5, 3)) * 4))
    Image.fromarray(np.dstack([px[..., :1]] * 4)[..., :4], "CMYK").save(tmp_path / "c.jpg", icc_profile=CMYK_LUT)
    for name in ("plain.png", "p3.png", "rgb-lut.png", "a16.png", "a.hdr", "c.jpg"):
        _quiet(load_image, tmp_path / name, strict=True)
    for name in ("plain.png", "p3.png", "a16.png", "a.hdr"):
        _quiet(load_image, tmp_path / name, wide=True, strict=True)


def test_wide_with_a_profile_only_littlecms_can_apply(tmp_path):
    px = (np.random.default_rng(1).random((4, 5, 3)) * 255).astype(np.uint8)
    Image.fromarray(px).save(tmp_path / "lut.png", icc_profile=RGB_LUT)
    with pytest.warns(PaletteThiefWarning, match="not a matrix/TRC profile"):
        wide = load_image(tmp_path / "lut.png", wide=True)
    assert isinstance(wide, WideImage)
    assert np.array_equal(np.asarray(wide), _quiet(load_image, tmp_path / "lut.png"))   # read as without wide
    with pytest.raises(StrictModeError, match="LittleCMS"):
        load_image(tmp_path / "lut.png", wide=True, strict=True)
    # a CMYK picture with its profile, read wide: the same 8-bit route
    Image.new("CMYK", (3, 3), (10, 200, 30, 5)).save(tmp_path / "c.tif", icc_profile=CMYK_LUT)
    with pytest.warns(PaletteThiefWarning, match="not a matrix/TRC"):
        load_image(tmp_path / "c.tif", wide=True)
    with pytest.raises(StrictModeError):
        load_image(tmp_path / "c.tif", wide=True, strict=True)


def test_16_bit_pictures_pillow_reads_in_8_bits(tmp_path):
    rng = np.random.default_rng(2)
    img16 = (rng.random((9, 11, 3)) * 65535).astype(np.uint16)
    files = {"i.png": _interlaced_png16(img16), "t.tif": _tiff16_rgb(img16),
             "lut16.png": write_png16(img16 / 65535, RGB_LUT)}   # a 16-bit PNG whose profile only LittleCMS can apply
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
        with pytest.warns(PaletteThiefWarning, match="16-bit"):
            got = load_image(tmp_path / name)
        if name != "lut16.png":
            assert np.abs(got - img16 / 65535).max() <= 1 / 255 + 1e-9   # right, to 8 bits
        with pytest.raises(StrictModeError, match="8 bits"):
            load_image(tmp_path / name, strict=True)


def test_16_bit_grey_is_read_in_full(tmp_path):
    rng = np.random.default_rng(3)
    grey = (rng.random((7, 9)) * 65535).astype(np.uint16)
    Image.fromarray(grey).save(tmp_path / "g.tif")             # Pillow opens it as I;16 (it used to come out white)
    (tmp_path / "gi.png").write_bytes(_interlaced_png16(grey))
    for name in ("g.tif", "gi.png"):
        out = _quiet(load_image, tmp_path / name, strict=True)
        assert out.shape == (7, 9, 3)
        assert np.allclose(out, (grey / 65535)[..., None], atol=1e-12)
        small = _quiet(load_image, tmp_path / name, max_side=4)
        assert max(small.shape[:2]) == 4
        wide = _quiet(load_image, tmp_path / name, wide=True)
        assert isinstance(wide, WideImage) and np.allclose(wide, out)
    # a grey profile can't be applied to the 16-bit greys: said so
    Image.fromarray(grey).save(tmp_path / "gp.tif", tiffinfo={34675: RGB_LUT})
    if Image.open(tmp_path / "gp.tif").info.get("icc_profile"):
        with pytest.warns(PaletteThiefWarning, match="16-bit grey"):
            load_image(tmp_path / "gp.tif")


def test_unreadable_or_unfitting_profiles(tmp_path):
    px = np.full((3, 3, 3), 120, np.uint8)
    Image.fromarray(px).save(tmp_path / "bad.png", icc_profile=b"definitely not an ICC profile" * 10)
    with pytest.warns(PaletteThiefWarning, match="can't be read"):
        out = load_image(tmp_path / "bad.png")
    assert np.allclose(out * 255, 120)   # taken as sRGB
    with pytest.raises(StrictModeError, match="can't be read"):
        load_image(tmp_path / "bad.png", strict=True)
    with pytest.raises(StrictModeError):
        load_image(tmp_path / "bad.png", wide=True, strict=True)
    # a CMYK profile on an RGB picture
    Image.fromarray(px).save(tmp_path / "wrong.png", icc_profile=CMYK_LUT)
    with pytest.warns(PaletteThiefWarning, match="doesn't fit"):
        load_image(tmp_path / "wrong.png")
    with pytest.raises(StrictModeError, match="doesn't fit"):
        load_image(tmp_path / "wrong.png", strict=True)


CMYK = np.array([[[0, 0, 0, 0], [255, 0, 0, 0], [0, 255, 0, 0], [0, 0, 255, 0]],
                 [[0, 0, 0, 255], [200, 30, 0, 50], [10, 120, 230, 20], [128, 128, 128, 0]]], np.uint8)


def _blocks(cmyk: np.ndarray, n: int = 8) -> np.ndarray:
    """Each pixel as an n x n block, so JPEG's 8 x 8 transform keeps flat colours nearly exact."""
    return np.repeat(np.repeat(cmyk, n, 0), n, 1)


@pytest.mark.parametrize("suffix", [".jpg", ".tif"])
def test_cmyk_without_a_profile_is_converted_naively_with_a_warning(tmp_path, suffix):
    path = tmp_path / f"c{suffix}"
    Image.fromarray(_blocks(CMYK), "CMYK").save(path, quality=100) if suffix == ".jpg" else Image.fromarray(CMYK, "CMYK").save(path)
    with pytest.warns(PaletteThiefWarning, match="CMYK picture with no colour profile"):
        out = load_image(path)
    want = _naive_cmyk(CMYK)
    got = out[4::8, 4::8] if suffix == ".jpg" else out
    assert np.abs(got - want).max() <= (6 if suffix == ".jpg" else 1) / 255
    with pytest.raises(StrictModeError, match="CMYK"):
        load_image(path, strict=True)


def test_adobe_inverted_cmyk_jpeg(tmp_path):
    # Pillow writes CMYK JPEGs the way Photoshop does, inverted, with an Adobe APP14 marker saying so; reading,
    # it sees the marker and inverts back. Without that a cyan patch would come out red.
    path = tmp_path / "adobe.jpg"
    Image.fromarray(_blocks(CMYK), "CMYK").save(path, quality=100)
    data = path.read_bytes()
    app14 = data.find(b"\xff\xee")
    assert app14 > 0 and data[app14 + 4:app14 + 9] == b"Adobe"
    with Image.open(path) as img:
        assert img.mode == "CMYK" and img.info.get("adobe") and img.tile[0][3] in ("CMYK;I", ("CMYK;I", ""))
        assert np.abs(np.asarray(img)[4::8, 4::8].astype(int) - CMYK).max() <= 6
    with pytest.warns(PaletteThiefWarning):
        out = load_image(path)
    cyan = out[8 * 0 + 4, 8 * 1 + 4]
    assert cyan[0] < 0.05 and cyan[1] > 0.95 and cyan[2] > 0.95


@pytest.mark.parametrize("suffix", [".jpg", ".tif"])
def test_cmyk_with_a_profile_uses_littlecms(tmp_path, suffix):
    path = tmp_path / f"p{suffix}"
    pic = Image.fromarray(_blocks(CMYK), "CMYK")
    pic.save(path, icc_profile=CMYK_LUT, **({"quality": 100} if suffix == ".jpg" else {}))
    out = _quiet(load_image, path, strict=True)
    with Image.open(path) as img:
        assert img.info["icc_profile"] == CMYK_LUT
        ref = ImageCms.profileToProfile(img, ImageCms.ImageCmsProfile(io.BytesIO(CMYK_LUT)), SRGB,
                                        renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC, outputMode="RGB")
    assert np.array_equal(out, np.asarray(ref, dtype=float) / 255)
    # the profile's colours, not the naive conversion's (LittleCMS keeps paper white, relative colorimetric, and
    # moves the rest by up to the profile's tint)
    naive = _naive_cmyk(CMYK)
    got = out[4::8, 4::8]
    assert np.abs(got - naive).max() > 20 / 255
    assert np.allclose(got[0, 0], 1, atol=1 / 255)
