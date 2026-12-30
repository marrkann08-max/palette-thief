"""palette_thief.limits: every limit accepts a file exactly at it and refuses one just above it, in every reader."""
from __future__ import annotations

import io
import threading

import numpy as np
import pytest
from PIL import Image

from palette_thief import Limits, UnreadableFileError, cli, frame_info, iter_frames, limits, load_frames, load_image
from palette_thief.errors import InvalidOptionError
from palette_thief.icc import display_p3_profile
from palette_thief.rawio import read_hdr, read_png, write_hdr, write_png16


def _png8(path, w, h, icc: bytes | None = None):
    img = Image.fromarray((np.arange(w * h * 3) % 251).astype(np.uint8).reshape(h, w, 3))
    img.save(path, icc_profile=icc) if icc else img.save(path)
    return path


def _png16(path, w, h, icc: bytes | None = None):
    path.write_bytes(write_png16(np.linspace(0, 1, w * h * 3).reshape(h, w, 3), icc))
    return path


def _hdr(path, w, h):
    path.write_bytes(write_hdr(np.full((h, w, 3), 0.5)))
    return path


def _gif(path, frames, w, h):
    images = [Image.new("L", (w, h), 40 * i) for i in range(frames)]
    images[0].save(path, save_all=True, append_images=images[1:], duration=20, loop=0)
    return path


def _folder(path, frames, w, h):
    path.mkdir()
    for i in range(frames):
        Image.new("RGB", (w, h), (10 * i, 0, 0)).save(path / f"f{i}.png")
    return path


# ---------- the Limits value and where it is in force ----------

@pytest.mark.parametrize("field, value", [("max_pixels", 0), ("max_pixels", -5), ("max_pixels", 1.5), ("max_pixels", True),
                                          ("max_frames", "pillow"), ("max_frames", 0), ("max_profile_bytes", "1"),
                                          ("max_file_bytes", 0), ("max_total_frame_pixels", "lots")])
def test_bad_limits_are_refused(field, value):
    with pytest.raises(InvalidOptionError, match=field):
        Limits(**{field: value})


def test_defaults():
    d = Limits()
    assert d == limits.DEFAULT == limits.current()
    assert d.max_pixels == "pillow"
    assert Image.MAX_IMAGE_PIXELS is not None
    assert d.pixels == Image.MAX_IMAGE_PIXELS   # where Pillow warns of a bomb, not twice it where Pillow refuses
    assert d.total_frame_pixels == 100_000_000 and Limits(max_total_frame_pixels="pillow").total_frame_pixels == Image.MAX_IMAGE_PIXELS
    assert d.max_frames == 10_000 and d.max_file_bytes == 512 << 20 and d.max_profile_bytes == 1 << 20
    assert Limits(max_pixels=None).pixels is None


def test_using_nests_and_restores():
    with limits.using(max_pixels=100) as outer:
        assert limits.current() is outer and outer.max_pixels == 100
        with limits.using(max_frames=3) as inner:
            assert inner.max_pixels == 100 and inner.max_frames == 3
        with limits.using(Limits(max_file_bytes=10)) as other:
            assert other.max_pixels == "pillow"
        assert limits.current() is outer
    assert limits.current() == limits.DEFAULT
    with pytest.raises(InvalidOptionError, match="unknown limit"), limits.using(max_pixel=3):
        pass
    with pytest.raises(InvalidOptionError):
        load_image("scene:sunset", limits={"max_pixels": 3})   # type: ignore[arg-type]


def test_using_is_per_thread():
    seen = {}

    def other():
        seen["other"] = limits.current().max_pixels

    with limits.using(max_pixels=7):
        t = threading.Thread(target=other)
        t.start()
        t.join()
        seen["here"] = limits.current().max_pixels
    assert seen == {"other": "pillow", "here": 7}


def test_set_default(tmp_path):
    path = _png8(tmp_path / "a.png", 10, 10)
    old = limits.set_default(Limits(max_pixels=99))
    try:
        with pytest.raises(UnreadableFileError, match="99 allowed"):
            load_image(path)
        with limits.using(max_pixels=100):
            load_image(path)
    finally:
        limits.set_default(old)
    load_image(path)
    with pytest.raises(InvalidOptionError):
        limits.set_default(None)   # type: ignore[arg-type]


# ---------- max_pixels ----------

@pytest.mark.parametrize("make", [_png8, _png16, _hdr], ids=["png8", "png16", "hdr"])
def test_max_pixels_for_one_picture(tmp_path, make):
    path = make(tmp_path / ("p.hdr" if make is _hdr else "p.png"), 12, 10)   # 120 pixels
    assert load_image(path, limits=Limits(max_pixels=120)).shape[:2] == (10, 12)
    with pytest.raises(UnreadableFileError, match=r"12 x 10 pixels is more than the 119 allowed") as info:
        load_image(path, limits=Limits(max_pixels=119))
    assert str(path) in str(info.value)
    with limits.using(max_pixels=119), pytest.raises(UnreadableFileError):
        load_image(path, alpha=True, wide=True)


