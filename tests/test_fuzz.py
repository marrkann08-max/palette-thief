"""Fuzzing: corrupted image files, non-finite and extreme numbers, odd shapes and random command lines.

Each test states the contract for hostile input: either a valid result or a clear error the caller can catch
(``ValueError`` for bad values, ``OSError`` for files that can't be read), never a crash, a hang, a silent NaN or
an unrelated exception from deep inside a library.

These run with a small number of examples on every push. The nightly job (``HYPOTHESIS_PROFILE=fuzz``) runs
thousands of each.
"""
from __future__ import annotations

import io
import os
import warnings

import numpy as np
import pytest

hypothesis = pytest.importorskip("hypothesis")   # jobs that only run other tests don't install it
from hypothesis import HealthCheck, assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from hypothesis.extra.numpy import arrays  # noqa: E402
from PIL import Image, ImageCms  # noqa: E402

from palette_thief import load_frames, load_image, palette, posterise, rgb_to_lab, transfer, transport_plan  # noqa: E402
from palette_thief.core import lab_to_rgb  # noqa: E402

settings.register_profile("fuzz", max_examples=3000, deadline=None, suppress_health_check=list(HealthCheck))
settings.register_profile("default", max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))

CLEAN = (ValueError, OSError)   # what a caller has to catch; PIL.UnidentifiedImageError is an OSError


def _seed_files() -> dict[str, bytes]:
    """Small valid files in every format the package reads, some with a colour profile or transparency."""
    rng = np.random.default_rng(0)
    rgb = Image.fromarray((rng.random((9, 13, 3)) * 255).astype(np.uint8))
    rgba = Image.fromarray((rng.random((9, 13, 4)) * 255).astype(np.uint8))
    out = {}
    for fmt, img, extra in [("PNG", rgb, {}), ("PNG", rgba, {}), ("JPEG", rgb, {"quality": 80}), ("GIF", rgb, {}),
                            ("BMP", rgb, {}), ("TIFF", rgb, {}), ("WEBP", rgb, {"lossless": True}),
                            ("PNG", rgb, {"icc_profile": ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()})]:
        buf = io.BytesIO()
        img.save(buf, fmt, **extra)
        out[f"{fmt}-{img.mode}-{len(out)}"] = buf.getvalue()
    frames = [Image.fromarray((rng.random((8, 8, 3)) * 255).astype(np.uint8)) for _ in range(3)]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=50, loop=0)
    out["GIF-animated"] = buf.getvalue()
    return out


SEEDS = _seed_files()


@st.composite
def corrupted(draw):
    name = draw(st.sampled_from(sorted(SEEDS)))
    data = bytearray(SEEDS[name])
    for _ in range(draw(st.integers(1, 6))):
        op = draw(st.sampled_from(["flip", "truncate", "insert", "repeat", "zero"]))
        i = draw(st.integers(0, max(0, len(data) - 1)))
        if op == "flip" and data:
            data[i] ^= 1 << draw(st.integers(0, 7))
        elif op == "truncate":
            del data[i:]
        elif op == "insert":
            data[i:i] = draw(st.binary(min_size=1, max_size=16))
        elif op == "repeat":
            data[i:i] = data[i:i + draw(st.integers(1, 64))]
        elif op == "zero":
            n = draw(st.integers(1, 32))
            data[i:i + n] = bytes(len(data[i:i + n]))
    return name, bytes(data)


def _check_picture(img: np.ndarray) -> None:
    assert img.ndim == 3 and img.shape[2] in (3, 4) and img.size > 0
    assert np.isfinite(img).all() and img.min() >= 0 and img.max() <= 1


@given(corrupted())
def test_corrupted_files_load_or_fail_cleanly(tmp_path_factory, case):
    name, data = case
    path = tmp_path_factory.mktemp("fuzz") / "picture"
    path.write_bytes(data)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")   # Pillow warns about some truncated files before raising
        try:
            img = load_image(path, alpha=True)
        except CLEAN:
            return
    _check_picture(img)


@given(corrupted())
def test_corrupted_animations_load_or_fail_cleanly(tmp_path_factory, case):
    _, data = case
    path = tmp_path_factory.mktemp("fuzz") / "animation"
    path.write_bytes(data)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            frames, info = load_frames(path)
        except CLEAN:
            return
    assert frames and len(info["duration"]) == len(frames)
    for f in frames:
        _check_picture(f)


def test_huge_declared_size_is_refused_without_allocating(tmp_path):
    """A tiny file whose header claims a gigapixel picture (a decompression bomb) fails before decoding."""
    buf = io.BytesIO()
    Image.new("RGB", (1, 1)).save(buf, "PNG")
    data = bytearray(buf.getvalue())
    import struct
    import zlib
    ihdr = struct.pack(">IIBBBBB", 60000, 60000, 8, 2, 0, 0, 0)
    data[16:29] = ihdr
    data[29:33] = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    path = tmp_path / "bomb.png"
    path.write_bytes(bytes(data))
    with pytest.raises(CLEAN):
        load_image(path)


any_float = st.floats(allow_nan=True, allow_infinity=True, width=64)


@given(arrays(np.float64, st.tuples(st.integers(1, 6), st.integers(1, 6), st.sampled_from([3, 4])), elements=any_float),
       st.integers(1, 5))
