import numpy as np
import pytest

from palette_thief import palette
from palette_thief.cli import main
from palette_thief.core import rgb_to_lab


def field_with_a_flower():
    """A noisy field of six greens with a small red flower: 0.36% of the picture.

    (With adaptive restarts, k-means on its own gives a flower of 0.5% or more its own slot, since that is the
    better clustering; below that, only ``vivid`` keeps it.)"""
    rng = np.random.default_rng(0)
    img = np.empty((200, 200, 3))
    for i, green in enumerate(np.linspace([0.05, 0.2, 0.05], [0.6, 0.85, 0.4], 6)):
        img[i * 200 // 6:(i + 1) * 200 // 6] = green
    img += rng.normal(0, 0.05, img.shape)
    img[80:92, 80:92] = [0.85, 0.10, 0.12]
    return np.clip(img, 0, 1)


def reddest(colours):
    lab = rgb_to_lab(colours)
    return lab[:, 1].max()   # a: green (negative) to red (positive)


def test_vivid_finds_the_small_red_flower():
    img = field_with_a_flower()
    plain, _ = palette(img, 4)
    assert reddest(plain) < 20          # four greens: the flower is out-voted
    for v in (0.5, 1):
        vivid, shares = palette(img, 4, vivid=v)
        assert reddest(vivid) > 50      # the flower gets its own colour
        red = np.argmax(rgb_to_lab(vivid)[:, 1])
        assert shares[red] == pytest.approx(0.0036, abs=0.002)   # and its share is still the area it covers


def test_vivid_zero_is_the_ordinary_palette():
    img = field_with_a_flower()
    a, sa = palette(img, 4)
    b, sb = palette(img, 4, vivid=0)
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(sa, sb)


def test_vivid_shares_sum_to_one_and_bad_values_are_refused():
    img = field_with_a_flower()
    for v in (0.25, 0.5, 1):
        _, shares = palette(img, 5, vivid=v, space="oklab")
        assert shares.sum() == pytest.approx(1)
    for v in (-0.1, 1.5):
        with pytest.raises(ValueError, match="vivid"):
            palette(img, 3, vivid=v)


def test_vivid_flag(capsys):
    assert main(["extract", "scene:forest", "--vivid", "0.5", "-f", "hex"]) == 0
    assert len(capsys.readouterr().out.split()) == 6
