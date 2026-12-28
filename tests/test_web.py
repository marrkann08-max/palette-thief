"""The browser demo (docs/palette.js) must compute what the Python package computes."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from palette_thief import core, export, palette, posterise, transfer
from palette_thief.scenes import SCENES

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None or not (ROOT / "docs" / "palette.js").exists(),
                                reason="needs Node.js and the docs/ folder of a source checkout")


@pytest.fixture(scope="module")
def run():
    rng = np.random.default_rng(0)
    rgb = rng.random((300, 3))
    box = rng.random((9, 11, 3))
    image = SCENES["sunset"]()[::2, ::2]
    colours, shares = palette(SCENES["neon"](), 5)
    job = {
        "rgb": rgb.tolist(),
        "box": {"a": box.tolist(), "h": 9, "w": 11, "ch": 3, "r": 2},
        "colours": colours.tolist(), "shares": shares.tolist(), "k": 5,
        "image": {"rgb": image.tolist(), "h": image.shape[0], "w": image.shape[1]},
    }
    res = subprocess.run(["node", str(ROOT / "tests" / "web" / "run.mjs")], input=json.dumps(job),
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return job, json.loads(res.stdout), rgb, box, image, colours, shares


def test_lab_conversion_matches(run):
    _, out, rgb, *_ = run
    np.testing.assert_allclose(np.reshape(out["lab"], (-1, 3)), core.rgb_to_lab(rgb), atol=1e-9)
    np.testing.assert_allclose(np.reshape(out["back"], (-1, 3)), rgb, atol=1e-9)


def test_box_mean_matches(run):
    _, out, _, box, *_ = run
    np.testing.assert_allclose(np.reshape(out["box"], box.shape), core._box(box, 2), atol=1e-12)


def test_exports_match_python_text(run):
    _, out, *_, colours, shares = run
    for fmt, text in out["exports"].items():
        assert text == export(colours, shares, fmt, name="test"), fmt


def test_posterise_matches(run):
    _, out, _, _, image, colours, _ = run
    np.testing.assert_allclose(np.reshape(out["posterise"], image.shape), posterise(image, colours), atol=1e-12)


def test_palette_finds_the_same_colours(run):
    # The two use different random number generators, so the clusters can differ slightly.
    _, out, _, _, image, *_ = run
    py, _ = palette(image, 5)
    js = np.array(out["palette"]["colours"])
    d = core.ciede2000(core.rgb_to_lab(py)[:, None], core.rgb_to_lab(js)[None])
    assert d.min(1).max() < 1.5
    assert abs(sum(out["palette"]["shares"]) - 1) < 1e-9


@pytest.mark.parametrize("smooth, key", [(True, "transfer"), (False, "transferRaw")])
def test_transfer_looks_the_same(run, smooth, key):
    _, out, _, _, image, colours, _ = run
    js = np.reshape(out[key], image.shape)
    assert core.delta_e(js, transfer(image, colours, smooth=smooth), "ciede2000") < 1.0