def test_raw_readers_take_limits():
    png = write_png16(np.zeros((10, 12, 3)))
    hdr = write_hdr(np.ones((10, 12, 3)))
    assert read_png(png, limits=Limits(max_pixels=120))[0].shape == (10, 12, 3)
    assert read_hdr(hdr, limits=Limits(max_pixels=120)).shape == (10, 12, 3)
    for fn, data in ((read_png, png), (read_hdr, hdr)):
        with pytest.raises(Image.DecompressionBombError):
            fn(data, limits=Limits(max_pixels=119))
        with limits.using(max_pixels=119), pytest.raises(Image.DecompressionBombError):
            fn(data)


@pytest.mark.parametrize("folder", [False, True], ids=["gif", "folder"])
def test_max_pixels_per_animation_frame(tmp_path, folder):
    path = _folder(tmp_path / "frames", 3, 12, 10) if folder else _gif(tmp_path / "a.gif", 3, 12, 10)
    ok, over = Limits(max_pixels=120), Limits(max_pixels=119)
    assert len(load_frames(path, limits=ok)[0]) == 3
    assert len(list(iter_frames(path, limits=ok))) == 3
    with pytest.raises(UnreadableFileError, match="119 allowed"):
        load_frames(path, limits=over)
    with pytest.raises(UnreadableFileError, match="119 allowed"):
        list(iter_frames(path, limits=over))


def test_a_limit_above_pillows_is_allowed_for_the_read_only(tmp_path, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 25)   # Pillow refuses over 50 pixels
    path = _png8(tmp_path / "a.png", 12, 10)
    gif = _gif(tmp_path / "a.gif", 2, 12, 10)
    with pytest.raises(UnreadableFileError):
        load_image(path)   # the default follows Pillow
    assert load_image(path, limits=Limits(max_pixels=120)).shape == (10, 12, 3)
    assert load_image(path, limits=Limits(max_pixels=None)).shape == (10, 12, 3)
    assert Image.MAX_IMAGE_PIXELS == 25   # put back
    frames = iter_frames(gif, limits=Limits(max_pixels=120))
    next(frames)
    frames.close()   # type: ignore[attr-defined]   # abandoned part way: Pillow's limit is still put back
    assert Image.MAX_IMAGE_PIXELS == 25
    assert len(load_frames(gif, limits=Limits(max_pixels=120, max_total_frame_pixels=240))[0]) == 2
    assert frame_info(gif, limits=Limits(max_pixels=120))["count"] == 2
    assert Image.MAX_IMAGE_PIXELS == 25
    with pytest.raises(Image.DecompressionBombError):
        Image.open(path)   # and Pillow itself still refuses it outside


def test_pillow_limit_overlapping_reads_restore_once():
    before = Image.MAX_IMAGE_PIXELS
    assert before is not None
    with limits.pillow_limit(None):
        assert Image.MAX_IMAGE_PIXELS is None
        with limits.pillow_limit(10 * before):
            assert Image.MAX_IMAGE_PIXELS is None
            assert limits.Limits().pixels == before   # "pillow" means the owner's setting, not the raised one
        assert Image.MAX_IMAGE_PIXELS is None
    assert Image.MAX_IMAGE_PIXELS == before
    with limits.pillow_limit(5):   # lower than Pillow's: nothing to change
        assert Image.MAX_IMAGE_PIXELS == before


# ---------- max_total_frame_pixels ----------

@pytest.mark.parametrize("folder", [False, True], ids=["gif", "folder"])
def test_max_total_frame_pixels(tmp_path, folder):
    path = _folder(tmp_path / "frames", 4, 10, 10) if folder else _gif(tmp_path / "a.gif", 4, 10, 10)   # 400 in all
    assert len(load_frames(path, limits=Limits(max_total_frame_pixels=400))[0]) == 4
    with pytest.raises(UnreadableFileError, match="400|399") as info:
        load_frames(path, limits=Limits(max_total_frame_pixels=399))
    assert "iter_frames" in str(info.value)
    assert len(list(iter_frames(path, limits=Limits(max_total_frame_pixels=1)))) == 4   # streams: not bound by it
    assert len(load_frames(path, max_side=5, limits=Limits(max_total_frame_pixels=100))[0]) == 4   # counted after shrinking


# ---------- max_frames ----------

@pytest.mark.parametrize("folder", [False, True], ids=["gif", "folder"])
def test_max_frames(tmp_path, folder):
    path = _folder(tmp_path / "frames", 4, 6, 6) if folder else _gif(tmp_path / "a.gif", 4, 6, 6)
    ok, over = Limits(max_frames=4), Limits(max_frames=3)
    assert len(load_frames(path, limits=ok)[0]) == 4
    assert len(list(iter_frames(path, limits=ok))) == 4
    assert frame_info(path, limits=ok)["count"] == 4
    for read in (lambda: load_frames(path, limits=over), lambda: list(iter_frames(path, limits=over)),
                 lambda: frame_info(path, limits=over)):
        with pytest.raises(UnreadableFileError, match="4 frames is more than the 3 allowed"):
            read()


