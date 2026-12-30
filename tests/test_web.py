"""The JavaScript library (js/src/palette.js, which the browser demo runs) must compute what the Python package computes."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from test_vivid import field_with_a_flower

from palette_thief import core, design, export, palette, posterise, transfer
from palette_thief.export import export as export_text
from palette_thief.export import to_ase, to_hex
from palette_thief.scenes import SCENES

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None or not (ROOT / "js" / "src" / "palette.js").exists(),
                                reason="needs Node.js and the js/ folder of a source checkout")


# A 12 x 12 picture with three opaque colours and a transparent corner hiding a fourth.
FEW = np.zeros((12, 12, 4))
FEW[..., 3] = 1
FEW[:6, :, :3] = [0.9, 0.2, 0.1]
FEW[6:, :6, :3] = [0.1, 0.3, 0.8]
FEW[6:, 6:, :3] = [0.95, 0.9, 0.3]
FEW[:3, :3] = [0.0, 1.0, 0.0, 0.0]


# Five well-separated colours with noise, for the automatic palette size.
_rng = np.random.default_rng(5)
AUTO_TEST = np.clip(np.array([[0.9, 0.1, 0.1], [0.1, 0.6, 0.2], [0.15, 0.2, 0.85], [0.95, 0.85, 0.2], [0.1, 0.1, 0.1]])[
    _rng.permutation(np.repeat(np.arange(5), 20 * 20 // 5))].reshape(20, 20, 3) + _rng.normal(0, 0.02, (20, 20, 3)), 0, 1)


@pytest.fixture(scope="module")
def run():
    rng = np.random.default_rng(0)
    rgb = rng.random((300, 3))
    box = rng.random((9, 11, 3))
    image = SCENES["sunset"]()[::2, ::2]
    colours, shares = palette(SCENES["neon"](), 5)
    job = {
        "rgb": rgb.tolist(),
        # Lab colours far and slightly out of gamut, plus lighter than white and darker than black.
        "wild": (rng.random((400, 3)) * [120, 300, 300] - [10, 150, 150]).tolist(),
        "box": {"a": box.tolist(), "h": 9, "w": 11, "ch": 3, "r": 2},
        "colours": colours.tolist(), "shares": shares.tolist(), "k": 5,
        "image": {"rgb": image.tolist(), "h": image.shape[0], "w": image.shape[1]},
        "few": {"rgb": FEW[..., :3].tolist(), "alpha": FEW[..., 3].tolist(), "h": 12, "w": 12},
        "flower": {"rgb": field_with_a_flower().tolist()},
        "autoK": [SCENES[n]()[::2, ::2].tolist() for n in SCENES] + [AUTO_TEST.tolist()],
        "pairs": rng.random((40, 2, 3)).tolist(),
        "fewMask": np.linspace(0, 1, 144).tolist(),
        "plans": [{"a": rng.random(n).tolist(), "b": rng.random(m).tolist(), "cost": (rng.random((n, m)) * 100).tolist()}
                  for n, m in [(1, 4), (5, 5), (6, 3), (9, 12)]],
    }
    res = subprocess.run(["node", str(ROOT / "tests" / "web" / "run.mjs")], input=json.dumps(job),
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return job, json.loads(res.stdout), rgb, box, image, colours, shares


def test_lab_conversion_matches(run):
    _, out, rgb, *_ = run
    np.testing.assert_allclose(np.reshape(out["lab"], (-1, 3)), core.rgb_to_lab(rgb), atol=1e-9)
    np.testing.assert_allclose(np.reshape(out["back"], (-1, 3)), rgb, atol=1e-9)


def test_gamut_mapping_matches(run):
    job, out, *_ = run
    wild = np.array(job["wild"])
    np.testing.assert_allclose(np.reshape(out["mapped"], (-1, 3)), core.lab_to_rgb(wild, gamut="map"), atol=1e-9)
    np.testing.assert_allclose(np.reshape(out["clipped"], (-1, 3)), core.lab_to_rgb(wild), atol=1e-9)


def test_box_mean_matches(run):
    _, out, _, box, *_ = run
    np.testing.assert_allclose(np.reshape(out["box"], box.shape), core._box(box, 2), atol=1e-12)


def test_exports_match_python_text(run):
    _, out, *_, colours, shares = run
    for fmt, text in out["exports"].items():
        if fmt == "tokens":   # JavaScript puts keys like "1" before "$type", so compare the data
            assert json.loads(text) == json.loads(export(colours, shares, fmt, name="test"))
        else:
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


# The two sides cluster with different random numbers. Python against itself with another seed
# differs by about 1.2 on this picture, so the ports must agree to within that noise.
@pytest.mark.parametrize("smooth, strength, key", [(True, 1, "transfer"), (False, 1, "transferRaw"), (True, 0.5, "transferHalf")])
def test_transfer_looks_the_same(run, smooth, strength, key):
    _, out, _, _, image, colours, _ = run
    js = np.reshape(out[key], image.shape)
    assert core.delta_e(js, transfer(image, colours, smooth=smooth, strength=strength), "ciede2000") < 1.5


def test_rank_at_full_lightness_looks_the_same(run):
    _, out, _, _, image, colours, shares = run
    js = np.reshape(out["rankFull"], image.shape)
    assert core.delta_e(js, transfer(image, colours, source_shares=shares, match="rank", lightness=1), "ciede2000") < 1.5


def test_transport_plans_match_exactly(run):
    job, out, *_ = run
    for problem, js in zip(job["plans"], out["plans"]):
        py = core.transport_plan(problem["a"], problem["b"], np.array(problem["cost"]))
        np.testing.assert_allclose(np.reshape(js, py.shape), py, atol=1e-12)


@pytest.mark.parametrize("match", ["transport", "rank"])
@pytest.mark.parametrize("lightness", [0, 0.5, 1])
def test_every_match_is_exact_when_the_clusters_are(run, match, lightness):
    # FEW has three flat colours, so both sides find the same clusters and must agree exactly.
    job, out, *_, colours, shares = run
    js = np.reshape(out["fewMatches"][f"{match}-{lightness}"], (12, 12, 3))
    py = transfer(FEW, colours, source_shares=shares, match=match, lightness=lightness, smooth=False)
    np.testing.assert_allclose(js, py[..., :3], atol=1e-6)


def test_few_colours_and_transparency_match(run):
    _, out, *_, colours, _ = run
    py_colours, py_shares = palette(FEW, 6)
    np.testing.assert_allclose(out["fewPalette"]["colours"], py_colours, atol=1e-9)
    np.testing.assert_allclose(out["fewPalette"]["shares"], py_shares, atol=1e-9)
    assert len(py_colours) == 3   # the hidden green under the transparent corner is ignored
    js = np.reshape(out["fewTransfer"], (12, 12, 3))
    py = transfer(FEW, colours)
    np.testing.assert_allclose(js, py[..., :3], atol=1e-6)
    assert "no opaque pixels" in out["allTransparent"]


def test_vivid_palette_finds_the_flower_in_the_browser_too(run):
    _, out, _, _, image, *_ = run
    assert core.rgb_to_lab(np.array(out["vividFlower"]["colours"]))[:, 1].max() > 50
    assert out["vividZero"] == out["palette"]   # vivid 0 is the ordinary palette


def test_auto_k_matches(run):
    job, out, *_ = run
    want = [core.choose_k(np.array(im)) for im in job["autoK"]]
    # The browser clusters with its own random numbers, so on photo-like pictures a borderline
    # count can differ by one; on clearly separated colours it must agree exactly.
    assert all(abs(a - b) <= 1 for a, b in zip(out["autoK"], want))
    assert out["autoK"][-1] == want[-1] == 5


def test_colour_mask_matches(run):
    job, out, rgb, *_ = run
    want = core.colour_mask(rgb.reshape(-1, 1, 3), job["colours"][0], 12, 8).reshape(-1)
    np.testing.assert_allclose(out["mask"], want, atol=1e-5)


def test_contrast_readable_and_harmonies_match(run):
    job, out, *_ = run
    for (a, b), got, r45, r7 in zip(job["pairs"], out["contrast"], out["readable"], out["readableAAA"]):
        assert got == pytest.approx(float(design.contrast_ratio(a, b)), abs=1e-12)
        np.testing.assert_allclose(r45, design.readable(a, b, 4.5), atol=1e-9)
        np.testing.assert_allclose(r7, design.readable(a, b, 7), atol=1e-9)
    for c, got in zip(job["colours"], out["harmonies"]):
        want = design.harmonies(c)
        assert set(got) == set(want)
        for name in want:
            np.testing.assert_allclose(got[name], want[name], atol=1e-9)


def test_tokens_and_ase_match(run):
    job, out, *_ = run
    assert json.loads(out["tokens"]) == json.loads(export_text(job["colours"], job["shares"], "tokens", "test"))
    assert bytes(out["ase"]) == to_ase(job["colours"], "test")


def test_masked_transfer_matches(run):
    job, out, *_ = run
    mask = np.array(job["fewMask"]).reshape(12, 12)
    want = transfer(FEW, np.array(job["colours"]), source_shares=job["shares"], smooth=False, mask=mask)
    np.testing.assert_allclose(np.reshape(out["fewMasked"], (12, 12, 3)), want[..., :3], atol=1e-6)


def test_locked_colours_stay_in_the_palette(run):
    job, out, *_ = run
    got = [to_hex(c) for c in out["locked"]["colours"]]
    assert len(got) == 5
    for j in (0, 2):
        assert to_hex(job["colours"][j]) in got
    assert sum(out["locked"]["shares"]) == pytest.approx(1)
