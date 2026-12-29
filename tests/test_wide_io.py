"""Wide-gamut and high-precision files: ICC matrix profiles in float, Display P3 output, 16-bit PNG, Radiance HDR."""

import io
import struct
import zlib

import numpy as np
import pytest
from PIL import Image, ImageCms, ImageOps
from test_icc import matrix_profile as gamma_profile

from palette_thief import WideImage, from_display_p3, load_image, palette, save_image, to_display_p3
from palette_thief.icc import display_p3_profile, matrix_profile
from palette_thief.imageio import _orient
from palette_thief.rawio import _chunk, read_hdr, read_png, tone_map, write_hdr, write_png16
from palette_thief.wide import in_display_p3, in_srgb

SRGB = ImageCms.createProfile("sRGB")


def _lcms_to_srgb(pixels: np.ndarray, icc: bytes) -> np.ndarray:
    src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
    out = ImageCms.profileToProfile(Image.fromarray(pixels), src, SRGB, renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                                    outputMode="RGB")
    return np.asarray(out, dtype=float)


@pytest.mark.parametrize("icc", [display_p3_profile(), gamma_profile()], ids=["display-p3", "gamma-2.2"])
def test_float_conversion_agrees_with_littlecms(icc):
    """Where the colours fit sRGB, our float conversion and LittleCMS's 8-bit one agree to under one 8-bit step."""
    pixels = np.random.default_rng(0).integers(0, 256, (64, 64, 3), dtype=np.uint8)
    ours = matrix_profile(icc).to_srgb(pixels / 255) * 255
    theirs = _lcms_to_srgb(pixels, icc)
    assert np.abs(np.clip(ours, 0, 255) - theirs).max() < 1.0


def test_display_p3_profile_is_read_back_as_display_p3():
    profile = matrix_profile(display_p3_profile())
    p3 = np.random.default_rng(1).random((500, 3))
    assert np.allclose(profile.to_srgb(p3), from_display_p3(p3), atol=5e-4)   # s15Fixed16 rounding of the colorants
    assert ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(display_p3_profile()))).strip() == "Display P3"
    assert not profile.is_srgb()
    assert matrix_profile(ImageCms.ImageCmsProfile(SRGB).tobytes()).is_srgb()
    assert matrix_profile(b"not a profile") is None
    assert matrix_profile(display_p3_profile()[:140]) is None


def test_wide_loading_keeps_colours_beyond_srgb(tmp_path):
    p3 = np.zeros((8, 24, 3), np.uint8)
    p3[:, :8] = (250, 20, 10)
    p3[:, 8:16] = (20, 240, 40)
    p3[:, 16:] = (120, 120, 120)
    path = tmp_path / "p3.png"
    Image.fromarray(p3).save(path, icc_profile=display_p3_profile())
    wide = load_image(path, wide=True)
    assert isinstance(wide, WideImage)
    assert not in_srgb(wide[0, 0]) and not in_srgb(wide[0, 10]) and in_srgb(wide[0, 20])
    assert np.allclose(to_display_p3(wide[0, :8]), p3[0, :8] / 255, atol=1e-3)
    narrow = load_image(path)   # as before: LittleCMS into sRGB, clipped
    assert type(narrow) is np.ndarray and narrow.min() >= 0 and narrow.max() <= 1
    colours, _ = palette(wide, 3, gamut="p3")
    assert (~in_srgb(colours)).sum() == 2
    # an untagged picture loads as the same numbers, wide or not
    plain = tmp_path / "plain.png"
    Image.fromarray(p3).save(plain)
    assert np.array_equal(np.asarray(load_image(plain, wide=True)), load_image(plain))


def _png_with_filters(img16: np.ndarray, kinds) -> bytes:
    """A 16-bit RGB PNG whose rows use the given filters (0-4), encoded the straightforward way."""
    h, w, _ = img16.shape
    raw = img16.astype(">u2").reshape(h, -1).view(np.uint8).astype(np.int32)
    bpp = 6
    rows = []
    for y in range(h):
        x = raw[y]
        a = np.concatenate([np.zeros(bpp, np.int32), x[:-bpp]])
        b = raw[y - 1] if y else np.zeros_like(x)
        c = np.concatenate([np.zeros(bpp, np.int32), b[:-bpp]])
        p = a + b - c
        pa, pb, pc = np.abs(p - a), np.abs(p - b), np.abs(p - c)
        paeth = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c))
        pred = [np.zeros_like(x), a, b, (a + b) // 2, paeth][kinds[y]]
        rows.append(bytes([kinds[y]]) + ((x - pred) & 255).astype(np.uint8).tobytes())
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(b"".join(rows))) + _chunk(b"IEND", b""))


