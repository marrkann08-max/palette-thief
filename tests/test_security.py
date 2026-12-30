"""Hostile input: decompression bombs, lying headers, broken colour profiles and output-path tricks.

Every hostile file here is a few hundred bytes to a few kilobytes, built in the test. Each must be refused
with the documented error (``OSError`` for a file that can't be read, ``ValueError`` for bad values) quickly
and without allocating more than a small bound: memory is measured with ``tracemalloc``, which sees NumPy's
and Pillow's Python-side allocations (Pillow's C decoders allocate outside it, so their pictures are kept
small by Pillow's own ``MAX_IMAGE_PIXELS`` check, which the tests also lower to model a bomb cheaply).

``tests/corpus/`` holds the same files as seeds; the nightly job (``HYPOTHESIS_PROFILE=fuzz``) mutates them.
Regenerate them with ``python tests/test_security.py --write-corpus``.
"""
from __future__ import annotations

import io
import os
import struct
import sys
import time
import tracemalloc
import warnings
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from palette_thief import cli, frame_info, iter_frames, limits, load_frames, load_image
from palette_thief.icc import display_p3_profile, matrix_profile
from palette_thief.rawio import _PNG_SIGNATURE, _chunk, read_hdr, read_png, write_png16

CORPUS = Path(__file__).resolve().parent / "corpus"


def _corpus() -> list[Path]:
    """The seed files (not the folder's .gitattributes, which keeps git from converting their line endings)."""
    return [p for p in CORPUS.iterdir() if not p.name.startswith(".")] if CORPUS.is_dir() else []

CLEAN = (OSError, ValueError)
# The low-level decoders in rawio raise Pillow's own error for a picture over the pixel limit (load_image turns it
# into an OSError naming the file).
RAW = (*CLEAN, Image.DecompressionBombError)
MB = 1 << 20
MEMORY = 50 * MB    # no hostile file may make the package allocate more than this
SECONDS = 5.0       # or take longer than this (generous, for slow CI machines)


def bounded(fn, memory: int = MEMORY, seconds: float = SECONDS):
    """Run ``fn``; return (its result or the exception it raised, peak traced bytes, seconds taken)."""
    tracemalloc.start()
    start = time.perf_counter()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # DecompressionBombWarning, NumPy's overflow warnings
            outcome = fn()
    except Exception as e:  # noqa: BLE001 - the caller checks which
        outcome = e
    elapsed = time.perf_counter() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return outcome, peak, elapsed


def refused(fn, memory: int = MEMORY, seconds: float = SECONDS, errors=CLEAN):
    """``fn`` must raise one of ``errors`` within the memory and time bounds."""
    outcome, peak, elapsed = bounded(fn)
    assert isinstance(outcome, errors), f"expected {errors}, got {outcome!r}"
    assert peak < memory, f"allocated {peak / MB:.0f} MB before refusing"
    assert elapsed < seconds, f"took {elapsed:.1f} s to refuse"
    return outcome


def clean_or_refused(fn, memory: int = MEMORY, seconds: float = SECONDS):
    """``fn`` either returns a valid picture or raises a clean error, within the bounds."""
    outcome, peak, elapsed = bounded(fn)
    assert peak < memory, f"allocated {peak / MB:.0f} MB"
    assert elapsed < seconds, f"took {elapsed:.1f} s"
    if isinstance(outcome, BaseException):
        assert isinstance(outcome, CLEAN), repr(outcome)
    elif isinstance(outcome, np.ndarray):
        assert np.isfinite(outcome).all(), "a hostile file came back with NaN or infinite pixels"
        assert outcome.min() >= -1 and outcome.max() <= 2
    return outcome


# ---------- hostile files ----------