def test_non_finite_or_out_of_range_pictures_are_refused(img, k):
    # Rounding error up to 1e-6 outside [0, 1] is accepted and clipped (core._as_image); more is refused.
    bad = not np.isfinite(img).all() or img.min() < -1e-6 or img.max() > 1 + 1e-6
    for fn in (lambda: palette(img, k), lambda: transfer(img, np.array([[0.2, 0.4, 0.6], [0.9, 0.1, 0.1]])),
               lambda: posterise(img, np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))):
        try:
            out = fn()
        except ValueError:
            # Palettes take colours only from mostly opaque pixels (alpha >= 0.5), so a see-through picture has none.
            assert bad or (img.shape[2] == 4 and img[..., 3].max() < 0.5), "a valid picture was refused"
            continue
        assert not bad, "a non-finite or out-of-range picture was accepted"
        arr = out[0] if isinstance(out, tuple) else out
        assert np.isfinite(arr).all()


@given(arrays(np.float64, st.tuples(st.integers(1, 4), st.just(3)), elements=any_float))
def test_non_finite_palettes_are_refused(cols):
    img = np.full((4, 4, 3), 0.5)
    try:
        out = transfer(img, cols)
    except ValueError:
        assert not np.isfinite(cols).all() or cols.min() < 0 or cols.max() > 1
        return
    assert np.isfinite(out).all() and out.min() >= 0 and out.max() <= 1


@given(st.integers(1, 6), st.integers(1, 6), st.data())
def test_transport_plans_with_extreme_numbers(n, m, data):
    scale = data.draw(st.sampled_from([1e-300, 1e-12, 1.0, 1e12, 1e300]))
    a = np.array(data.draw(st.lists(st.floats(0, 1), min_size=n, max_size=n))) * scale
    b = np.array(data.draw(st.lists(st.floats(0, 1), min_size=m, max_size=m))) * scale
    cost = np.array(data.draw(st.lists(st.floats(0, 1e6), min_size=n * m, max_size=n * m))).reshape(n, m)
    try:
        plan = transport_plan(a, b, cost)
    except ValueError:
        assert a.sum() <= 0 or b.sum() <= 0 or not np.isfinite(a.sum() + b.sum())
        return
    assert np.isfinite(plan).all() and plan.min() >= 0
    np.testing.assert_allclose(plan.sum(1), a / a.sum(), atol=1e-9)
    np.testing.assert_allclose(plan.sum(0), b / b.sum(), atol=1e-9)


@pytest.mark.parametrize("cost", [np.array([[np.nan, 1.0]]), np.array([[np.inf, 1.0]]), np.array([[1.0, -np.inf]])])
def test_transport_plans_refuse_non_finite_costs(cost):
    with pytest.raises(ValueError, match="finite"):
        transport_plan([1.0], [1.0, 1.0], cost)


@given(st.integers(1, 5), st.integers(1, 5), st.data())
def test_negative_costs_are_fine(n, m, data):
    """Adding a constant to every cost changes no plan's ranking, so negative costs give the shifted problem's plan."""
    cost = np.array(data.draw(st.lists(st.floats(0, 100), min_size=n * m, max_size=n * m))).reshape(n, m)
    a, b = np.random.default_rng(n * 7 + m).random(n) + 0.1, np.random.default_rng(m).random(m) + 0.1
    shifted = transport_plan(a, b, cost - 1000)
    assert (shifted * cost).sum() == pytest.approx((transport_plan(a, b, cost) * cost).sum(), abs=1e-6)


@given(arrays(np.float64, (30, 3), elements=st.floats(-1e6, 1e6)))
def test_any_finite_lab_comes_back_as_a_screen_colour(lab):
    for gamut in ("clip", "map"):
        rgb = lab_to_rgb(lab, gamut=gamut)
        assert np.isfinite(rgb).all() and rgb.min() >= 0 and rgb.max() <= 1


@given(st.sampled_from([(1, 1), (1, 400), (400, 1), (2, 3), (3, 2)]), st.integers(1, 12), st.data())
def test_extreme_shapes_and_palette_sizes(shape, k, data):
    h, w = shape
    img = np.random.default_rng(data.draw(st.integers(0, 99))).random((h, w, 3))
    cols, shares = palette(img, k)
    assert 1 <= len(cols) <= min(k, h * w) and abs(shares.sum() - 1) < 1e-9
    out = transfer(img, cols, source_shares=shares)
    assert out.shape == img.shape and np.isfinite(out).all()
    assert np.isfinite(rgb_to_lab(img)).all()


OPTIONS = ["-k", "3", "-k", "0", "-k", "auto", "-k", "-1", "-f", "hex", "-f", "nope", "-o", "OUT", "--strength", "2",
           "--strength", "0.5", "--seed", "x", "--space", "oklab", "--vivid", "--together", "--force", "--no-smooth",
           "--match", "rank", "--lightness", "1.5", "--gamut", "map", "--fps", "0", "--help-not-real", "", "scene:neon",
           "scene:nope", "MISSING.png", "BAD"]


@given(st.sampled_from(["extract", "transfer", "posterise", "contrast", "video", "nope"]),
       st.lists(st.sampled_from(OPTIONS), max_size=8))
@settings(max_examples=150 if os.environ.get("HYPOTHESIS_PROFILE") != "fuzz" else 1500)
def test_random_command_lines_never_crash(tmp_path_factory, command, args):
    from palette_thief import cli

    folder = tmp_path_factory.mktemp("cli")
    (folder / "BAD").write_bytes(b"not a picture")
    args = [str(folder / "out.png") if a == "OUT" else str(folder / a) if a in ("BAD", "MISSING.png") else a for a in args]
    assume("--help" not in args)
    try:
        code = cli.main([command, *args])
    except SystemExit as e:   # argparse's usage errors exit with 2
        code = e.code
    assert code in (0, 1, 2, None)
