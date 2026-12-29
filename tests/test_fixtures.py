"""The package must still give the answers recorded in tests/fixtures/parity.json (the JavaScript port is checked
against the same file by js/parity.mjs). Rewrite the file with tools/make_fixtures.py after an intended change."""
import json
from pathlib import Path

import numpy as np
import pytest

from palette_thief import colour_mask, contrast_ratio, export, harmonies, palette, posterise, readable, to_ase, transfer
from palette_thief.core import _box, ciede2000, lab_to_rgb, rgb_to_lab, transport_plan

FIX = json.loads((Path(__file__).parent / "fixtures" / "parity.json").read_text(encoding="utf-8"))
E, P = FIX["exact"], FIX["perceptual"]
A = np.asarray


def close(got, want, tol):
    np.testing.assert_allclose(A(got, dtype=float), A(want, dtype=float), atol=tol, rtol=0)


def test_conversions():
    close(rgb_to_lab(A(E["rgbToLab"]["rgb"])), E["rgbToLab"]["lab"], E["rgbToLab"]["tol"])
    lab = A(E["labToRgb"]["lab"])
    close(lab_to_rgb(lab), E["labToRgb"]["clip"], E["labToRgb"]["tol"])
    close(lab_to_rgb(lab, gamut="map"), E["labToRgb"]["map"], E["labToRgb"]["tol"])


def test_design():
    c = E["contrast"]
    for (a, b), ratio, fix in zip(c["pairs"], c["ratio"], c["readableAA"]):
        assert float(contrast_ratio(a, b)) == pytest.approx(ratio, abs=c["tol"])
        close(readable(a, b, 4.5), fix, c["tol"])
    for colour, want in zip(E["harmonies"]["colours"], E["harmonies"]["out"]):
        got = harmonies(colour)
        assert set(got) == set(want)
        for name in want:
            close(got[name], want[name], E["harmonies"]["tol"])


def test_transport_plans():
    for case in E["transportPlan"]["cases"]:
        close(transport_plan(case["a"], case["b"], A(case["cost"])), case["plan"], E["transportPlan"]["tol"])
    for case in E["sinkhorn"]["cases"]:
        close(transport_plan(case["a"], case["b"], A(case["cost"]), method="sinkhorn", reg=case["reg"]), case["plan"], E["sinkhorn"]["tol"])


def test_box_mean_and_posterise():
    close(_box(A(E["boxMean"]["a"]), E["boxMean"]["r"]), E["boxMean"]["out"], E["boxMean"]["tol"])
    p = E["posterise"]
    colours = A(p["colours"])
    close(posterise(A(p["image8"]) / 255, colours), colours[A(p["index"])], p["tol"])


def test_exact_palettes_and_transfers():
    fp = E["fewPalette"]
    colours, shares = palette(A(fp["rgba"]), fp["k"])
    close(colours, fp["colours"], fp["tol"])
    close(shares, fp["shares"], fp["tol"])
    ft = E["fewTransfer"]
    for case in ft["cases"]:
        out = transfer(A(ft["rgba"]), A(ft["colours"]), source_shares=ft["shares"], match=case["match"], lightness=case["lightness"],
                       smooth=False)
        close(out[..., :3], case["out"], ft["tol"])
    mt = E["maskedTransfer"]
    out = transfer(A(mt["rgba"]), A(mt["colours"]), source_shares=mt["shares"], smooth=False, mask=A(mt["mask"]))
    close(out[..., :3], mt["out"], mt["tol"])
    cm = E["colourMask"]
    close(colour_mask(A(cm["rgb"]).reshape(-1, 1, 3), cm["colour"], cm["tolerance"], cm["softness"]).reshape(-1), cm["out"], cm["tol"])


def test_exports():
    ex = E["exports"]
    for fmt, text in ex["out"].items():
        assert export(A(ex["colours"]), A(ex["shares"]), fmt, name=ex["name"]) == text, fmt
    assert to_ase(E["ase"]["colours"], E["ase"]["name"]).hex() == E["ase"]["hex"]


def test_perceptual():
    pal = P["palette"]
    got, _ = palette(A(pal["image8"]) / 255, pal["k"])
    d = ciede2000(rgb_to_lab(got)[:, None], rgb_to_lab(A(pal["colours"]))[None])
    assert d.min(1).max() < pal["maxDeltaE"]
    tr = P["transfer"]
    img = A(tr["image8"]) / 255
    for case in tr["cases"]:
        out = transfer(img, A(tr["colours"]), **case["options"])
        assert ciede2000(rgb_to_lab(out), rgb_to_lab(A(case["out8"]) / 255)).mean() < tr["maxDeltaE"]
