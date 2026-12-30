"""Fuzzing the palette and transfer-plan readers: random bytes, mutated real files and structurally random JSON.

The contract for every input, however hostile: it loads, or it raises a ``PaletteThiefError`` (whose kinds are also
``ValueError`` or ``OSError``), and it does so quickly and in memory proportional to its size. Never another
exception type from deep inside a parser, never a hang, never an allocation a header merely claims.

Readers covered: ``Palette.from_file`` in every format it reads (``.palette.json``, json, tokens, tailwind, css,
scss, gpl, svg, hex lists and ASE), ``Palette.from_dict``, ``load_plan`` and ``plan_from_dict``.

A small number of examples runs on every push; ``HYPOTHESIS_PROFILE=fuzz`` runs thousands.
"""
from __future__ import annotations

import json
import os
import struct
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from palette_thief import Palette, PaletteThiefError, WideImage, load_plan, plan_from_dict  # noqa: E402
from palette_thief.api import _parse_palette  # noqa: E402
from palette_thief.core import TransferPlan  # noqa: E402
from palette_thief.plans import plan_to_dict  # noqa: E402

_FUZZ = os.environ.get("HYPOTHESIS_PROFILE") == "fuzz"
EXAMPLES = 3000 if _FUZZ else 150
FUZZ = settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=list(HealthCheck))
SECONDS = 2.0          # no single input may take longer than this to load or refuse (generous, for slow CI machines)
MEMORY = 20 << 20      # nor make the reader allocate more than this (tracemalloc), for inputs of at most a few hundred KB


def _palettes() -> list[Palette]:
    srgb = Palette(np.array([[0.894, 0.341, 0.180], [0.1, 0.6, 0.9], [1.0, 1.0, 1.0]]), [0.5, 0.3, 0.2], name="brand")
    wide = Palette(WideImage(np.array([[1.08, -0.05, 0.1], [0.2, 0.8, 0.3]])), [0.6, 0.4], name="vivid", gamut="p3")
    return [srgb, wide]


def _seed_files() -> dict[str, bytes]:
    """A real file in every format the reader takes, from the library's own writers."""
    out = {}
    for p in _palettes():
        out[f"{p.name}.palette.json"] = json.dumps(p.to_dict()).encode()
        for fmt in ("json", "tokens", "tailwind", "css", "scss", "gpl", "svg", "hex", "ase"):
            data = p.export(fmt)
            out[f"{p.name}.{fmt}"] = data if isinstance(data, bytes) else data.encode()
    return out


SEEDS = _seed_files()
PLAN = plan_to_dict(TransferPlan(np.array([[50.0, 10, -5], [70, -20, 30]]), np.array([[1.0, 2, 3], [-1, 0, 0.5]])),
                    options={"k": 2, "seed": 0}, palette={"colours": [[0.1, 0.2, 0.3], [0.9, 0.8, 0.7]], "shares": [0.4, 0.6]})
SPATIAL_PLAN = {**PLAN, "spatial": 0.5, "centres": [[50.0, 10, -5, 0.2, 0.3], [70, -20, 30, 0.8, 0.9]]}


def _bounded(fn):
    """Run ``fn``: return its result, or the ``PaletteThiefError`` it raised; fail on any other exception, on taking
    longer than ``SECONDS`` or on allocating more than ``MEMORY``."""
    tracemalloc.start()
    start = time.perf_counter()
    try:
        outcome = fn()
    except PaletteThiefError as e:
        outcome = e
    finally:
        elapsed = time.perf_counter() - start
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    assert elapsed < SECONDS, f"took {elapsed:.1f} s"
    assert peak < MEMORY, f"allocated {peak >> 20} MB"
    return outcome


def _loaded_is_valid(p):
    if isinstance(p, Palette):
        colours = np.asarray(p.colours)
        assert colours.ndim == 2 and colours.shape[1] == 3 and len(colours) >= 1
        assert np.isfinite(colours).all() and np.isfinite(p.shares).all() and p.shares.sum() > 0


# ---------- strategies ----------

@st.composite
def mutated(draw, seeds: dict[str, bytes]):
    """A seed file with a few bytes flipped, inserted, deleted, duplicated, or a 4-byte field set to an extreme."""
    name = draw(st.sampled_from(sorted(seeds)))
    data = bytearray(seeds[name])
    for _ in range(draw(st.integers(1, 6))):
        if not data:
            break
        op = draw(st.sampled_from(["flip", "set", "insert", "delete", "truncate", "repeat", "int32"]))
        i = draw(st.integers(0, len(data) - 1))
        if op == "flip":
            data[i] ^= 1 << draw(st.integers(0, 7))
        elif op == "set":
            data[i] = draw(st.sampled_from([0, 0x7F, 0x80, 0xFF, ord("{"), ord("["), ord('"'), ord("#"), ord("\n"), ord(";")]))
        elif op == "insert":
            data[i:i] = draw(st.binary(min_size=1, max_size=16))
        elif op == "delete":
            del data[i:i + draw(st.integers(1, 16))]
        elif op == "truncate":
            del data[i:]
        elif op == "repeat":
            j = min(len(data), i + draw(st.integers(1, 32)))
            data[i:i] = data[i:j] * draw(st.integers(2, 50))
        elif i + 4 <= len(data):
            data[i:i + 4] = struct.pack(">I", draw(st.sampled_from([0, 1, 0x7FFFFFFF, 0xFFFFFFFF, 0xFFFF, 0x10000])))
    return name, bytes(data)