def test_png_decoder_undoes_every_filter():
    rng = np.random.default_rng(2)
    img = rng.integers(0, 65536, (23, 17, 3)).astype(np.uint16)
    for kinds in (rng.integers(0, 5, 23), np.full(23, 4), np.array([0, 1, 2] * 7 + [1, 2])):
        got, _ = read_png(_png_with_filters(img, kinds))
        assert np.array_equal(np.round(got * 65535).astype(np.uint16), img)


def test_png_decoder_matches_pillow_on_8_bit_photos():
    photo = (load_image("scene:sunset", max_side=200) * 255).round().astype(np.uint8)
    for mode in ("RGB", "RGBA", "L", "LA"):
        buf = io.BytesIO()
        Image.fromarray(photo).convert(mode).save(buf, "PNG")
        got, _ = read_png(buf.getvalue())
        ref = np.asarray(Image.open(io.BytesIO(buf.getvalue())), float) / 255
        assert np.array_equal(got, ref.reshape(got.shape))


def test_16_bit_png_round_trip(tmp_path):
    rng = np.random.default_rng(3)
    img = rng.random((30, 40, 4))
    save_image(img, tmp_path / "a.png", depth=16)
    assert Image.open(tmp_path / "a.png").info.get("icc_profile") is None
    back = load_image(tmp_path / "a.png", alpha=True)
    assert back.shape == img.shape and np.abs(back - img).max() <= 0.5 / 65535 + 1e-12
    assert load_image(tmp_path / "a.png").shape == (30, 40, 3)
    small = load_image(tmp_path / "a.png", max_side=20)
    assert small.shape == (15, 20, 3)
    grey = rng.integers(0, 65536, (9, 11)).astype(np.uint16)
    Image.fromarray(grey).save(tmp_path / "g.png")
    assert np.allclose(load_image(tmp_path / "g.png")[..., 0], grey / 65535)
    with pytest.raises(ValueError, match="PNG"):
        save_image(img, tmp_path / "a.jpg", depth=16)
    with pytest.raises(ValueError, match="depth"):
        save_image(img, tmp_path / "a.png", depth=12)


def test_exif_orientations_match_pillow():
    arr = np.arange(2 * 3 * 3).reshape(2, 3, 3).astype(np.uint8)
    for o in range(1, 9):
        im = Image.fromarray(arr)
        exif = im.getexif()
        exif[0x0112] = o
        buf = io.BytesIO()
        im.save(buf, "PNG", exif=exif)
        ref = np.asarray(ImageOps.exif_transpose(Image.open(io.BytesIO(buf.getvalue()))))
        assert np.array_equal(_orient(arr, o), ref), o


def test_wide_pictures_are_saved_in_display_p3(tmp_path):
    y, x = np.mgrid[0:20, 0:30] / np.array([19, 29])[:, None, None]
    p3 = np.stack([x, y, 1 - x * y], -1)   # smooth, so the lossy formats can keep it
    wide = WideImage(from_display_p3(p3))
    for name, depth, tol in (("w.png", 8, 0.5 / 255), ("w16.png", 16, 0.5 / 65535), ("w.jpg", 8, 0.02), ("w.webp", 8, 0.02)):
        save_image(wide, tmp_path / name, depth=depth)
        assert Image.open(tmp_path / name).info.get("icc_profile") == display_p3_profile()
        back = load_image(tmp_path / name, wide=True)
        err = np.abs(to_display_p3(back) - p3)
        # + 5e-4: the profile stores its colorants as s15Fixed16 numbers, a little rounded
        assert (np.median(err) if name.endswith(("jpg", "webp")) else err.max()) <= tol + 5e-4, name
    # read by LittleCMS, as other programs would: the colours arrive in sRGB as close as sRGB allows
    narrow = load_image(tmp_path / "w.png")
    inside = in_srgb(wide.reshape(-1, 3))
    err = np.abs(narrow.reshape(-1, 3)[inside] - np.asarray(wide).reshape(-1, 3)[inside])
    assert np.median(err) < 1 / 255 and err.max() < 7 / 255   # 8-bit P3 values, then LittleCMS's 8-bit lookup
    with pytest.raises(ValueError, match="profile"):
        save_image(wide, tmp_path / "w.gif")


