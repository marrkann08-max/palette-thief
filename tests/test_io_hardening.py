"""Reading files: only the supported formats are opened, and every refusal is the documented error naming the file."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from palette_thief import frame_info, iter_frames, load_frames, load_image
from palette_thief.errors import UnreadableFileError
from palette_thief.imageio import READ_FORMATS


def _picture() -> Image.Image:
    return Image.fromarray((np.random.default_rng(0).random((8, 6, 3)) * 255).astype(np.uint8))


@pytest.mark.parametrize("fmt, suffix", [("PNG", ".png"), ("JPEG", ".jpg"), ("GIF", ".gif"), ("WEBP", ".webp"),
                                         ("TIFF", ".tif"), ("BMP", ".bmp")])
def test_every_supported_format_is_read(tmp_path, fmt, suffix):
    assert fmt in READ_FORMATS
    path = tmp_path / f"p{suffix}"
    _picture().save(path, fmt)
    assert load_image(path).shape == (8, 6, 3)


def test_a_multi_picture_jpeg_is_read(tmp_path):
    path = tmp_path / "phone.jpg"
    _picture().save(path, "MPO", save_all=True, append_images=[_picture()])
    with Image.open(path) as img:
        assert img.format == "MPO"
    assert load_image(path).shape == (8, 6, 3)


@pytest.mark.parametrize("fmt", ["TGA", "PPM", "ICO", "PCX", "QOI"])
def test_a_valid_picture_in_another_format_is_refused_naming_the_file(tmp_path, fmt):
    path = tmp_path / f"picture.{fmt.lower()}"
    _picture().save(path, fmt)
    for fn in (lambda: load_image(path), lambda: frame_info(path), lambda: load_frames(path), lambda: list(iter_frames(path))):
        with pytest.raises(UnreadableFileError, match="supported format") as info:
            fn()
        assert str(path) in str(info.value)


def _animation(path, frames: int, side: int) -> None:
    images = [Image.new("L", (side, side), 255 * (i % 2)) for i in range(frames)]
    images[0].save(path, save_all=True, append_images=images[1:], duration=20, loop=0)


def test_load_frames_limits_the_total_but_iter_frames_streams(tmp_path, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 5_000)   # 10,000 pixels in all
    path = tmp_path / "long.gif"
    _animation(path, 4, 64)   # each frame 4,096 pixels: under the limit alone, over it together
    with pytest.raises(UnreadableFileError, match="iter_frames") as info:
        load_frames(path)
    assert str(path) in str(info.value)
    assert len(list(iter_frames(path))) == 4
    frames, _ = load_frames(path, max_side=32)   # shrunk frames are what is held
    assert len(frames) == 4


def test_an_8bit_png_profile_bomb_is_an_unreadable_file_naming_it(tmp_path):
    import zlib

    from palette_thief.rawio import _PNG_SIGNATURE, _chunk

    ihdr = _chunk(b"IHDR", (4).to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes([8, 2, 0, 0, 0]))
    iccp = _chunk(b"iCCP", b"ICC profile\0\0" + zlib.compress(b"\0" * (8 << 20), 9))
    path = tmp_path / "bomb.png"
    path.write_bytes(_PNG_SIGNATURE + ihdr + iccp + _chunk(b"IDAT", zlib.compress(b"\0" * 13)) + _chunk(b"IEND", b""))
    with pytest.raises(UnreadableFileError) as info:
        load_image(path)
    assert str(path) in str(info.value)


def test_a_16bit_png_profile_over_1mb_is_refused(tmp_path):
    from palette_thief.rawio import write_png16

    path = tmp_path / "big-profile.png"
    path.write_bytes(write_png16(np.zeros((2, 2, 3)), b"\0" * ((1 << 20) + 1)))
    with pytest.raises(UnreadableFileError, match="colour profile"):
        load_image(path)


@pytest.mark.parametrize("exposure", ["0", "-2", "nan", "inf", "1e-320"])
def test_a_broken_hdr_exposure_never_gives_nan(tmp_path, exposure):
    from palette_thief.rawio import read_hdr

    data = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\nEXPOSURE=" + exposure.encode() + b"\n\n-Y 2 +X 2\n" + bytes([128, 128, 128, 129] * 4)
    try:
        lin = read_hdr(data)
    except ValueError:
        return
    assert np.isfinite(lin).all() and lin.max() > 0
    path = tmp_path / "x.hdr"
    path.write_bytes(data)
    assert np.isfinite(load_image(path)).all()


def test_hdr_exposures_that_are_ignored_leave_the_picture_as_without_them():
    from palette_thief.rawio import read_hdr

    body = b"\n\n-Y 2 +X 2\n" + bytes([128, 128, 128, 129] * 4)
    plain = read_hdr(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe" + body)
    assert np.array_equal(read_hdr(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\nEXPOSURE=0" + body), plain)
    assert np.allclose(read_hdr(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\nEXPOSURE=2\nEXPOSURE=0" + body), plain / 2)


def _with_gamma(profile: bytes, gamma: float) -> bytes:
    import struct

    p = bytearray(profile)
    (count,) = struct.unpack_from(">I", p, 128)
    for i in range(count):
        sig, off, _ = struct.unpack_from(">4sII", p, 132 + 12 * i)
        if sig == b"rTRC":
            struct.pack_into(">4sxxxxHxxi", p, off, b"para", 0, round(gamma * 65536))
    return bytes(p)


@pytest.mark.parametrize("gamma", [-1.0, 0.0])
def test_a_tone_curve_without_a_positive_gamma_makes_the_profile_unusable(tmp_path, gamma):
    import warnings

    from palette_thief.icc import display_p3_profile, matrix_profile
    from palette_thief.rawio import write_png16
    from palette_thief.warnings import PaletteThiefWarning, StrictModeError

    profile = _with_gamma(display_p3_profile(), gamma)
    assert matrix_profile(profile) is None
    path = tmp_path / "gamma.png"
    path.write_bytes(write_png16(np.random.default_rng(0).random((4, 4, 3)), profile))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", PaletteThiefWarning)
        assert np.isfinite(load_image(path)).all()
        assert np.isfinite(load_image(path, wide=True)).all()
    with pytest.raises(StrictModeError):
        load_image(path, strict=True)


@pytest.mark.parametrize("save", ["image", "frames"])
def test_writing_into_a_missing_folder_names_the_output_not_its_temporary_file(tmp_path, save):
    from palette_thief.imageio import save_frames, save_image

    out = tmp_path / "missing" / "out.png"
    picture = np.zeros((4, 4, 3))
    with pytest.raises(FileNotFoundError) as info:
        save_image(picture, out) if save == "image" else save_frames([picture, picture], out)
    assert info.value.filename == str(out)
    assert ".part" not in str(info.value)


def test_writing_over_a_folder_names_the_output(tmp_path):
    from palette_thief.imageio import save_image

    out = tmp_path / "folder.png"
    out.mkdir()
    with pytest.raises(OSError) as info:
        save_image(np.zeros((4, 4, 3)), out)
    assert info.value.filename == str(out)
    assert list(tmp_path.iterdir()) == [out] and not list(out.iterdir())   # no temporary file left behind


def test_unknown_options_are_invalid_option_errors(tmp_path):
    from palette_thief.errors import InvalidOptionError
    from palette_thief.icc import adaptation_matrix, display_p3_profile, matrix_profile
    from palette_thief.rawio import tone_map, write_hdr

    with pytest.raises(InvalidOptionError, match="chromatic adaptation"):
        load_image("scene:sunset", adaptation="bogus")
    with pytest.raises(InvalidOptionError, match="chromatic adaptation"):
        matrix_profile(display_p3_profile(), "bogus")
    with pytest.raises(InvalidOptionError, match="chromatic adaptation"):
        adaptation_matrix([1, 1, 1], [1, 1, 1], "bogus")
    with pytest.raises(InvalidOptionError, match="tone mapping"):
        load_image("scene:sunset", tone_map="drago")
    with pytest.raises(InvalidOptionError, match="tone mapping"):
        tone_map(np.ones((2, 2, 3)), operator="drago")
    path = tmp_path / "a.hdr"
    path.write_bytes(write_hdr(np.ones((2, 2, 3))))
    for options in ({"exposure": float("nan")}, {"white": 0.0}):   # the caller's mistake, not a damaged file
        with pytest.raises(InvalidOptionError):
            load_image(path, **options)
