"""Inputs that are not plain RGB photos: transparency, tiny images, few colours, other dtypes, bad values."""
import numpy as np
import pytest
from PIL import Image

from palette_thief import load_image, palette, posterise, save_image, transfer
from palette_thief.cli import main
from palette_thief.scenes import SCENES

RED, BLUE = [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]


def _half_transparent():
    """Left half opaque blue; right half fully transparent, with red hidden under it."""
    img = np.zeros((20, 20, 4))
    img[:, :10] = BLUE + [1.0]
    img[:, 10:] = RED + [0.0]
    return img


def test_transparent_pixels_are_left_out_of_the_palette():
    colours, shares = palette(_half_transparent(), 4)
    np.testing.assert_allclose(colours, [BLUE])
    np.testing.assert_allclose(shares, [1.0])


def test_fully_transparent_image_is_an_error():
    img = np.zeros((5, 5, 4))
    with pytest.raises(ValueError, match="no opaque pixels"):
        palette(img, 3)


def test_repaints_keep_alpha():
    img = _half_transparent()
    colours = palette(SCENES["sunset"](), 4)[0]
    for out in (posterise(img, colours), transfer(img, colours), transfer(img, colours, smooth=False)):
        assert out.shape == (20, 20, 4)
        np.testing.assert_array_equal(out[..., 3], img[..., 3])


def test_fewer_distinct_colours_than_k_returns_them_exactly():
    img = np.zeros((2, 2, 3))
    img[0, 0], img[1, 1] = RED, BLUE
    colours, shares = palette(img, 6)
    assert len(colours) == 3
    np.testing.assert_allclose(shares, [0.5, 0.25, 0.25])
    assert {tuple(c) for c in np.round(colours, 6)} == {(0, 0, 0), (1, 0, 0), (0, 0, 1)}


def test_one_pixel_image():
    colours, shares = palette(np.array([[[0.2, 0.4, 0.6]]]), 5)
    np.testing.assert_allclose(colours, [[0.2, 0.4, 0.6]])
    out = transfer(np.array([[[0.5, 0.5, 0.5]]]), palette(SCENES["forest"](), 5)[0])
    assert out.shape == (1, 1, 3)


def test_transfer_onto_a_flat_or_two_colour_target():
    colours, _ = palette(SCENES["neon"](), 6)
    flat = np.full((30, 30, 3), 0.5)
    out = transfer(flat, colours, lightness=1)
    np.testing.assert_allclose(out, np.broadcast_to(colours[0], out.shape), atol=1e-6)   # takes the most common colour
    two = np.zeros((30, 30, 3))
    two[:, 15:] = 1.0
    out = transfer(two, colours)
    lab_l = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]   # noqa: E731
    assert lab_l(out[0, 0]) < lab_l(out[0, -1])   # dark stays darker than light


def test_greyscale_and_integer_images():
    grey = np.linspace(0, 1, 64).reshape(8, 8)
    assert palette(grey, 3)[0].shape == (3, 3)
    u8 = (SCENES["forest"]() * 255).astype(np.uint8)
    u16 = u8.astype(np.uint16) * 257
    np.testing.assert_allclose(palette(u8, 4)[0], palette(u16, 4)[0], atol=1e-9)
    np.testing.assert_allclose(palette(u8, 4)[0], palette(u8 / 255.0, 4)[0], atol=1e-9)


@pytest.mark.parametrize("bad, message", [
    (np.full((4, 4, 3), np.nan), "NaN"),
    (np.full((4, 4, 3), 255.0), r"\[0, 1\]"),
    (np.zeros((0, 0, 3)), "empty"),
    (np.zeros((4, 4, 5)), "shape"),
])
def test_bad_images_raise_clear_errors(bad, message):
    with pytest.raises(ValueError, match=message):
        palette(bad, 3)


def test_bad_palettes_raise_clear_errors():
    img = SCENES["forest"]()
    for bad in ([], [[1.2, 0, 0]], [[0, 0]], [[np.nan, 0, 0]]):
        with pytest.raises(ValueError):
            posterise(img, bad)
    with pytest.raises(ValueError):
        palette(img, 0)


def test_png_alpha_round_trip(tmp_path):
    img = _half_transparent()
    path = tmp_path / "half.png"
    save_image(img, path)
    assert load_image(path).shape == (20, 20, 3)
    back = load_image(path, alpha=True)
    assert back.shape == (20, 20, 4)
    np.testing.assert_allclose(back, img, atol=1 / 255)


def test_rgba_saved_as_jpeg_is_flattened_on_white(tmp_path):
    img = _half_transparent()
    save_image(img, tmp_path / "half.jpg")
    with Image.open(tmp_path / "half.jpg") as out:
        assert out.mode == "RGB"
        assert min(out.getpixel((18, 10))) > 240   # the transparent half became white, not hidden red


def test_cli_on_transparent_png(tmp_path, capsys):
    path = tmp_path / "logo.png"
    save_image(_half_transparent(), path)
    assert main(["extract", str(path), "-k", "4", "-f", "hex"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "#0000ff"
    assert "only 1 distinct colour," in captured.err
    out = tmp_path / "out.png"
    assert main(["transfer", "scene:sunset", str(path), "-o", str(out)]) == 0
    with Image.open(out) as res:
        assert res.mode == "RGBA"


def test_cli_reports_bad_files_cleanly(tmp_path):
    bad = tmp_path / "notes.png"
    bad.write_text("not a picture")
    with pytest.raises(SystemExit) as exit_info:
        main(["extract", str(bad)])
    assert exit_info.value.code == 1
