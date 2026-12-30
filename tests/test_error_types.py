"""The library's own raise sites raise its structured errors, and each is still the built-in exception it was."""
import numpy as np
import pytest

from palette_thief import (
    InvalidImageError,
    InvalidOptionError,
    InvalidPaletteError,
    MissingFileError,
    PaletteThiefError,
    UnreadableFileError,
    UnsupportedFormatError,
    WideImage,
    colour_mask,
    delta_e,
    export,
    iter_frames,
    kmeans,
    load_image,
    palette,
    plan_transfer,
    posterise,
    readable,
    save_image,
    transfer,
    transport_plan,
)
from palette_thief.dither import bayer_matrix

IMG = np.random.default_rng(0).random((16, 16, 3))
COLOURS = np.array([[1.0, 0, 0], [0, 0, 1.0]])


@pytest.mark.parametrize("call, error, builtin, message", [
    (lambda: palette(np.zeros((0, 0, 3))), InvalidImageError, ValueError, "the image is empty"),
    (lambda: palette(np.zeros((4, 4, 5))), InvalidImageError, ValueError, "expected an image of shape"),
    (lambda: palette(np.full((4, 4, 3), np.nan)), InvalidImageError, ValueError, "NaN or infinite"),
    (lambda: palette(np.full((4, 4, 3), 2.0)), InvalidImageError, ValueError, "float images must have values"),
    (lambda: palette(np.zeros((4, 4, 4))), InvalidImageError, ValueError, "no opaque pixels"),
    (lambda: palette([]), InvalidImageError, ValueError, "at least one picture"),
    (lambda: WideImage(np.full((2, 2, 3), np.inf)), InvalidImageError, ValueError, "NaN or infinite"),
    (lambda: transfer(IMG, np.zeros((2, 4))), InvalidPaletteError, ValueError, "expected palette colours of shape"),
    (lambda: transfer(IMG, COLOURS * 3), InvalidPaletteError, ValueError, "palette colours must be RGB floats"),
    (lambda: transfer(IMG, COLOURS, source_shares=[1, -1]), InvalidPaletteError, ValueError, "source_shares must be"),
    (lambda: export(COLOURS, [1, 2, 3]), InvalidPaletteError, ValueError, "one share per colour"),
    (lambda: transport_plan([0, 0], [1], np.zeros((2, 1))), InvalidPaletteError, ValueError, "non-empty sets of masses"),
    (lambda: palette(IMG, k=0), InvalidOptionError, ValueError, "k must be at least 1"),
    (lambda: palette(IMG, space="hsv"), InvalidOptionError, ValueError, "space must be one of"),
    (lambda: kmeans(np.zeros((3, 3)), 5), InvalidOptionError, ValueError, "more than the 3 points"),
    (lambda: transfer(IMG, COLOURS, strength=2), InvalidOptionError, ValueError, "strength must be"),
    (lambda: plan_transfer(IMG, COLOURS, match="nope"), InvalidOptionError, ValueError, "match must be one of"),
    (lambda: transfer(IMG, COLOURS, gamut="nope"), InvalidOptionError, ValueError, "gamut must be"),
    (lambda: transfer(IMG, COLOURS, mask=np.zeros((2, 2))), InvalidOptionError, ValueError, "mask must have"),
    (lambda: posterise(IMG, COLOURS, dither="nope"), InvalidOptionError, ValueError, "dither must be"),
    (lambda: transport_plan([1], [1], np.zeros((1, 1)), method="nope"), InvalidOptionError, ValueError, "method must be"),
    (lambda: colour_mask(IMG, (1, 0, 0), tolerance=-1), InvalidOptionError, ValueError, "must not be negative"),
    (lambda: delta_e(np.zeros(3), np.zeros(3), formula="nope"), InvalidOptionError, ValueError, "formula must be"),
    (lambda: readable("#000", "#fff", ratio=30), InvalidOptionError, ValueError, "ratio must be"),
    (lambda: bayer_matrix(3), InvalidOptionError, ValueError, "power of two"),
    (lambda: load_image("scene:no-such-scene"), InvalidOptionError, ValueError, "unknown scene"),
    (lambda: export(COLOURS, fmt="nope"), UnsupportedFormatError, ValueError, "unknown format"),
])
def test_structured_and_builtin(call, error, builtin, message):
    with pytest.raises(error, match=message) as info:
        call()
    assert isinstance(info.value, builtin) and isinstance(info.value, PaletteThiefError)


def test_unknown_picture_format(tmp_path):
    with pytest.raises(UnsupportedFormatError, match="unknown picture format") as info:
        save_image(IMG, tmp_path / "x.nope")
    assert isinstance(info.value, ValueError)


def test_damaged_file(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\n" + b"rubbish" * 20)
    with pytest.raises(UnreadableFileError) as info:
        load_image(bad)
    assert isinstance(info.value, OSError)


def test_missing_file_is_still_file_not_found(tmp_path):
    missing = tmp_path / "nowhere.png"
    with pytest.raises(MissingFileError) as info:
        load_image(missing)
    e = info.value
    assert isinstance(e, FileNotFoundError) and isinstance(e, UnreadableFileError) and isinstance(e, OSError)
    assert e.filename is not None and "nowhere.png" in str(e)
    with pytest.raises(FileNotFoundError):
        next(iter_frames(missing))
