"""The JSON Schemas shipped in palette_thief/schemas/ describe what the library writes, and the command line's defaults."""
import json

import numpy as np
import pytest

from palette_thief import InvalidOptionError, Palette, fit_plan, palette, plan_to_dict, plan_transfer, schemas
from palette_thief.scenes import SCENES
from palette_thief.wide import WideImage, from_display_p3

jsonschema = pytest.importorskip("jsonschema")

SCHEMAS = schemas.path("plan").parent


def _schema(name):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)


def _valid(name, doc):
    errors = [f"{list(e.absolute_path)}: {e.message}" for e in _schema(name).iter_errors(json.loads(json.dumps(doc)))]
    assert not errors, "\n".join(errors)


def _invalid(name, doc):
    assert not _schema(name).is_valid(json.loads(json.dumps(doc)))


@pytest.mark.parametrize("name", ["palette", "plan", "settings"])
def test_schemas_are_draft_2020_12(name):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    jsonschema.Draft202012Validator.check_schema(schema)


def _wide_picture():
    p3 = np.zeros((20, 30, 3))
    p3[:, :10], p3[:, 10:20], p3[:, 20:] = [0.95, 0.1, 0.05], [0.1, 0.9, 0.2], [0.5, 0.5, 0.55]
    return WideImage(from_display_p3(p3))


def test_palettes_match_the_schema():
    img = SCENES["sunset"]()
    _valid("palette", Palette.from_image(img).to_dict())
    _valid("palette", Palette.from_image(img, colours="auto", space="oklab", vivid=0.5).to_dict())
    _valid("palette", Palette.from_hex(["#fff", "#000"]).to_dict())
    wide = Palette.from_image(_wide_picture(), colours=3, gamut="p3").to_dict()
    assert min(min(c) for c in wide["colours"]) < 0 or max(max(c) for c in wide["colours"]) > 1
    _valid("palette", wide)


def test_palette_schema_refuses_what_from_dict_refuses():
    good = Palette.from_hex(["#ff0000"]).to_dict()
    for edit in (lambda d: d.update(version=2), lambda d: d.update(colours=[]), lambda d: d.update(colours=[[1.5, 0, 0]]),
                 lambda d: d.update(format="x"), lambda d: d.update(shares=[-1]), lambda d: d.update(extra=1)):
        d = json.loads(json.dumps(good))
        edit(d)
        _invalid("palette", d)


@pytest.mark.parametrize("options", [{}, {"spatial": 1.0}, {"match": "rank", "strength": 0.4}])
def test_plans_match_the_schema(options):
    c, sh = palette(SCENES["neon"](), 5)
    target = SCENES["sunset"]()
    _valid("plan", plan_to_dict(plan_transfer(target, c, source_shares=sh, **options)))
    _valid("plan", fit_plan(target, c, source_shares=sh, **options).to_dict())
    _valid("plan", Palette(c, sh).plan(target, **options).to_dict())


def test_plan_schema_checks_the_centres_width():
    c, sh = palette(SCENES["neon"](), 3)
    d = plan_to_dict(plan_transfer(SCENES["sunset"](), c, source_shares=sh))
    d["spatial"] = 1.0   # a spatial plan's centres carry a place too
    _invalid("plan", d)
    d["version"] = 2
    _invalid("plan", d)


def test_settings_match_the_schema():
    c, sh = palette(SCENES["neon"](), 4)
    for kwargs in ({}, {"smooth": False, "gamut": "clip"}):
        _valid("settings", fit_plan(SCENES["sunset"](), c, source_shares=sh, match="sinkhorn").settings(**kwargs))
    _valid("settings", {"palette": ["#e4572e", "#29335c"], "colours": "auto", "strength": 0.8, "smooth": True})
    for bad in ({"strength": 2}, {"match": 3}, {"gamut": "rec2020"}, {"colours": 0}, {"shares": [1]}, {"smoth": True},
                {"palette": ["red"]}):
        _invalid("settings", bad)


def test_settings_defaults_are_the_command_lines():
    from palette_thief.cli import build_parser

    props = json.loads((SCHEMAS / "settings.schema.json").read_text(encoding="utf-8"))["properties"]
    args = build_parser().parse_args(["transfer", "scene:neon", "scene:sunset"])
    assert props["colours"]["default"] == args.colours
    for key in ("seed", "vivid", "match", "strength", "lightness", "spatial", "gamut"):
        assert props[key]["default"] == getattr(args, key), key
    assert props["smooth"]["default"] is (not args.no_smooth)
    assert set(props["gamut"]["enum"]) >= set(next(a for a in build_parser()._subparsers._group_actions[0].choices["transfer"]._actions
                                                   if a.dest == "gamut").choices)


def test_schemas_ship_with_the_package():
    for name in schemas.NAMES:
        assert schemas.path(name).is_file()
        assert schemas.load(name)["$id"].endswith(f"/{name}.schema.json")
    with pytest.raises(InvalidOptionError, match="unknown schema"):
        schemas.path("nope")
