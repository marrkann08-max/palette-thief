"""The Palette value class: making one, reading and writing every format, and using it."""
import json

import numpy as np
import pytest

from palette_thief import (
    InvalidImageError,
    InvalidOptionError,
    InvalidPaletteError,
    Palette,
    PaletteThiefError,
    UnreadableFileError,
    UnsupportedFormatError,
    load_image,
    palette,
    plan_transfer,
    save_image,
    transfer,
)
from palette_thief.wide import WideImage, from_display_p3, in_srgb

TEXT_FORMATS = [".palette.json", ".json", ".tokens.json", ".css", ".scss", ".gpl", ".svg", ".txt", ".hex", ".ase"]


@pytest.fixture(scope="module")
def sunset():
    return load_image("scene:sunset")


@pytest.fixture(scope="module")
def pal(sunset):
    return Palette.from_image(sunset, colours=5, name="sunset")


def _vivid_p3_picture():
    rng = np.random.default_rng(3)
    p3 = np.zeros((60, 90, 3))
    p3[:, :30] = [0.95, 0.1, 0.05]
    p3[:, 30:60] = [0.1, 0.9, 0.2]
    p3[:, 60:] = [0.5, 0.5, 0.55]
    return WideImage(from_display_p3(np.clip(p3 + rng.normal(0, 0.01, p3.shape), 0, 1)))


def test_from_image_is_palette(sunset, pal):
    colours, shares = palette(sunset, 5)
    assert np.array_equal(pal.colours, colours) and np.array_equal(pal.shares, shares)
    assert len(pal) == 5 and pal.space == "lab" and pal.gamut == "srgb" and pal.name == "sunset"
    prov = pal.provenance
    assert prov is not None and (prov.k, prov.seed, prov.method, prov.vivid) == (5, 0, "kmeans", 0.0)
    assert prov.source == "picture 320x480" and prov.library_version


@pytest.mark.parametrize("options", [{"colours": "auto"}, {"colours": 4, "vivid": 0.7, "seed": 3}, {"colours": 6, "space": "oklab"}])
def test_from_image_options_match_palette(sunset, options):
    p = Palette.from_image(sunset, **options)
    k = options.pop("colours")
    colours, shares = palette(sunset, k, **options)
    assert np.array_equal(p.colours, colours) and np.array_equal(p.shares, shares)


def test_from_image_reads_files_like_the_command_line(tmp_path, sunset):
    path = tmp_path / "sunset.png"
    save_image(sunset, path)
    p = Palette.from_image(path, colours=4)
    colours, _ = palette(load_image(path, max_side=1024, alpha=True), 4)
    assert np.array_equal(p.colours, colours) and p.provenance.source == str(path)
    both = Palette.from_image([path, sunset], colours=4)
    assert both.provenance.source.startswith("2 pictures")
    assert np.array_equal(both.colours, palette([load_image(path, max_side=1024, alpha=True), sunset], 4)[0])


def test_wide_palette(tmp_path):
    p = Palette.from_image(_vivid_p3_picture(), colours=3, gamut="p3")
    assert p.gamut == "p3" and isinstance(p.colours, WideImage) and (~in_srgb(p.colours)).sum() == 2
    for ext in (".palette.json", ".css", ".json", ".tokens.json"):
        q = Palette.from_file(p.save(tmp_path / f"wide{ext}"))
        assert q.gamut == "p3", ext
        assert np.allclose(np.asarray(q.colours), np.asarray(p.colours), atol=2e-3), ext
    assert Palette.from_file(tmp_path / "wide.palette.json") == p


def test_frozen(pal):
    with pytest.raises(AttributeError):
        pal.name = "other"   # type: ignore[misc]
    with pytest.raises(ValueError):
        pal.colours[0, 0] = 0.5
    with pytest.raises(ValueError):
        pal.shares[0] = 0.5


@pytest.mark.parametrize("ext", TEXT_FORMATS)
def test_save_and_read_back(tmp_path, pal, ext):
    path = pal.save(tmp_path / f"sunset{ext}")
    assert not list(tmp_path.glob("*.part")), "the write must be atomic (no temporary file left)"
    back = Palette.from_file(path)
    assert back.hex == pal.hex
    if ext not in (".txt", ".hex"):
        assert back.name == "sunset"
    if ext in (".json", ".tokens.json", ".svg"):
        assert np.allclose(back.shares, pal.shares, atol=1e-3)
    if ext == ".palette.json":
        assert back == pal and back.provenance == pal.provenance


def test_native_format_is_exact(pal):
    d = json.loads(json.dumps(pal.to_dict()))
    assert Palette.from_dict(d) == pal
    assert d["format"] == "palette-thief.palette" and d["version"] == 1 and d["hex"] == pal.hex


def test_export_matches_the_export_function(pal):
    from palette_thief import export, to_ase

    for fmt in ("hex", "css", "json", "tokens", "gpl", "svg", "scss", "tailwind"):
        assert pal.export(fmt) == export(pal.colours, pal.shares, fmt, "sunset")
    assert pal.export("ase") == to_ase(pal.colours, "sunset")
    assert pal.export("css", name="x").startswith(":root {\n  --x-1")
    with pytest.raises(UnsupportedFormatError):
        pal.export("pdf")
    with pytest.raises(UnsupportedFormatError):
        pal.save("x.pdf")