def png(w: int, h: int, depth: int, ctype: int, idat: bytes, extra: bytes = b"") -> bytes:
    """A PNG with the given header and image data (any data: the header can lie about it)."""
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, ctype, 0, 0, 0))
    return _PNG_SIGNATURE + ihdr + extra + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def zeros_png(w: int, h: int, depth: int, ctype: int) -> bytes:
    """An honest PNG of zeros: highly compressible, so a small file holds a big picture."""
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    stride = w * channels * depth // 8 + 1
    comp, out = zlib.compressobj(9), []
    row = b"\0" * stride
    for _ in range(h):
        out.append(comp.compress(row))
    out.append(comp.flush())
    return png(w, h, depth, ctype, b"".join(out))


def iccp(profile: bytes) -> bytes:
    return _chunk(b"iCCP", b"ICC profile\0\0" + zlib.compress(profile, 9))


def hdr(w_h: str, body: bytes = b"", header: str = "FORMAT=32-bit_rle_rgbe\n") -> bytes:
    return f"#?RADIANCE\n{header}\n{w_h}\n".encode() + body


def animation(fmt: str, frames: int, side: int) -> bytes:
    images = [Image.new("L", (side, side), 255 * (i % 2)) for i in range(frames)]
    buf = io.BytesIO()
    extra = {"lossless": True} if fmt == "WEBP" else {}
    images[0].save(buf, fmt, save_all=True, append_images=images[1:], duration=20, loop=0, **extra)
    return buf.getvalue()


def lying_apng(frames_claimed: int) -> bytes:
    data = bytearray(animation("PNG", 2, 8))
    i = data.find(b"acTL")
    struct.pack_into(">I", data, i + 4, frames_claimed)
    struct.pack_into(">I", data, i + 12, zlib.crc32(bytes(data[i:i + 12])) & 0xFFFFFFFF)
    return bytes(data)


def gif_screen(w: int, h: int) -> bytes:
    """A GIF whose logical screen is w x h, holding one 1x1 frame."""
    return (b"GIF89a" + struct.pack("<HH", w, h) + b"\x00\x00\x00"
            + b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


def webp_size(w: int, h: int) -> bytes:
    """A lossless WebP header claiming w x h (the image data is missing)."""
    vp8l = b"\x2f" + struct.pack("<I", (w - 1) | ((h - 1) << 14)) + b"\0" * 16
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(vp8l)) + b"WEBP" + b"VP8L" + struct.pack("<I", len(vp8l)) + vp8l


def gimp_brush(header_size: int = 0x47004946) -> bytes:
    """A GIMP brush header (a format Pillow opens unasked) claiming a header of about 1.2 GB. Found by the fuzzer."""
    return struct.pack(">II", header_size, 1) + b"\xff\xff\xff\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"


P3 = display_p3_profile()


def _tags(profile: bytes) -> dict[bytes, tuple[int, int]]:
    (count,) = struct.unpack_from(">I", profile, 128)
    return {profile[132 + 12 * i:136 + 12 * i]: struct.unpack_from(">II", profile, 136 + 12 * i) for i in range(count)}


def broken_profile(kind: str) -> bytes:
    p = bytearray(P3)
    tags = _tags(P3)
    if kind == "huge-tag-count":
        struct.pack_into(">I", p, 128, 0xFFFFFFFF)
    elif kind == "offset-past-end":
        struct.pack_into(">I", p, 136, len(P3) + 10**9)
    elif kind == "size-past-end":
        struct.pack_into(">I", p, 140, 0xFFFFFFF0)
    elif kind == "overlapping-tags":   # every tag points at the header
        for i in range(len(tags)):
            struct.pack_into(">II", p, 136 + 12 * i, 0, 132)
    elif kind == "huge-curve":
        off = tags[b"rTRC"][0]
        p[off:off + 12] = b"curv\0\0\0\0" + struct.pack(">I", 0xFFFFFFFF)
    elif kind == "unknown-curve":
        off = tags[b"rTRC"][0]
        struct.pack_into(">H", p, off + 8, 0x7FFF)
    elif kind == "degenerate-matrix":
        for t in (b"rXYZ", b"gXYZ", b"bXYZ"):
            struct.pack_into(">3i", p, tags[t][0] + 8, 0, 0, 0)
    elif kind == "truncated":
        return bytes(p[:200])
    elif kind == "negative-gamma":   # Y = X^-1: infinite at black
        off = tags[b"rTRC"][0]
        struct.pack_into(">Hxxi", p, off + 8, 0, -65536)
    else:
        raise ValueError(kind)
    return bytes(p)