def test_max_frames_for_an_animated_png(tmp_path):
    path = tmp_path / "a.png"
    images = [Image.new("RGB", (5, 5), (60 * i, 0, 0)) for i in range(3)]
    images[0].save(path, save_all=True, append_images=images[1:], duration=20)
    assert len(list(iter_frames(path, limits=Limits(max_frames=3)))) == 3
    with pytest.raises(UnreadableFileError, match="3 frames"):
        list(iter_frames(path, limits=Limits(max_frames=2)))


def test_iter_frames_takes_the_limits_in_force_when_called(tmp_path):
    path = _gif(tmp_path / "a.gif", 3, 6, 6)
    with limits.using(max_frames=2):
        frames = iter_frames(path)
    with pytest.raises(UnreadableFileError, match="3 frames"):
        list(frames)


# ---------- max_profile_bytes ----------

@pytest.mark.parametrize("make", [_png8, _png16], ids=["png8", "png16"])
def test_max_profile_bytes(tmp_path, make):
    icc = display_p3_profile()
    path = make(tmp_path / "p.png", 4, 4, icc)
    load_image(path, limits=Limits(max_profile_bytes=len(icc)))
    with pytest.raises(UnreadableFileError, match=f"colour profile .*more than the {len(icc) - 1}"):
        load_image(path, limits=Limits(max_profile_bytes=len(icc) - 1))
    load_image(path, limits=Limits(max_profile_bytes=None))


def test_max_profile_bytes_for_jpeg_and_animation_frames(tmp_path):
    icc = display_p3_profile()
    jpg = tmp_path / "p.jpg"
    Image.new("RGB", (4, 4), (200, 10, 10)).save(jpg, icc_profile=icc)
    load_image(jpg, limits=Limits(max_profile_bytes=len(icc)))
    with pytest.raises(UnreadableFileError, match="colour profile"):
        load_image(jpg, limits=Limits(max_profile_bytes=len(icc) - 1))
    webp = tmp_path / "a.webp"
    frames = [Image.new("RGB", (4, 4), (60 * i, 0, 0)) for i in range(2)]
    frames[0].save(webp, save_all=True, append_images=frames[1:], icc_profile=icc, lossless=True)
    assert len(list(iter_frames(webp, limits=Limits(max_profile_bytes=len(icc))))) == 2
    with pytest.raises(UnreadableFileError, match="colour profile"):
        list(iter_frames(webp, limits=Limits(max_profile_bytes=len(icc) - 1)))


def test_raw_png_profile_limit():
    icc = display_p3_profile()
    data = write_png16(np.zeros((2, 2, 3)), icc)
    assert read_png(data, limits=Limits(max_profile_bytes=len(icc)))[1] == icc
    with pytest.raises(ValueError, match="colour profile"):
        read_png(data, limits=Limits(max_profile_bytes=len(icc) - 1))
    assert read_png(data, limits=Limits(max_profile_bytes=None))[1] == icc


# ---------- max_file_bytes ----------

@pytest.mark.parametrize("make", [_png8, _png16, _hdr], ids=["png8", "png16", "hdr"])
def test_max_file_bytes(tmp_path, make):
    path = make(tmp_path / ("p.hdr" if make is _hdr else "p.png"), 8, 8)
    size = path.stat().st_size
    load_image(path, limits=Limits(max_file_bytes=size))
    with pytest.raises(UnreadableFileError, match=f"{size} bytes, more than the {size - 1}"):
        load_image(path, limits=Limits(max_file_bytes=size - 1))


def test_max_file_bytes_for_animations_and_file_objects(tmp_path):
    path = _gif(tmp_path / "a.gif", 2, 6, 6)
    size = path.stat().st_size
    assert len(load_frames(path, limits=Limits(max_file_bytes=size))[0]) == 2
    with pytest.raises(UnreadableFileError, match="bytes"):
        load_frames(path, limits=Limits(max_file_bytes=size - 1))
    with pytest.raises(UnreadableFileError, match="bytes"):
        list(iter_frames(path, limits=Limits(max_file_bytes=size - 1)))
    # A file object has no size on disk to check; it is read as usual.
    assert load_image(io.BytesIO(path.read_bytes()), limits=Limits(max_file_bytes=1)).shape == (6, 6, 3)   # type: ignore[arg-type]


# ---------- the command line ----------

def test_cli_max_pixels(tmp_path, capsys):
    path = _png8(tmp_path / "a.png", 12, 10)
    assert cli.main(["--max-pixels", "120", "extract", str(path), "-k", "2", "-f", "hex"]) == 0
    with pytest.raises(SystemExit) as info:
        cli.main(["--max-pixels", "119", "extract", str(path), "-k", "2", "-f", "hex"])
    assert info.value.code == 1
    assert "119 allowed" in capsys.readouterr().err
    assert cli.main(["--max-pixels", "none", "extract", str(path), "-k", "2", "-f", "hex"]) == 0
    with pytest.raises(SystemExit) as info:
        cli.main(["--max-pixels", "0", "extract", str(path)])
    assert info.value.code == 2
    assert limits.current() == limits.DEFAULT
