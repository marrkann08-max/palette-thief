import json

import numpy as np
import pytest

from palette_thief.export import FORMATS, export, to_ase, to_hex

COLOURS = np.array([[1.0, 0.0, 0.0], [0.0, 0.5, 1.0]])
SHARES = np.array([0.7, 0.3])


def test_to_hex():
    assert to_hex([1, 0, 0]) == "#ff0000"
    assert to_hex([0, 0.5, 1]) == "#0080ff"
    assert to_hex([1.2, -0.1, 0]) == "#ff0000"


def test_hex():
    assert export(COLOURS, SHARES, "hex") == "#ff0000\n#0080ff\n"


def test_json_round_trips():
    data = json.loads(export(COLOURS, SHARES, "json", name="sunset"))
    assert data["name"] == "sunset"
    assert data["colours"][0] == {"hex": "#ff0000", "rgb": [255, 0, 0], "share": 0.7}


def test_css_and_scss():
    assert "--brand-1: #ff0000;" in export(COLOURS, SHARES, "css", name="brand")
    assert export(COLOURS, SHARES, "scss", name="brand") == "$brand-1: #ff0000;\n$brand-2: #0080ff;\n"


def test_tailwind():
    assert json.loads(export(COLOURS, SHARES, "tailwind", name="dusk")) == {"dusk": {"1": "#ff0000", "2": "#0080ff"}}


def test_gimp_palette():
    text = export(COLOURS, SHARES, "gpl", name="dusk")
    assert text.startswith("GIMP Palette\nName: dusk\n")
    assert "255   0   0\t#ff0000" in text


def test_svg_widths_follow_shares_and_name_is_escaped():
    svg = export(COLOURS, SHARES, "svg", name="<a&b>")
    assert 'width="420.00"' in svg and 'width="180.00"' in svg
    assert "<title>&lt;a&amp;b&gt;</title>" in svg


def test_every_format_works_without_shares():
    for fmt in FORMATS:
        assert export(COLOURS, fmt=fmt)


def test_unknown_format():
    with pytest.raises(ValueError):
        export(COLOURS, SHARES, "pdf")


@pytest.mark.parametrize("colours, shares, message", [
    (np.array([[0.1, 0.2, np.nan]]), None, "palette colours"),
    (np.array([[0.1, 0.2, 1.5]]), None, "palette colours"),
    (np.array([0.1, 0.2, 0.3]), None, "shape"),
    (np.zeros((0, 3)), None, "shape"),
    (np.zeros((2, 3)), [0.5], "one share per colour"),
    (np.zeros((2, 3)), [0.5, np.inf], "finite"),
    (np.zeros((2, 3)), [0.5, -0.1], "negative"),
])
def test_export_rejects_bad_palettes(colours, shares, message):
    for fmt in ("hex", "css", "json", "tokens"):
        with pytest.raises(ValueError, match=message):
            export(colours, shares, fmt)
    if shares is None:
        with pytest.raises(ValueError, match=message):
            to_ase(colours)