def _rle_hdr(rgbe: np.ndarray) -> bytes:
    """A Radiance file with each scanline's channels run-length encoded (runs and literals)."""
    h, w, _ = rgbe.shape
    out = bytearray(f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\nEXPOSURE=2\n\n-Y {h} +X {w}\n".encode())
    for y in range(h):
        out += bytes([2, 2, w >> 8, w & 255])
        for ch in range(4):
            line, x = rgbe[y, :, ch], 0
            while x < w:
                run = 1
                while x + run < w and run < 127 and line[x + run] == line[x]:
                    run += 1
                if run >= 3:
                    out += bytes([128 + run, line[x]])
                    x += run
                else:
                    n = min(128, w - x)
                    out += bytes([n]) + bytes(line[x:x + n])
                    x += n
    return bytes(out)


def test_radiance_hdr(tmp_path):
    rng = np.random.default_rng(5)
    light = rng.random((12, 40, 3)) * np.repeat([1.0, 10.0, 300.0], 4)[:, None, None]
    back = read_hdr(write_hdr(light))
    # RGBE keeps 8 bits of mantissa under the brightest channel's exponent
    assert np.all(np.abs(back - light) <= light.max(-1, keepdims=True) / 128)
    flat = write_hdr(light)
    rgbe = np.frombuffer(flat[flat.index(b"+X 40\n") + 6:], np.uint8).reshape(12, 40, 4).copy()
    rgbe[:, 10:30] = rgbe[:, 10:11]   # long runs, for the run-length code
    rle = read_hdr(_rle_hdr(rgbe))
    plain = read_hdr(flat[:flat.index(b"+X 40\n") + 6] + rgbe.tobytes())
    assert np.allclose(rle * 2, plain)   # EXPOSURE=2 halves the light
    (tmp_path / "a.hdr").write_bytes(write_hdr(light))
    shown = load_image(tmp_path / "a.hdr")
    assert shown.shape == light.shape and shown.min() >= 0 and shown.max() <= 1
    wide = load_image(tmp_path / "a.hdr", wide=True)
    assert isinstance(wide, WideImage) and in_display_p3(np.clip(np.asarray(wide), 0, None).reshape(-1, 3), 0.6).all()
    palette(wide, 3, gamut="p3")


def test_tone_map_keeps_hue_and_order():
    light = np.array([[[0.01, 0.02, 0.005], [1.0, 0.5, 0.25], [100.0, 50.0, 25.0], [1000.0, 1000.0, 1000.0]]])
    out = tone_map(light)
    lum = out @ np.array([0.2126, 0.7152, 0.0722])
    assert np.all(np.diff(lum[0]) > 0) and lum.max() <= 1 + 1e-9
    assert np.allclose(out[0, 1] / out[0, 1].sum(), light[0, 1] / light[0, 1].sum())   # same chromaticity
    assert np.array_equal(tone_map(np.zeros((2, 2, 3))), np.zeros((2, 2, 3)))


def test_damaged_precise_files_raise_oserror(tmp_path):
    rng = np.random.default_rng(6)
    seeds = {"a.png": write_png16(rng.random((16, 16, 3)), display_p3_profile()), "a.hdr": write_hdr(rng.random((16, 16, 3)) * 5)}
    rgbe = np.frombuffer(seeds["a.hdr"][seeds["a.hdr"].index(b"+X 16\n") + 6:], np.uint8).reshape(16, 16, 4)
    seeds["b.hdr"] = _rle_hdr(rgbe)
    for name, data in seeds.items():
        for trial in range(60):
            bad = bytearray(data)
            kind = trial % 3
            if kind == 0:
                del bad[rng.integers(20, len(bad)):]
            elif kind == 1:
                for i in rng.integers(10, len(bad), 4):
                    bad[i] = rng.integers(0, 256)
            else:
                i = rng.integers(10, len(bad))
                bad[i:i] = rng.integers(0, 256, 9).astype(np.uint8).tobytes()
            path = tmp_path / name
            path.write_bytes(bytes(bad))
            try:
                load_image(path)
            except OSError:
                pass


def test_cli_wide_and_depth(tmp_path):
    from palette_thief.cli import main

    p3 = np.zeros((16, 32, 3), np.uint8)
    p3[:, :16] = (250, 20, 10)
    p3[:, 16:] = (20, 240, 40)
    src = tmp_path / "p3.png"
    Image.fromarray(p3).save(src, icc_profile=display_p3_profile())
    css = tmp_path / "p.css"
    assert main(["extract", str(src), "-k", "2", "--wide", "-o", str(css)]) == 0
    assert "color(display-p3" in css.read_text()
    out = tmp_path / "o.png"
    assert main(["transfer", str(src), str(src), "-k", "2", "--wide", "--depth", "16", "-o", str(out)]) == 0
    assert Image.open(out).info.get("icc_profile") == display_p3_profile()
    back = load_image(out, wide=True)
    assert not in_srgb(back.reshape(-1, 3)).all()
