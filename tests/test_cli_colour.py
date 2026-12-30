"""The cvd and gamut commands."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from palette_thief import load_image, simulate_cvd
from palette_thief.cli import main


@pytest.fixture
def red_green(tmp_path):
    px = np.zeros((20, 20, 3), np.uint8)
    px[:, :10] = (215, 30, 30)
    px[:, 10:] = (30, 150, 30)
    path = tmp_path / "rg.png"
    Image.fromarray(px).save(path)
    return path


def test_cvd_simulates(red_green, tmp_path):
    out = tmp_path / "sim.png"
    assert main(["cvd", str(red_green), "--type", "protan", "--severity", "0.7", "-o", str(out)]) == 0
    want = simulate_cvd(load_image(red_green), "protan", 0.7)
    assert np.abs(load_image(out) - want).max() <= 0.5 / 255 + 1e-9
    # deutan by default; refuses to overwrite without --force
    with pytest.raises(SystemExit):
        main(["cvd", str(red_green), "-o", str(out)])
    assert main(["cvd", str(red_green), "-o", str(out), "--force"]) == 0
    assert np.abs(load_image(out) - simulate_cvd(load_image(red_green), "deutan")).max() <= 0.5 / 255 + 1e-9


def test_cvd_check(red_green, capsys):
    assert main(["cvd", str(red_green), "--check", "-k", "2"]) == 1   # red and green: found
    text = capsys.readouterr().out
    assert "protan" in text and "deutan" in text and "tritan (blue-weak): none" in text
    assert main(["cvd", str(red_green), "--check", "-k", "2", "--type", "tritan"]) == 0
    assert "deutan" not in capsys.readouterr().out
    assert main(["cvd", str(red_green), "--check", "-k", "2", "--severity", "0"]) == 0


def test_cvd_needs_something_to_do(red_green, capsys):
    with pytest.raises(SystemExit):
        main(["cvd", str(red_green)])
    assert "--check" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["cvd", str(red_green), "--check", "--severity", "2"])


@pytest.mark.parametrize("wheel", [False, True])
def test_gamut_writes_svg(red_green, tmp_path, wheel):
    out = tmp_path / "g.svg"
    args = ["gamut", str(red_green), "-o", str(out), "-k", "2", "--samples", "30"] + (["--wheel"] if wheel else [])
    assert main(args) == 0
    root = ET.parse(out).getroot()
    swatches = [e for e in root.iter() if e.get("class") == "swatch"]
    assert len(swatches) == 2 and len([e for e in root.iter() if e.get("class") == "sample"]) == 30
    assert main(["gamut", "scene:sunset", "-o", str(out), "--force", "--samples", "0", "--wide"]) == 0
    assert not [e for e in ET.parse(out).getroot().iter() if e.get("class") == "sample"]