JSON_SCALARS = (st.none() | st.booleans() | st.integers() | st.integers(min_value=10**300, max_value=10**400)
                | st.floats(allow_nan=False, allow_infinity=False) | st.text(max_size=12)
                | st.sampled_from(["#e4572e", "#fff", "srgb", "display-p3", "color", "palette-thief.palette",
                                   "palette-thief.plan", "1", "²", "12.5% of the picture", "..% of the picture"]))
JSON = st.recursive(JSON_SCALARS, lambda inner: st.lists(inner, max_size=5) | st.dictionaries(st.text(max_size=8), inner, max_size=5),
                    max_leaves=30)
NUMBER = (st.integers(-5, 300) | st.floats(-1e6, 1e6, allow_nan=False) | st.just(10**400) | st.booleans() | st.none()
          | st.text(max_size=3))
ROW = st.lists(NUMBER, min_size=0, max_size=6) | JSON


@st.composite
def palette_dicts(draw):
    """Shaped like palette-thief's own palette file, with any field broken."""
    d = {"format": draw(st.sampled_from(["palette-thief.palette", "palette-thief.palette", "other"]) | JSON),
         "version": draw(st.sampled_from([1, 1, 2, 0, -1, True, 1.0, 10**400]) | JSON),
         "colours": draw(st.lists(ROW, max_size=5) | JSON),
         "shares": draw(st.none() | st.lists(NUMBER, max_size=5) | JSON),
         "name": draw(st.text(max_size=8) | JSON),
         "space": draw(st.sampled_from(["lab", "oklab", "rgb", "xyz"]) | JSON),
         "gamut": draw(st.sampled_from(["srgb", "p3", "cmyk"]) | JSON),
         "provenance": draw(st.none() | JSON)}
    drop = draw(st.lists(st.sampled_from(sorted(d)), max_size=3))
    return {k: v for k, v in d.items() if k not in drop}


@st.composite
def other_palette_json(draw):
    """Shaped like the json, tokens and tailwind exports, with any value broken."""
    kind = draw(st.sampled_from(["json", "tokens", "tailwind"]))
    if kind == "json":
        rows = draw(st.lists(st.fixed_dictionaries({}, optional={"hex": JSON_SCALARS, "share": NUMBER, "display_p3": ROW}),
                             max_size=4))
        return {"name": draw(JSON_SCALARS), "colours": rows}
    keys = st.sampled_from(["1", "2", "10", "²", "a", "$type", "1" * 30, "007"]) | st.text(max_size=5)
    if kind == "tailwind":
        return {draw(st.text(max_size=5)): draw(st.dictionaries(keys, JSON_SCALARS, max_size=4))}
    value = (JSON_SCALARS | st.fixed_dictionaries({}, optional={"colorSpace": st.sampled_from(["srgb", "display-p3", "lab"]) | JSON,
                                                                 "components": ROW, "hex": JSON_SCALARS}))
    token = st.fixed_dictionaries({}, optional={"$value": value, "$description": JSON_SCALARS})
    group = draw(st.dictionaries(keys, token | JSON, max_size=4))
    group["$type"] = draw(st.sampled_from(["color", "color", "dimension"]) | JSON)
    return {draw(st.text(max_size=5)): group}


@st.composite
def plan_dicts(draw):
    """Shaped like a saved transfer plan, with any field broken."""
    d = dict(draw(st.sampled_from([PLAN, SPATIAL_PLAN])))
    for key in draw(st.lists(st.sampled_from(sorted(d)), min_size=1, max_size=4)):
        d[key] = draw({
            "format": st.sampled_from(["palette-thief.plan", "x"]) | JSON,
            "version": st.sampled_from([1, 2, 0, True, 1.5, 10**400]) | JSON,
            "spatial": NUMBER | st.floats() | JSON,
            "centres": st.lists(ROW, max_size=4) | JSON,
            "shifts": st.lists(ROW, max_size=4) | JSON,
            "options": st.none() | JSON,
            "palette": st.none() | st.fixed_dictionaries({}, optional={"colours": st.lists(ROW, max_size=4) | JSON,
                                                                        "shares": st.lists(NUMBER, max_size=4) | JSON}) | JSON,
            "library_version": JSON,
        }.get(key, JSON))
    for key in draw(st.lists(st.sampled_from(sorted(d)), max_size=2)):
        d.pop(key, None)
    return d