PROFILE_KINDS = ["huge-tag-count", "offset-past-end", "size-past-end", "overlapping-tags", "huge-curve", "unknown-curve",
                 "degenerate-matrix", "truncated"]


def _picture16() -> np.ndarray:
    img = np.random.default_rng(0).random((6, 5, 3))
    img[0, 0] = 0.0   # black, where a broken tone curve misbehaves first
    return img


def corpus_files() -> dict[str, bytes]:
    """The seeds kept in tests/corpus/ (small: the nightly fuzzer mutates them)."""
    files = {
        "png8-huge-dims.png": png(100_000, 100_000, 8, 2, zlib.compress(b"\0" * 64)),
        "png16-huge-dims.png": png(100_000, 100_000, 16, 6, zlib.compress(b"\0" * 64)),
        "png16-lying-size.png": png(9000, 9000, 16, 6, zlib.compress(b"\0" * 1000)),
        "png16-zeros.png": zeros_png(64, 64, 16, 2),
        "png16-grey-trns.png": png(2, 2, 16, 0, zlib.compress(b"\0" * 10), _chunk(b"tRNS", b"\0")),
        "png16-iccp-small-bomb.png": png(2, 1, 16, 2, zlib.compress(b"\0" * 13), iccp(b"\0" * (4 << 20))),
        "apng-lying-frames.png": lying_apng(2**31 - 1),
        "gif-huge-screen.gif": gif_screen(65535, 65535),
        "gif-many-frames.gif": animation("GIF", 64, 16),
        "webp-huge.webp": webp_size(16383, 16383),
        "webp-many-frames.webp": animation("WEBP", 64, 16),
        "gbr-huge-header.bin": gimp_brush(),
        "hdr-lying-size.hdr": hdr("-Y 30000 +X 30000", b"\0" * 64),
        "hdr-rle.hdr": hdr("-Y 2 +X 8", (b"\x02\x02\x00\x08" + b"\x88\x80" * 4) * 2),
        "hdr-exposure-zero.hdr": hdr("-Y 2 +X 2", bytes([128, 128, 128, 129] * 4), "FORMAT=32-bit_rle_rgbe\nEXPOSURE=0\n"),
    }
    for kind in [*PROFILE_KINDS, "negative-gamma"]:
        files[f"png16-icc-{kind}.png"] = write_png16(_picture16(), broken_profile(kind))
    return files


def _write(tmp_path: Path, name: str, data: bytes) -> str:
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


@pytest.fixture
def small_pixel_limit(monkeypatch):
    """Pillow's bomb limit (which the library's max_pixels follows) lowered to 50,000 pixels, and all of an
    animation's frames to 100,000, so a bomb can be modelled with a file of a few kilobytes and a refusal tested
    without risking gigabytes."""
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 50_000)
    with limits.using(max_total_frame_pixels=100_000):
        yield


# ---------- PNG ----------

@pytest.mark.parametrize("depth, ctype", [(8, 2), (8, 6), (16, 0), (16, 2), (16, 6)])
def test_png_with_huge_dimensions_is_refused_at_once(tmp_path, depth, ctype):
    path = _write(tmp_path, "huge.png", png(100_000, 100_000, depth, ctype, zlib.compress(b"\0" * 64)))
    refused(lambda: load_image(path))
    refused(lambda: load_image(path, alpha=True, wide=True))


