# Saved-file compatibility fixtures

Files as released versions of Palette Thief saved them, with the answers they must keep giving. They stand for the
palettes, transfer plans and app settings users have on disk. `tests/test_compat.py` (Python) and
`js/test/compat.mjs` (the browser app's import, `docs/settings.js`) check that the current code still reads every one
of them and gets the recorded result.

`determinism.json` is different: it holds answers to fixed inputs computed on one machine, which CI on other
systems compares with its own (`tests/test_determinism.py`). It is not a saved file, and it is rewritten with
`tools/make_determinism.py` after an intended change in results.

**Never regenerate or edit these files.** If a test here fails, the change broke files that already exist. Fix the
code, or, if a format really has to change, give the format a new version, keep reading the old one, and add a
**new** folder for the new version. Old folders stay. `tools/make_compat_fixtures.py` and
`node js/test/compat.mjs --write` refuse to overwrite anything.

| Folder | What | Written by |
| --- | --- | --- |
| `picture.npy` | The fixed 20 x 24 RGBA picture (float64) plans are fitted to and applied to | `make_compat_fixtures.py` |
| `palette-0.1.0/` | One palette in every format 0.1.0 could export: hex (`.txt`), json, css, scss, tailwind, gpl, svg. 0.1.0 had no plans, no `Palette` class and no settings files. | palette-thief 0.1.0's `export()` (source from tag `v0.1.0`) |
| `palette-0.2.0/` | The same palette in every format 0.2.0 writes, adding tokens, `.palette.json` and `.ase`, plus a wide (Display P3) palette in json, css (with its `@media (color-gamut: p3)` block), tokens and `.palette.json` | `Palette.save` at commit cde19c3 (0.2.0) |
| `plan-v1/` | Transfer plans, plan format version 1, one per match method (transport, sinkhorn, rank, unbalanced, partial) plus a spatial plan and a plan saved without its palette; `*.applied.npz` holds `apply(picture)` smoothed, unsmoothed, and unsmoothed with `gamut="clip"` | `fit_plan(...).save` and `save_plan(plan_transfer(...))` at cde19c3 |
| `settings-v1/` | The browser app's settings files, settings format version 1 | `settingsToJSON` in `docs/settings.js` at cde19c3 |

Each folder's `made-by.json` (palettes) records what was written; `expected.json` records what the code read back
when the folder was made (checked then against what was written). Tolerances: hex codes, names and options exactly;
plans applied without smoothing within 1e-9, with smoothing within 1e-5 (that path works in float32); palette
colours within 1e-9 (P3 values are written to four decimals, so wide palettes are compared within 5e-4 against the
colour clipped to the P3 gamut).