# ---------- palettes ----------

def test_the_seed_files_load():
    for name, data in SEEDS.items():
        p = _parse_palette(data)
        _loaded_is_valid(p)
        assert len(p) == (3 if name.startswith("brand") else 2), name


@FUZZ
@given(st.binary(max_size=2048))
def test_random_bytes_as_a_palette(data):
    _loaded_is_valid(_bounded(lambda: _parse_palette(data)))


@FUZZ
@given(st.sampled_from([b"ASEF", b"{", b"GIMP Palette\n", b"<svg", b"<?xml", b"--p-1: ", b"$p-1: ", b"#"]), st.binary(max_size=512))
def test_random_bytes_after_a_format_signature(head, tail):
    _loaded_is_valid(_bounded(lambda: _parse_palette(head + tail)))


@FUZZ
@given(st.sampled_from(["GIMP Palette\n", "--p-1: #fff;\n", "$p-1: #fff;\n", "<svg>", "#fff\n", ""]),
       st.text(alphabet=st.characters(codec="utf-8"), max_size=400))
def test_random_text_in_each_text_format(head, tail):
    _loaded_is_valid(_bounded(lambda: _parse_palette((head + tail).encode("utf-8", "surrogatepass"))))


@FUZZ
@given(mutated(SEEDS))
def test_mutated_palette_files(tmp_path_factory, case):
    name, data = case
    path = tmp_path_factory.mktemp("palette") / name
    path.write_bytes(data)
    _loaded_is_valid(_bounded(lambda: Palette.from_file(path)))


@FUZZ
@given(palette_dicts())
def test_structurally_random_palette_dicts(d):
    _loaded_is_valid(_bounded(lambda: Palette.from_dict(d)))
    _loaded_is_valid(_bounded(lambda: _parse_palette(json.dumps(d).encode())))


@FUZZ
@given(other_palette_json() | JSON)
def test_structurally_random_json_palettes(doc):
    _loaded_is_valid(_bounded(lambda: _parse_palette(json.dumps(doc).encode())))


# ---------- plans ----------

def test_the_seed_plans_load():
    assert plan_from_dict(PLAN).centres.shape == (2, 3)
    assert plan_from_dict(SPATIAL_PLAN).centres.shape == (2, 5)


@FUZZ
@given(plan_dicts())
def test_structurally_random_plan_dicts(d):
    out = _bounded(lambda: plan_from_dict(d))
    if not isinstance(out, PaletteThiefError):
        assert np.isfinite(out.centres).all() and np.isfinite(out.shifts).all()
        assert len(out.centres) == len(out.shifts) >= 1


@FUZZ
@given(JSON)
def test_any_json_as_a_plan(doc):
    _bounded(lambda: plan_from_dict(doc))


PLAN_SEEDS = {"plain.plan.json": json.dumps(PLAN, indent=1).encode(), "spatial.plan.json": json.dumps(SPATIAL_PLAN).encode()}


@FUZZ
@given(mutated(PLAN_SEEDS) | st.tuples(st.just("random.plan.json"), st.binary(max_size=1024)))
def test_mutated_plan_files(tmp_path_factory, case):
    name, data = case
    path = tmp_path_factory.mktemp("plan") / name
    path.write_bytes(data)
    _bounded(lambda: load_plan(path))


# ---------- hostile cases found by fuzzing or review, kept as regressions ----------

def _palette_doc(**fields) -> bytes:
    return json.dumps({"format": "palette-thief.palette", "version": 1, "colours": [[1, 0, 0]], **fields}).encode()