@pytest.mark.parametrize("depth, ctype", [(8, 0), (8, 2), (8, 6), (16, 0), (16, 2), (16, 6)])
def test_png_bomb_is_refused_by_the_pixel_limit_on_both_decoders(tmp_path, small_pixel_limit, depth, ctype):
    """An honest PNG of 400 x 400 zeros (a few hundred bytes) is over the lowered limit: Pillow's path (8-bit)
    and the package's own 16-bit decoder must both refuse it before decoding."""
    data = zeros_png(400, 400, depth, ctype)
    assert len(data) < 4096
    path = _write(tmp_path, "bomb.png", data)
    refused(lambda: load_image(path), memory=4 * MB)
    refused(lambda: read_png(data), memory=4 * MB, errors=RAW)


def test_16bit_png_whose_data_is_shorter_than_its_header_says_fails_fast(tmp_path):
    path = _write(tmp_path, "short.png", png(9000, 9000, 16, 6, zlib.compress(b"\0" * 1000)))
    refused(lambda: load_image(path), memory=4 * MB)


def test_16bit_png_with_trailing_data_beyond_the_picture_reads_only_the_picture(tmp_path):
    raw = (b"\0" + b"\0" * 12) * 2 + b"\0" * (8 << 20)   # 2 x 2 RGB16, then 8 MB more than the header promises
    path = _write(tmp_path, "trailing.png", png(2, 2, 16, 2, zlib.compress(raw, 9)))
    out = clean_or_refused(lambda: load_image(path), memory=4 * MB)
    assert not isinstance(out, BaseException) and out.shape == (2, 2, 3)


