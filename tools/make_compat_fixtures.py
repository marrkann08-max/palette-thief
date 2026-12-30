"""Write the saved-file compatibility fixtures in tests/fixtures/compat/ (see its README.md).

These files stand for what users have on disk: palettes, transfer plans and app settings saved by released
versions. They are written ONCE per format version and never rewritten; tests/test_compat.py checks that the
current code still reads every one of them and gets the recorded answer. The script refuses to overwrite a file.

    # palette exports as palette-thief 0.1.0 wrote them (its source on PYTHONPATH):
    git archive v0.1.0 src | tar -x -C /some/dir
    PYTHONPATH=/some/dir/src python tools/make_compat_fixtures.py palettes palette-0.1.0
    # with the current source on PYTHONPATH:
    python tools/make_compat_fixtures.py palettes palette-0.2.0   # every format this version writes
    python tools/make_compat_fixtures.py plans plan-v1            # transfer plans, format version 1
    python tools/make_compat_fixtures.py expected palette-0.1.0   # what the current code reads from a folder
    node js/test/compat.mjs --write settings-v1                   # the browser app's settings, format version 1

A new format version (or a new release that writes palettes differently) gets a NEW folder; old folders stay.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
COMPAT = ROOT / "tests" / "fixtures" / "compat"

# The palette every palette fixture holds: awkward values on purpose (exact 0 and 1, 0.5 = 127.5/255, which
# rounds half to even, a value a hair under a rounding edge, a near grey) and unequal shares.
COLOURS = [[0.894, 0.341, 0.180], [0.5, 0.5, 0.5], [0.0, 0.2, 1.0], [0.998039, 0.86, 0.0196], [0.12, 0.125, 0.13]]
SHARES = [0.4, 0.25, 0.2, 0.1, 0.05]
NAME = "compat"
# A palette with colours beyond sRGB (extended sRGB), as Palette.from_image(..., gamut="p3") makes them.
WIDE = [[1.093, -0.2263, -0.1502], [-0.5, 1.02, 0.12], [0.3, 0.4, 0.5]]
WIDE_SHARES = [0.5, 0.3, 0.2]

# Files per format, named so Palette.save picks the format from the extension where it can.
FILES = {"hex": "palette.txt", "json": "palette.json", "css": "palette.css", "scss": "palette.scss",
         "tailwind": "palette.tailwind.json", "gpl": "palette.gpl", "svg": "palette.svg",
         "tokens": "palette.tokens.json", "palette": "palette.palette.json", "ase": "palette.ase"}


def _write(path: Path, data: bytes | str) -> None:
    if path.exists():
        raise SystemExit(f"{path.relative_to(ROOT)} exists: compatibility fixtures are never rewritten (see README.md)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    print("wrote", path.relative_to(ROOT))


def _fresh(folder: Path) -> None:
    if folder.exists() and any(folder.iterdir()):
        raise SystemExit(f"{folder.relative_to(ROOT)} exists: compatibility fixtures are never rewritten (see README.md)")


def picture() -> np.ndarray:
    """The fixed picture plans are fitted to and applied to: 20 x 24 RGBA, smooth bands, noise and varied alpha."""
    path = COMPAT / "picture.npy"
    if path.exists():
        return np.load(path)
    rng = np.random.default_rng(20261229)
    y, x = np.mgrid[0:20, 0:24] / np.array([19.0, 23.0])[:, None, None]
    img = np.empty((20, 24, 4))
    img[..., 0] = 0.8 * x + 0.1
    img[..., 1] = 0.6 * y * (1 - x) + 0.2
    img[..., 2] = np.where(x + y > 1, 0.85, 0.25)
    img[..., :3] += rng.normal(0, 0.03, (20, 24, 3))
    img[..., 3] = np.where((x < 0.2) & (y < 0.25), 0.0, 1.0)
    img[15:, 18:, 3] = 0.5
    img = np.clip(img, 0, 1)
    np.save(path, img)
    print("wrote", path.relative_to(ROOT))
    return img


def palettes(folder: str) -> None:
    import palette_thief

    out = COMPAT / folder
    _fresh(out)
    out.mkdir(parents=True, exist_ok=True)
    if hasattr(palette_thief, "Palette"):   # this version's Palette.save, every format
        from palette_thief import Palette, WideImage

        pal = Palette(np.array(COLOURS), SHARES, name=NAME)
        for fmt, name in FILES.items():
            pal.save(out / name, fmt=fmt)
        wide = Palette(WideImage(np.array(WIDE)), WIDE_SHARES, name="wide", gamut="p3")
        for fmt in ("json", "css", "tokens", "palette"):
            wide.save(out / ("wide-" + FILES[fmt]), fmt=fmt)
    else:   # 0.1.0: only export(), and only the text formats it had
        from palette_thief import FORMATS, export

        for fmt in FORMATS:
            _write(out / FILES[fmt], export(np.array(COLOURS), np.array(SHARES), fmt, name=NAME))
    _write(out / "made-by.json", json.dumps({"library_version": _version(), "colours": COLOURS, "shares": SHARES, "name": NAME,
                                             "wide": WIDE, "wide_shares": WIDE_SHARES}, indent=1) + "\n")


def _version() -> str:
    """The version of the source on PYTHONPATH (the installed metadata can be stale in a development venv)."""
    import palette_thief

    src = Path(palette_thief.__file__).resolve().parents[2] / "pyproject.toml"
    if src.exists():
        for line in src.read_text(encoding="utf-8").splitlines():
            if line.startswith("version"):
                return line.split("=")[1].strip().strip('"')
    return getattr(palette_thief, "__version__", "?")


def expected(folder: str) -> None:
    """What the current code reads from each palette file of ``folder``, after checking it against the palette
    that was written (hex codes exactly, shares to the format's precision)."""
    from palette_thief import Palette

    out = COMPAT / folder
    made = json.loads((out / "made-by.json").read_text(encoding="utf-8"))
    want_hex = ["#" + "".join(f"{round(v * 255):02x}" for v in c) for c in made["colours"]]
    rows = {}
    for path in sorted(out.iterdir()):
        if path.name in ("made-by.json", "expected.json"):
            continue
        p = Palette.from_file(path)
        if path.name.startswith("wide-"):
            assert p.gamut == "p3", path
        else:
            assert p.hex == want_hex, (path, p.hex, want_hex)
        rows[path.name] = {"hex": p.hex, "shares": p.shares.tolist(), "name": p.name, "gamut": p.gamut,
                           "colours": np.asarray(p.colours, dtype=float).tolist()}
    _write(out / "expected.json", json.dumps(rows, indent=1) + "\n")


# Plans: (file stem, how it is made). "fit" plans are fit_plan's PlanFile (options and palette recorded);
# "plain" plans are a TransferPlan saved on its own.
PLANS = [
    ("transport", "fit", {}),
    ("sinkhorn", "fit", {"match": "sinkhorn", "strength": 0.7, "lightness": 0.9}),
    ("rank", "fit", {"match": "rank", "seed": 3}),
    ("unbalanced", "plain", {"match": "unbalanced", "strictness": 0.5}),
    ("partial", "plain", {"match": "partial", "fraction": 0.6}),
    ("spatial", "fit", {"spatial": 1.0}),
    ("transport-plain", "plain", {}),
]


def plans(folder: str) -> None:
    import palette_thief.api
    from palette_thief import fit_plan, load_plan, plan_transfer, save_plan

    version = _version()
    palette_thief.api.library_version = lambda: version   # record the source's version, not stale venv metadata
    img = picture()
    out = COMPAT / folder
    _fresh(out)
    out.mkdir(parents=True, exist_ok=True)
    colours, shares = np.array(COLOURS), np.array(SHARES)
    results = {}
    for stem, kind, options in PLANS:
        if kind == "fit":
            plan = fit_plan(img, colours, source_shares=shares, **options)
            path = out / f"{stem}.plan.json"
            assert not path.exists(), path
            plan.save(path)
        else:
            plan = plan_transfer(img, colours, source_shares=shares, **options)
            path = out / f"{stem}.plan.json"
            assert not path.exists(), path
            save_plan(plan, path)
        back = load_plan(path)
        outputs = {"smooth": back.apply(img), "sharp": back.apply(img, smooth=False),
                   "clip": back.apply(img, smooth=False, gamut="clip")}
        for key, arr in outputs.items():
            assert np.array_equal(arr, plan.apply(img, **{"smooth": key == "smooth", "gamut": "clip" if key == "clip" else "map"}))
        npz = out / f"{stem}.applied.npz"
        assert not npz.exists(), npz
        np.savez(npz, **outputs)
        print("wrote", npz.relative_to(ROOT))
        results[path.name] = {"settings": back.settings(), "options": back.options, "library_version": back.library_version}
    _write(out / "expected.json", json.dumps(results, indent=1) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("palettes", "plans", "expected"):
        raise SystemExit(__doc__)
    {"palettes": palettes, "plans": plans, "expected": expected}[sys.argv[1]](sys.argv[2])