def test_tailwind_reads_back(tmp_path, pal):
    (tmp_path / "t.json").write_text(pal.export("tailwind"), encoding="utf-8")
    assert Palette.from_file(tmp_path / "t.json").hex == pal.hex


def test_from_hex():
    p = Palette.from_hex(["#ff0000", "00ff00", "#00f"], shares=[1, 2, 1])
    assert p.hex == ["#ff0000", "#00ff00", "#0000ff"] and list(p.shares) == [1, 2, 1]
    assert list(p)[0] == (1.0, 0.0, 0.0)
    assert np.allclose(Palette.from_hex(["#123456"]).shares, [1])
    for bad in (["#12345"], ["red"], [], [12]):
        with pytest.raises(InvalidPaletteError):
            Palette.from_hex(bad)


def test_with_shares_and_sorting(pal):
    even = pal.with_shares(None)
    assert np.allclose(even.shares, 0.2) and even.hex == pal.hex and pal.shares[0] != 0.2
    with pytest.raises(InvalidPaletteError):
        pal.with_shares([1, 2])
    with pytest.raises(InvalidPaletteError):
        pal.with_shares([-1, 1, 1, 1, 1])
    light = pal.sorted_by("lightness")
    from palette_thief import rgb_to_lab

    assert np.all(np.diff(rgb_to_lab(light.colours)[:, 0]) >= 0)
    assert pal.sorted_by("lightness", reverse=True).hex == light.hex[::-1]
    assert pal.sorted_by("share").hex == pal.hex   # already most common first
    hues = Palette.from_hex(["#0000ff", "#808080", "#ff0000", "#00ff00"]).sorted_by("hue")
    assert hues.hex == ["#ff0000", "#00ff00", "#0000ff", "#808080"]   # round the circle from red, greys last
    with pytest.raises(InvalidOptionError):
        pal.sorted_by("name")


def test_transfer_and_plan_wrap_the_core(sunset, pal):
    target = load_image("scene:forest") if "forest" in _scenes() else sunset[::-1]
    assert np.array_equal(pal.transfer(target, strength=0.7), transfer(target, pal.colours, source_shares=pal.shares, strength=0.7))
    plan = pal.plan(target, lightness=0.3)
    ref = plan_transfer(target, pal.colours, source_shares=pal.shares, lightness=0.3)
    assert np.array_equal(plan.apply(target), ref.apply(target))
    assert plan.options["lightness"] == 0.3
    with pytest.raises(InvalidOptionError):
        pal.transfer(target, source_shares=[1, 1, 1, 1, 1])
    with pytest.raises(InvalidOptionError):
        pal.transfer(target, strength=3)


def _scenes():
    from palette_thief.scenes import SCENES

    return SCENES


def test_structured_errors(tmp_path):
    with pytest.raises(UnreadableFileError) as e:
        Palette.from_image(tmp_path / "missing.png")
    assert isinstance(e.value, OSError) and isinstance(e.value, PaletteThiefError)
    (tmp_path / "junk.png").write_bytes(b"not a picture")
    with pytest.raises(UnreadableFileError):
        Palette.from_image(tmp_path / "junk.png")
    with pytest.raises(InvalidImageError) as e2:
        Palette.from_image(np.full((4, 4, 3), 2.0))
    assert isinstance(e2.value, ValueError)
    with pytest.raises(InvalidImageError):
        Palette.from_image([])
    for bad in ({"colours": 0}, {"colours": "many"}, {"space": "hsv"}, {"gamut": "rec2020"}, {"vivid": 2}, {"method": "nope"}):
        with pytest.raises(InvalidOptionError):
            Palette.from_image(np.zeros((4, 4, 3)), **bad)
    with pytest.raises(InvalidPaletteError):
        Palette(np.array([[2.0, 0, 0]]))
    with pytest.raises(InvalidPaletteError):
        Palette(np.zeros((2, 3)), shares=[0, 0])
    with pytest.raises(UnreadableFileError):
        Palette.from_file(tmp_path / "missing.css")
    (tmp_path / "x.css").write_text("body { color: red; }", encoding="utf-8")
    with pytest.raises(UnsupportedFormatError):
        Palette.from_file(tmp_path / "x.css")
    (tmp_path / "new.palette.json").write_text(json.dumps({"format": "palette-thief.palette", "version": 99, "colours": [[0, 0, 0]]}))
    with pytest.raises(UnsupportedFormatError, match="newer"):
        Palette.from_file(tmp_path / "new.palette.json")


def test_errors_keep_old_except_clauses_working():
    """Code written before the library had its own exceptions catches them as before."""
    try:
        Palette.from_hex(["nope"])
    except ValueError:
        pass
    try:
        Palette.from_file("does/not/exist.json")
    except OSError:
        pass
