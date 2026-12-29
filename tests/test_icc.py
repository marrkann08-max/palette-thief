"""Pictures with embedded ICC colour profiles are converted to sRGB when loaded."""
import struct

import numpy as np
import pytest
from PIL import Image, ImageCms

from palette_thief import PaletteThiefWarning, load_image
from palette_thief.imageio import load_frames, to_srgb

# Display P3 primaries, adapted to D50 as an ICC profile stores them.
P3 = {"rXYZ": (0.5151, 0.2412, -0.0011), "gXYZ": (0.2920, 0.6922, 0.0419), "bXYZ": (0.1571, 0.0666, 0.7841)}
D50 = (0.9642, 1.0, 0.8249)


def _s15(v: float) -> bytes:
    return struct.pack(">i", round(v * 65536))


def matrix_profile(primaries: dict = P3, gamma: float = 2.2) -> bytes:
    """A minimal ICC v2 RGB display profile: three primaries, a white point and one gamma curve."""
    xyz = lambda v: b"XYZ " + b"\0" * 4 + b"".join(_s15(c) for c in v)  # noqa: E731
    curve = b"curv" + b"\0" * 4 + struct.pack(">IH", 1, round(gamma * 256)) + b"\0\0"
    tags = [("wtpt", xyz(D50))] + [(k, xyz(v)) for k, v in primaries.items()] + [(t, curve) for t in ("rTRC", "gTRC", "bTRC")]
    offset = 128 + 4 + 12 * len(tags)
    table, data = b"", b""
    for sig, body in tags:
        table += sig.encode() + struct.pack(">II", offset + len(data), len(body))
        data += body
    size = offset + len(data)
    header = struct.pack(">I", size) + b"\0" * 4 + struct.pack(">I", 0x02100000) + b"mntrRGB XYZ "
    header += b"\0" * 12 + b"acsp" + b"\0" * 24 + b"\0" * 4 + b"".join(_s15(c) for c in D50)
    header += b"\0" * (128 - len(header))
    return header + struct.pack(">I", len(tags)) + table + data


def test_display_p3_picture_is_converted_to_srgb(tmp_path):
    path = tmp_path / "p3.png"
    Image.new("RGB", (8, 8), (200, 100, 50)).save(path, icc_profile=matrix_profile())
    plain = tmp_path / "plain.png"
    Image.new("RGB", (8, 8), (200, 100, 50)).save(plain)

    tagged = load_image(path)[0, 0] * 255
    untagged = load_image(plain)[0, 0] * 255
    assert np.allclose(untagged, (200, 100, 50))
    # P3 is wider than sRGB: the same numbers mean a more saturated orange, so in sRGB red rises and green, blue fall.
    assert tagged[0] > 205 and tagged[1] < 98 and tagged[2] < 45


def test_srgb_and_untagged_pictures_are_left_alone(tmp_path):
    rng = np.random.default_rng(0)
    pixels = rng.integers(0, 256, (16, 16, 3), dtype=np.uint8)
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.fromarray(pixels).save(tmp_path / "srgb.png", icc_profile=srgb)
    Image.fromarray(pixels).save(tmp_path / "none.png")
    for name in ("srgb.png", "none.png"):
        assert np.array_equal(np.round(load_image(tmp_path / name) * 255).astype(np.uint8), pixels)


def test_unreadable_profile_falls_back_to_plain_numbers():
    img = Image.new("RGB", (2, 2), (10, 20, 30))
    img.info["icc_profile"] = b"not a profile"
    assert to_srgb(img).getpixel((0, 0)) == (10, 20, 30)


def test_transparency_survives_conversion(tmp_path):
    img = Image.new("RGBA", (4, 4), (200, 100, 50, 255))
    img.putpixel((0, 0), (0, 0, 0, 0))
    img.save(tmp_path / "a.png", icc_profile=matrix_profile())
    out = load_image(tmp_path / "a.png", alpha=True)
    assert out.shape == (4, 4, 4)
    assert out[0, 0, 3] == 0 and out[1, 1, 3] == 1
    assert out[1, 1, 0] * 255 > 205


def test_cmyk_and_greyscale_pictures_load_as_rgb(tmp_path):
    Image.new("CMYK", (4, 4), (0, 255, 255, 0)).save(tmp_path / "c.jpg")
    Image.new("L", (4, 4), 128).save(tmp_path / "g.png")
    with pytest.warns(PaletteThiefWarning, match="CMYK"):   # no profile: converted naively, and said so
        assert load_image(tmp_path / "c.jpg").shape == (4, 4, 3)
    assert np.allclose(load_image(tmp_path / "g.png") * 255, 128)


def test_animation_frames_are_converted(tmp_path):
    frames = [Image.new("RGB", (4, 4), (200, 100, 50)), Image.new("RGB", (4, 4), (50, 100, 200))]
    frames[0].save(tmp_path / "a.webp", save_all=True, append_images=frames[1:], lossless=True, icc_profile=matrix_profile())
    loaded, _ = load_frames(tmp_path / "a.webp")
    assert len(loaded) == 2 and loaded[0][0, 0, 0] * 255 > 205
