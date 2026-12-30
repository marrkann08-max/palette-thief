"""Files saved by released versions still load, and give the recorded answers (tests/fixtures/compat/, see its README.md).

The fixtures are never regenerated: a change that breaks one of these tests breaks files users have on disk. If a
format really must change, bump its version, keep reading the old one, and add a new fixture folder.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from palette_thief import Palette, PlanFile, TransferPlan, from_display_p3, load_plan, plan_from_dict, to_display_p3

ROOT = Path(__file__).resolve().parent.parent
COMPAT = ROOT / "tests" / "fixtures" / "compat"
PICTURE = np.load(COMPAT / "picture.npy")

PALETTE_FOLDERS = sorted(p for p in COMPAT.iterdir() if p.is_dir() and p.name.startswith("palette-"))
PLAN_FOLDERS = sorted(p for p in COMPAT.iterdir() if p.is_dir() and p.name.startswith("plan-v"))


def _cases(folders):
    for folder in folders:
        expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
        for name, want in expected.items():
            yield pytest.param(folder / name, want, id=f"{folder.name}/{name}")


def test_fixture_folders_are_present():
    names = {p.name for p in PALETTE_FOLDERS + PLAN_FOLDERS}
    assert {"palette-0.1.0", "palette-0.2.0", "plan-v1"} <= names
    assert (COMPAT / "settings-v1" / "settings.json").exists()


# --- palettes ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("path", "want"), list(_cases(PALETTE_FOLDERS)))
def test_saved_palette_loads(path, want):
    p = Palette.from_file(path)
    assert p.hex == want["hex"]
    assert p.name == want["name"] and p.gamut == want["gamut"]
    np.testing.assert_allclose(p.shares, want["shares"], rtol=0, atol=1e-12)
    np.testing.assert_allclose(np.asarray(p.colours, dtype=float), want["colours"], rtol=0, atol=1e-9)


@pytest.mark.parametrize("folder", PALETTE_FOLDERS, ids=lambda f: f.name)
def test_saved_palettes_hold_the_palette_that_was_written(folder):
    """Independent of expected.json: every sRGB file's hex codes are the written colours', and the formats that keep
    shares give them back to their precision."""
    made = json.loads((folder / "made-by.json").read_text(encoding="utf-8"))
    want_hex = ["#" + "".join(f"{round(v * 255):02x}" for v in c) for c in made["colours"]]
    shares = np.array(made["shares"]) / sum(made["shares"])
    precision = {"palette.json": 1e-4, "palette.svg": 1e-4, "palette.tokens.json": 1e-3, "palette.palette.json": 0}
    for path in folder.iterdir():
        if path.name in ("made-by.json", "expected.json") or path.name.startswith("wide-"):
            continue
        p = Palette.from_file(path)
        assert p.hex == want_hex, path.name
        if path.name in precision:
            np.testing.assert_allclose(p.shares / p.shares.sum(), shares, rtol=0, atol=precision[path.name] + 1e-12,
                                       err_msg=path.name)
        if path.name == "palette.palette.json":   # lossless
            assert np.array_equal(np.asarray(p.colours), np.array(made["colours"]))


def test_wide_palettes_keep_their_colours_beyond_srgb():
    folder = COMPAT / "palette-0.2.0"
    made = json.loads((folder / "made-by.json").read_text(encoding="utf-8"))
    exact = Palette.from_file(folder / "wide-palette.palette.json")
    assert exact.gamut == "p3" and np.array_equal(np.asarray(exact.colours), np.array(made["wide"]))
    for name in ("wide-palette.json", "wide-palette.css", "wide-palette.tokens.json"):
        p = Palette.from_file(folder / name)
        assert p.gamut == "p3"
        # Display P3, clipped to the P3 gamut and written to 4 decimals: within a few 1e-4 in extended sRGB.
        in_p3 = from_display_p3(np.clip(to_display_p3(np.array(made["wide"])), 0, 1))
        np.testing.assert_allclose(np.asarray(p.colours), in_p3, rtol=0, atol=5e-4, err_msg=name)


# --- transfer plans ------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("path", "want"), list(_cases(PLAN_FOLDERS)))
def test_saved_plan_applies_as_recorded(path, want):
    plan = load_plan(path)
    assert isinstance(plan, PlanFile)
    assert plan.library_version == want["library_version"]
    assert plan.options == want["options"]
    assert plan.settings() == want["settings"]
    stored = np.load(path.with_name(path.name.replace(".plan.json", ".applied.npz")))
    # The float64 paths to rounding; the smoothed path works in float32 (documented as within 1e-5 of float64).
    np.testing.assert_allclose(plan.apply(PICTURE, smooth=False), stored["sharp"], rtol=0, atol=1e-9)
    np.testing.assert_allclose(plan.apply(PICTURE, smooth=False, gamut="clip"), stored["clip"], rtol=0, atol=1e-9)
    np.testing.assert_allclose(plan.apply(PICTURE), stored["smooth"], rtol=0, atol=1e-5)
    # The same file through TransferPlan.load and through the parsed JSON.
    same = TransferPlan.load(path)
    assert np.array_equal(same.centres, plan.centres) and np.array_equal(same.shifts, plan.shifts)
    parsed = plan_from_dict(json.loads(path.read_text(encoding="utf-8")))
    assert np.array_equal(parsed.shifts, plan.shifts) and parsed.spatial == plan.spatial


def test_every_match_method_has_a_saved_plan():
    matches = {json.loads(p.read_text(encoding="utf-8"))["options"]["match"] for f in PLAN_FOLDERS for p in f.glob("*.plan.json")}
    assert {"transport", "sinkhorn", "rank", "unbalanced", "partial"} <= matches
    assert any(json.loads(p.read_text(encoding="utf-8"))["spatial"] for f in PLAN_FOLDERS for p in f.glob("*.plan.json"))


# --- the browser app: settings files and palettes from Python ----------------------------------------------------

node = pytest.mark.skipif(shutil.which("node") is None or not (ROOT / "js").exists(),
                          reason="needs Node.js and the js/ folder of a source checkout")


@node
def test_app_reads_its_old_settings_and_python_palettes():
    out = subprocess.run(["node", str(ROOT / "js" / "test" / "compat.mjs")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr + out.stdout
    assert out.stdout.startswith("ok:")


@node
@pytest.mark.xfail(strict=True, reason="BUG: the browser app's import (docs/settings.js parseImport) refuses the Python "
                                       "package's own .palette.json ('Colour 1 has no hex code.'): its colours are [r, g, b] "
                                       "arrays, though settings.js says it reads palettes the Python package exports")
@pytest.mark.parametrize("name", ["palette.palette.json", "wide-palette.palette.json"])
def test_app_reads_python_native_palette_files(name):
    path = COMPAT / "palette-0.2.0" / name
    script = ("import { readFileSync } from 'node:fs';"
              "const S = await import('data:text/javascript;base64,' + readFileSync(process.argv[1]).toString('base64'));"
              "const got = S.parseImport(readFileSync(process.argv[2], 'utf8'), process.argv[2]);"
              "console.log(JSON.stringify(got.palette.colours.map(S.hexOf)));")
    out = subprocess.run(["node", "--input-type=module", "-e", script, str(ROOT / "docs" / "settings.js"), str(path)],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == Palette.from_file(path).hex