@pytest.mark.parametrize("data", [
    pytest.param(_palette_doc(colours=[[1, 0], [0, 0, 0]]), id="ragged colours"),
    pytest.param(_palette_doc(colours=[[10**400, 0, 0]]), id="integer too large for a float"),
    pytest.param(_palette_doc(shares=[10**400]), id="share too large for a float"),
    pytest.param(json.dumps({"p": {"1" * 5000: "#ffffff"}}).encode(), id="tailwind key of 5000 digits"),
    pytest.param(json.dumps({"p": {"$type": "color", "\u00b2": {"$value": "#fff"}}}).encode(), id="token key that isdigit but not int"),
    pytest.param(json.dumps({"colours": [{"display_p3": [1, "x", 0]}]}).encode(), id="json p3 not numbers"),
    pytest.param(json.dumps({"colours": [{"display_p3": [1]}, {"display_p3": [1, 2, 3]}]}).encode(), id="json p3 ragged"),
    pytest.param(json.dumps({"p": {"$type": "color", "1": {"$value": {"colorSpace": "display-p3", "components": "x"}}}}).encode(),
                 id="token p3 not a list"),
    pytest.param(json.dumps({"p": {"$type": "color", "1": {"$value": "#fff", "$description": "..% of the picture"}}}).encode(),
                 id="token share that is not a number"),
    pytest.param(b'<svg><rect fill="#ffffff" width=".."/></svg>', id="svg width that is not a number"),
    pytest.param(b"--p-" + b"1" * 5000 + b": #fff;", id="css index of 5000 digits"),
    pytest.param(b"--p-1: #fff;\n@media (color-gamut: p3) { :root {\n--p-1: color(display-p3 e e e);\n} }", id="css p3 not numbers"),
    pytest.param(b"ASEF\0\1\0\0\xff\xff\xff\xff" + b"\0" * 6000, id="ase claiming 4 billion blocks"),
    pytest.param(b"ASEF\0\1\0\0\0\0\0\1\0\1\xff\xff\xff\xff\0\1", id="ase block claiming 4 GB"),
    pytest.param(b"[" * 100_000, id="json nested 100,000 deep"),
    pytest.param(b"{" + b'"a":[' * 100_000, id="json object nested 100,000 deep"),
])
def test_hostile_palettes_are_refused_cleanly(data):
    out = _bounded(lambda: _parse_palette(data))
    _loaded_is_valid(out)


@pytest.mark.parametrize("text", [
    "--p-1: #fff;\n" + " \n" * 200_000 + "z",                # \s* at each line start once spanned every blank line after it
    " \n" * 200_000 + "z",
    "--p-1: #fff;\n" + "--p-2:\n" * 100_000,                  # a value with no ";" once ran to the end of the file each time
    "$p-1: #fff;\n" + "\t\n" * 200_000 + "$",
])
def test_custom_property_parsing_is_linear(text):
    start = time.perf_counter()
    try:
        _parse_palette(text.encode())
    except PaletteThiefError:
        pass
    assert time.perf_counter() - start < SECONDS


@pytest.mark.parametrize("d", [
    pytest.param({**PLAN, "centres": [[10**400, 0, 0], [0, 0, 0]]}, id="centre too large for a float"),
    pytest.param({**PLAN, "palette": {"colours": [[10**400, 0, 0]]}}, id="palette colour too large for a float"),
    pytest.param({**PLAN, "palette": {"colours": [[0.1, 0.2, 0.3]], "shares": [10**400]}}, id="palette share too large"),
    pytest.param({**PLAN, "spatial": 10**400}, id="spatial too large"),
    pytest.param({**PLAN, "version": 10**400}, id="version too large"),
])
def test_hostile_plans_are_refused_cleanly(d):
    assert isinstance(_bounded(lambda: plan_from_dict(d)), PaletteThiefError)


@pytest.mark.parametrize("data", [b"[" * 100_000, b'{"centres": ' + b"[" * 100_000, b"\xff\xfe", b"", b"null", b"NaN"])
def test_hostile_plan_files_are_refused_cleanly(tmp_path, data):
    path = tmp_path / "x.plan.json"
    path.write_bytes(data)
    assert isinstance(_bounded(lambda: load_plan(path)), PaletteThiefError)


def test_a_big_plan_costs_memory_in_proportion_to_its_size(tmp_path):
    """A plan's arrays are written out in full, so a large plan is a large file: reading one allocates a small multiple
    of its size, never what a field merely claims. Checked at the most clusters a plan may hold."""
    from palette_thief.plans import MAX_PLAN_CLUSTERS
    rows = MAX_PLAN_CLUSTERS
    d = {**PLAN, "centres": [[50.0, 1.5, -2.25]] * rows, "shifts": [[0.5, 0.25, 1.0]] * rows, "palette": None}
    path = tmp_path / "big.plan.json"
    path.write_text(json.dumps(d))
    size = path.stat().st_size
    tracemalloc.start()
    try:
        plan = load_plan(path)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert plan.centres.shape == (rows, 3)
    assert peak < 40 * size, f"{peak >> 20} MB for a {size >> 10} KB file"


def test_from_file_names_the_file_in_its_error(tmp_path):
    path = Path(tmp_path) / "bad.palette.json"
    path.write_bytes(_palette_doc(colours=[[1, 0], [0, 0, 0]]))
    with pytest.raises(PaletteThiefError, match="bad.palette.json"):
        Palette.from_file(path)


@pytest.mark.parametrize("field", [{"space": []}, {"space": {}}, {"gamut": []}, {"gamut": {}}])
def test_palette_from_dict_refuses_an_unhashable_space_or_gamut(field):
    d = {"format": "palette-thief.palette", "version": 1, "colours": [[1.0, 0.0, 0.0]], **field}
    with pytest.raises(PaletteThiefError):
        Palette.from_dict(d)
