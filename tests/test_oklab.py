import numpy as np
import pytest

from palette_thief import oklab_to_rgb, palette, rgb_to_oklab
from palette_thief.cli import main
from palette_thief.scenes import SCENES


# Reference values from Björn Ottosson's OKLab post (https://bottosson.github.io/posts/oklab/) and its sRGB examples.
@pytest.mark.parametrize("rgb, lab", [
    ([1.0, 1.0, 1.0], [1.0, 0.0, 0.0]),
    ([1.0, 0.0, 0.0], [0.627955, 0.224863, 0.125846]),
    ([0.0, 1.0, 0.0], [0.866440, -0.233888, 0.179498]),
    ([0.0, 0.0, 1.0], [0.452014, -0.032457, -0.311528]),
])
def test_known_oklab_values(rgb, lab):
    np.testing.assert_allclose(rgb_to_oklab(np.array(rgb)), lab, atol=1e-5)


def test_oklab_round_trip():
    x = np.random.default_rng(0).random((500, 3))
    np.testing.assert_allclose(oklab_to_rgb(rgb_to_oklab(x)), x, atol=1e-7)


def test_palette_in_oklab():
    colours, shares = palette(SCENES["forest"](), 5, "oklab")
    assert colours.shape == (5, 3) and abs(shares.sum() - 1) < 1e-9
    with pytest.raises(ValueError):
        palette(SCENES["forest"](), 5, "hsv")


def test_cli_oklab(capsys):
    assert main(["extract", "scene:neon", "-k", "3", "-f", "hex", "--space", "oklab"]) == 0
    assert len(capsys.readouterr().out.split()) == 3