@pytest.mark.parametrize("depth", [8, 16])
def test_png_whose_data_chunk_claims_more_than_the_file_holds_allocates_little(tmp_path, depth):
    # A few hundred bytes whose data chunk's length field says 1.5 GB: Pillow skips the rest of the chunk with one
    # read of that length, which must not set aside 1.5 GB (found by the mutated corpus test).
    body = zlib.compress((b"\0" + b"\x10" * (3 * depth // 8 * 5)) * 6)
    good = png(5, 6, depth, 2, body)
    at = good.index(b"IDAT") - 4
    lying = good[:at] + struct.pack(">I", 1_500_000_000) + good[at + 4:]
    path = _write(tmp_path, "lying-idat.png", lying)
    for fn in (lambda: load_image(path), lambda: sum(1 for _ in iter_frames(path)), lambda: frame_info(path)):
        clean_or_refused(fn, memory=8 * MB)


def test_a_picture_file_is_closed_once_read(tmp_path):
    # Files are opened through the package's own reader; the image still owns the file and closes it, so (on
    # Windows, where an open file can't be deleted) it can be removed straight after.
    path = tmp_path / "small.png"
    Image.new("RGB", (4, 3), (200, 10, 10)).save(path)
    load_image(path)
    sum(1 for _ in iter_frames(path))
    frame_info(path)
    load_frames(path)
    os.remove(path)


def test_8bit_png_colour_profile_bomb_is_refused(tmp_path):
    path = _write(tmp_path, "icc8.png", png(4, 1, 8, 2, zlib.compress(b"\0" * 13), iccp(b"\0" * (64 << 20))))
    refused(lambda: load_image(path))


def test_16bit_png_colour_profile_bomb_is_refused_cheaply(tmp_path):
    path = _write(tmp_path, "icc16.png", png(4, 1, 16, 2, zlib.compress(b"\0" * 25), iccp(b"\0" * (64 << 20))))
    assert os.path.getsize(path) < 100_000
    refused(lambda: load_image(path))


# ---------- animations ----------

@pytest.mark.parametrize("make", [lambda: gif_screen(65535, 65535), lambda: webp_size(16383, 16383)], ids=["gif", "webp"])
def test_animations_with_huge_dimensions_are_refused(tmp_path, make):
    path = _write(tmp_path, "huge.bin", make())
    for fn in (lambda: load_image(path), lambda: frame_info(path), lambda: load_frames(path), lambda: list(iter_frames(path))):
        refused(fn)


def test_animated_png_claiming_two_billion_frames_fails_fast(tmp_path):
    path = _write(tmp_path, "lying.png", lying_apng(2**31 - 1))
    for fn in (lambda: frame_info(path), lambda: load_frames(path), lambda: list(iter_frames(path))):
        refused(fn)
    clean_or_refused(lambda: load_image(path))


@pytest.mark.parametrize("fmt", ["GIF", "PNG", "WEBP"])
def test_many_frames_stream_in_the_memory_of_one(tmp_path, fmt):
    """frame_info and iter_frames hold one frame at a time however many there are (as documented)."""
    data = animation(fmt, 400, 64)
    path = _write(tmp_path, f"many.{fmt.lower()}", data)
    info, peak, _ = bounded(lambda: frame_info(path))
    assert info["count"] == 400 and peak < 4 * MB
    count, peak, _ = bounded(lambda: sum(1 for _ in iter_frames(path)))
    assert count == 400 and peak < 4 * MB


@pytest.mark.parametrize("fmt", ["GIF", "WEBP"])
def test_load_frames_refuses_an_animation_too_big_in_total(tmp_path, small_pixel_limit, fmt):
    """Each 64 x 64 frame is far under the (lowered) limit of 100,000 pixels, but 600 of them are 2.4 million:
    a frame-count bomb. Loading them all must be refused like one picture that size (iter_frames streams them)."""
    path = _write(tmp_path, f"bomb.{fmt.lower()}", animation(fmt, 600, 64))
    refused(lambda: load_frames(path), seconds=20)


@pytest.mark.parametrize("entry", ["load_image", "frame_info", "iter_frames"])
def test_a_tiny_file_in_an_exotic_format_cannot_allocate_a_gigabyte(tmp_path, entry):
    path = _write(tmp_path, "brush.png", gimp_brush())
    fn = {"load_image": lambda: load_image(path), "frame_info": lambda: frame_info(path),
          "iter_frames": lambda: list(iter_frames(path))}[entry]
    refused(fn)


# ---------- Radiance HDR ----------

@pytest.mark.parametrize("data", [
    hdr("-Y 30000 +X 30000", b"\0" * 64),                     # claims 900 megapixels in 64 bytes
    hdr("-Y 4000 +X 4000", b"\x02\x02\x0f\xa0" * 100),        # run-length scanlines, far too few
    hdr("-Y 1 +X 1000000000"),
    hdr("-Y 0 +X 5"),
    hdr("-Y -5 +X 5", b"\0" * 100),
    hdr("-Y abc +X 5", b"\0" * 100),
    hdr("+Y 2 -X 2", b"\0" * 16),
    hdr("-Y 2 +X 2", b"\0" * 16, header="FORMAT=32-bit_rle_xyze\n"),
    b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n",                    # no end of header
    b"#?RADIANCE\n\n-Y 2 +X 2",                                # no end of the size line
    hdr("-Y 2 +X 8", b"\x02\x02\x00\x08" + b"\xff\x00" * 4),  # a run past the end of its scanline
    hdr("-Y 2 +X 8", b"\x02\x02\x00\x09" + b"\x00" * 40),     # a scanline of the wrong width
], ids=["huge", "rle-short", "wide", "zero", "negative", "not-a-number", "flipped", "xyze", "no-header-end",
        "no-size-end", "run-overflow", "wrong-width"])
def test_hdr_with_lying_or_broken_headers_fails_fast(tmp_path, data):
    path = _write(tmp_path, "bad.hdr", data)
    refused(lambda: load_image(path), memory=4 * MB, seconds=2)


@pytest.mark.parametrize("exposure", ["0", "1e-320"])
def test_hdr_exposure_cannot_make_pixels_nan(tmp_path, exposure):
    body = bytes([128, 128, 128, 129] * 4)
    path = _write(tmp_path, "exposure.hdr", hdr("-Y 2 +X 2", body, f"FORMAT=32-bit_rle_rgbe\nEXPOSURE={exposure}\n"))
    clean_or_refused(lambda: load_image(path))


def test_hdr_decoder_refuses_huge_claims_without_allocating():
    refused(lambda: read_hdr(hdr("-Y 20000 +X 20000", b"\x02\x02\x4e\x20" + b"\x80\x00" * 8)), memory=MB, errors=RAW)


# ---------- colour profiles ----------

@pytest.mark.parametrize("kind", PROFILE_KINDS)
def test_broken_colour_profiles_are_ignored_or_refused(tmp_path, kind):
    profile = broken_profile(kind)
    clean_or_refused(lambda: matrix_profile(profile), memory=4 * MB, seconds=1)
    path16 = _write(tmp_path, "icc16.png", write_png16(_picture16(), profile))
    clean_or_refused(lambda: load_image(path16), memory=8 * MB)
    clean_or_refused(lambda: load_image(path16, wide=True), memory=8 * MB)
    path8 = tmp_path / "icc8.png"
    Image.fromarray((_picture16() * 255).astype(np.uint8)).save(path8, icc_profile=profile)
    clean_or_refused(lambda: load_image(path8), memory=8 * MB)
    clean_or_refused(lambda: load_image(path8, wide=True), memory=8 * MB)


def test_a_tone_curve_with_negative_gamma_cannot_make_pixels_nan(tmp_path):
    path = _write(tmp_path, "gamma.png", write_png16(_picture16(), broken_profile("negative-gamma")))
    clean_or_refused(lambda: load_image(path))


# ---------- output paths on the command line ----------

@pytest.fixture
def pictures(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(0)
    for name in ("a.png", "b.png"):
        Image.fromarray((rng.random((12, 12, 3)) * 255).astype(np.uint8)).save(name)
    (tmp_path / "x").mkdir()   # so ./x/../b.png names b.png on every system (Linux won't walk through a missing folder)
    return tmp_path


def _run(*args) -> int:
    try:
        return cli.main(list(args))
    except SystemExit as e:
        return e.code


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("args", [
    ["transfer", "a.png", "b.png", "-o", "a.png", "--force"],      # over the source
    ["transfer", "a.png", "b.png", "-o", "b.png", "--force"],      # over the target
    ["transfer", "a.png", "b.png", "-o", "./x/../b.png", "--force"],
    ["posterise", "a.png", "b.png", "-o", "a.png", "--force"],
    ["extract", "a.png", "-o", "a.png", "--force"],
    ["video", "a.png", "b.png", "-o", "b.png", "--force"],
    ["transfer", "a.png", "b.png", "a.png", "-d", ".", "--force"],  # each result would be named like its input
])
def test_an_output_can_never_overwrite_an_input(pictures, capsys, args):
    before = _snapshot(pictures)
    assert _run(*args) == 1
    assert _snapshot(pictures) == before
    assert "input" in capsys.readouterr().err


def test_an_output_on_a_case_variant_of_an_input_is_refused_where_names_ignore_case(pictures):
    if not Path("A.PNG").exists():
        pytest.skip("this file system tells A.PNG and a.png apart")
    before = _snapshot(pictures)
    assert _run("transfer", "a.png", "b.png", "-o", "A.PNG", "--force") == 1
    assert _snapshot(pictures) == before


def test_an_existing_file_is_kept_without_force(pictures, capsys):
    Path("out.png").write_bytes(b"precious")
    assert _run("transfer", "a.png", "b.png", "-o", "out.png") == 1
    assert Path("out.png").read_bytes() == b"precious"
    assert "--force" in capsys.readouterr().err
    assert _run("transfer", "a.png", "b.png", "-o", "out.png", "--force") == 0
    assert Path("out.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("args", [
    ["transfer", "a.png", "b.png", "-o", "missing/dir/out.png"],
    ["extract", "a.png", "-o", "missing/dir/palette.json"],
    ["transfer", "a.png", "b.png", "-o", "folder", "--force"],     # a folder in the way
])
def test_unwritable_outputs_fail_cleanly_and_leave_nothing_behind(pictures, args):
    Path("folder").mkdir()
    before = _snapshot(pictures)
    assert _run(*args) == 1
    assert _snapshot(pictures) == before   # no half-written file, no temporary .part file
    assert not Path("missing").exists()


def test_batch_results_with_clashing_names_never_overwrite_each_other(pictures):
    Path("one").mkdir()
    Path("two").mkdir()
    Path("b.png").replace("one/b.png")
    Image.open("a.png").save("two/B.png")
    assert _run("transfer", "a.png", "one/b.png", "two/B.png", "-d", "out") == 0
    assert sorted(p.name.lower() for p in Path("out").iterdir()) == ["b-2.png", "b.png"]


# ---------- the corpus, and mutations of it ----------

def _open_everything(path: str) -> None:
    clean_or_refused(lambda: load_image(path), seconds=10)
    clean_or_refused(lambda: load_image(path, alpha=True, wide=True), seconds=10)
    clean_or_refused(lambda: frame_info(path), seconds=10)
    clean_or_refused(lambda: sum(1 for _ in iter_frames(path)), seconds=10)


@pytest.mark.parametrize("name", sorted(p.name for p in _corpus()))
def test_every_corpus_file_is_read_or_refused_cleanly(tmp_path, name):
    _open_everything(str(CORPUS / name))


def test_the_corpus_is_complete_and_small():
    # Names only: Pillow's GIF and WebP encoders may write other bytes in other versions.
    assert sorted(p.name for p in _corpus()) == sorted(corpus_files()), "run: python tests/test_security.py --write-corpus"
    assert sum(p.stat().st_size for p in _corpus()) < 200_000


def _seeds() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(_corpus())}


SEEDS = _seeds()


hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

_EXAMPLES = {"fuzz": 1500, "thorough": 300}.get(os.environ.get("HYPOTHESIS_PROFILE", ""), 30)


@st.composite
def mutated_corpus(draw):
    name = draw(st.sampled_from(sorted(SEEDS)))
    data = bytearray(SEEDS[name])
    for _ in range(draw(st.integers(1, 4))):
        op = draw(st.sampled_from(["flip", "truncate", "insert", "repeat", "number"]))
        i = draw(st.integers(0, max(0, len(data) - 1)))
        if op == "flip" and data:
            data[i] ^= 1 << draw(st.integers(0, 7))
        elif op == "truncate":
            del data[i:]
        elif op == "insert":
            data[i:i] = draw(st.binary(min_size=1, max_size=16))
        elif op == "repeat":
            data[i:i] = data[i:i + draw(st.integers(1, 64))]
        elif op == "number" and len(data) >= i + 4:   # a size, count or offset field set to an extreme
            data[i:i + 4] = struct.pack(">I", draw(st.sampled_from([0, 1, 0x7FFFFFFF, 0xFFFFFFFF, 65535, 65536])))
    return name, bytes(data)


@settings(max_examples=_EXAMPLES, deadline=None, suppress_health_check=list(HealthCheck))
@given(mutated_corpus())
def test_mutated_corpus_files_are_read_or_refused_cleanly(tmp_path_factory, case):
    """With the pixel limit lowered (as in small_pixel_limit), so a mutant that is simply a large but allowed picture
    (a size field grown) stays within the memory bound, and only a real bomb or leak would break it."""
    name, data = case
    path = tmp_path_factory.mktemp("mutant") / name
    path.write_bytes(data)
    limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = 50_000
    try:
        _open_everything(str(path))
    finally:
        Image.MAX_IMAGE_PIXELS = limit


if __name__ == "__main__" and "--write-corpus" in sys.argv:
    CORPUS.mkdir(exist_ok=True)
    for old in _corpus():
        old.unlink()
    for file_name, content in corpus_files().items():
        (CORPUS / file_name).write_bytes(content)
    print(f"wrote {len(corpus_files())} files to {CORPUS}")
