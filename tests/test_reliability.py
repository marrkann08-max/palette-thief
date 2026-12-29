"""File handling under awkward inputs: animation transparency and looping, frame order, atomic writes,
decoder limits, and PNG tRNS transparency."""

import struct
import zlib

import numpy as np
import pytest
from PIL import Image

from palette_thief import frame_info, iter_frames, load_frames, load_image, palette, save_frames, save_image
from palette_thief.imageio import _frame_files, transfer_animation
from palette_thief.rawio import _chunk, read_hdr, read_png


def _transparent_gif(path, n=4):
    frames = []
    for i in range(n):
        im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        im.paste((200, 40 + 40 * i, 30, 255), (2 + i, 2, 10 + i, 10))
        frames.append(im)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=50, loop=0, disposal=2)
    return frames


@pytest.mark.parametrize("ext", [".gif", ".png", ".webp"])
def test_animations_keep_transparency(tmp_path, ext):
    src = tmp_path / f"a{ext}"
    frames = _transparent_gif(src.with_suffix(".gif"))
    if ext != ".gif":
        frames[0].save(src, save_all=True, append_images=frames[1:], duration=50, loop=0, **({"lossless": True} if ext == ".webp" else {}))
    assert frame_info(src)["transparent"]
    got = list(iter_frames(src, alpha=True))
    assert all(f.shape == (16, 16, 4) for f in got)
    assert got[0][0, 0, 3] == 0 and got[0][5, 5, 3] == 1
    assert list(iter_frames(src))[0].shape == (16, 16, 3)   # the default is unchanged: RGB
    colours, shares = palette(load_image("scene:sunset"), 3)
    out = tmp_path / f"out{ext}"
    transfer_animation(src, out, colours, source_shares=shares)
    back, _ = load_frames(out, alpha=True)
    for f, b in zip(got, back):
        np.testing.assert_array_equal(b[..., 3] > 0.5, f[..., 3] > 0.5)   # transparent stays transparent


def test_loop_once_is_kept(tmp_path):
    frames = [np.full((4, 4, 3), v) for v in (0.1, 0.5, 0.9)]
    for ext in (".gif", ".png", ".webp"):
        once = tmp_path / f"once{ext}"
        save_frames(frames, once, {"duration": [50] * 3, "loop": None})
        assert frame_info(once)["loop"] is None, ext
        assert load_frames(once)[1]["loop"] is None
        forever = tmp_path / f"forever{ext}"
        save_frames(frames, forever, {"duration": [50] * 3, "loop": 0})
        assert frame_info(forever)["loop"] == 0, ext
    # a GIF made without a loop count plays once
    plain = tmp_path / "plain.gif"
    ims = [Image.fromarray((f * 255).astype(np.uint8)) for f in frames]
    ims[0].save(plain, save_all=True, append_images=ims[1:], duration=50)
    assert frame_info(plain)["loop"] is None


def test_frame_folders_sort_numbers_by_value(tmp_path):
    for i in (1, 2, 10, 11, 100):
        Image.new("RGB", (2, 2), (i, i, i)).save(tmp_path / f"frame-{i}.png")
    assert [p.name for p in _frame_files(tmp_path)] == ["frame-1.png", "frame-2.png", "frame-10.png", "frame-11.png", "frame-100.png"]
    assert [round(f[0, 0, 0] * 255) for f in iter_frames(tmp_path)] == [1, 2, 10, 11, 100]


def test_writes_are_atomic(tmp_path, monkeypatch):
    path = tmp_path / "keep.png"
    save_image(np.full((4, 4, 3), 0.25), path)
    before = path.read_bytes()

    def broken(self, fp, *args, **kwargs):
        with open(fp, "wb") as f:
            f.write(b"half a pict")
        raise OSError("disk full")

    monkeypatch.setattr(Image.Image, "save", broken)
    with pytest.raises(OSError, match="disk full"):
        save_image(np.full((4, 4, 3), 0.75), path)
    assert path.read_bytes() == before                     # the old file is untouched
    assert [p.name for p in tmp_path.iterdir()] == ["keep.png"]   # and no temporary file is left behind


def test_unknown_extension_is_a_clear_error(tmp_path):
    with pytest.raises(ValueError, match="unknown picture format"):
        save_image(np.zeros((2, 2, 3)), tmp_path / "x.notaformat")


def _png(w, h, depth, ctype, raw, extra=b""):
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, ctype, 0, 0, 0)) + extra
            + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b""))


def test_png_header_claiming_a_huge_picture_is_refused():
    with pytest.raises(Image.DecompressionBombError):
        read_png(_png(100_000, 100_000, 16, 2, b"\0" * 10))


def test_png_data_beyond_the_header_is_not_expanded():
    raw = (b"\0" + b"\x12\x34" * 3) * 2 + b"\0" * 50_000_000   # 50 MB of zeros compress to a few KB
    px, _ = read_png(_png(1, 2, 16, 2, raw))
    assert px.shape == (2, 1, 3)


def test_png_trns_makes_one_colour_transparent(tmp_path):
    key = (0x1234, 0x5678, 0x9ABC)
    img = np.array([[key, (0, 0, 0)], [(65535, 65535, 65535), key]], dtype=">u2")
    raw = b"".join(b"\0" + row.tobytes() for row in img)
    data = _png(2, 2, 16, 2, raw, _chunk(b"tRNS", struct.pack(">3H", *key)))
    px, _ = read_png(data)
    assert px.shape == (2, 2, 4)
    np.testing.assert_array_equal(px[..., 3], [[0, 1], [1, 0]])
    path = tmp_path / "t.png"
    path.write_bytes(data)
    assert load_image(path, alpha=True).shape == (2, 2, 4)
    grey = _png(2, 1, 16, 0, b"\0" + struct.pack(">2H", 7, 9), _chunk(b"tRNS", struct.pack(">H", 9)))
    np.testing.assert_array_equal(read_png(grey)[0][..., 1], [[1, 0]])


def test_hdr_header_claiming_a_huge_picture_is_refused():
    with pytest.raises(Image.DecompressionBombError):
        read_hdr(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 200000 +X 200000\n" + b"\0" * 64)
    with pytest.raises(ValueError, match="too short"):
        read_hdr(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 3000 +X 3000\n" + b"\0" * 64)
