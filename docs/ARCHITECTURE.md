# Palette Thief: architecture

How the code is laid out, how a picture flows through it, and how the Python package and its JavaScript port
are kept in step. For the algorithms themselves (equations, complexity, verification) see
[REPORT.md](REPORT.md); for results, [BENCHMARKS.md](../BENCHMARKS.md).

## Module map

### Python package (`src/palette_thief/`)

| Module | What it holds |
| --- | --- |
| `__init__.py` | The public API: exactly the names in `__all__`, re-exported from the modules below, and the stability policy. |
| `core/` | The algorithms, one concern per module. `core/__init__.py` gathers their names, so `from palette_thief.core import X` works for everything the single `core.py` used to hold. |
| `core/colourspace.py` | sRGB, CIELAB and OKLab conversions, and CSS Color 4 gamut mapping into sRGB (`lab_to_rgb(..., gamut="map")`). |
| `core/difference.py` | CIEDE2000 and `delta_e` (the mean difference between two pictures). |
| `core/validation.py` | Checking inputs: `_as_image` (any picture to float RGB and alpha), palette colours and masks. |
| `core/bands.py` | Working through big pictures in bands: result buffers, pixel ranges, and the thread pool behind `threads=`. |
| `core/filtering.py` | The box and guided filters, and shrinking and stretching pictures for the fast guided filter. |
| `core/sampling.py` | `sample_pixels`, pooled samples from sets of pictures, distinct colours, pixel positions and thumbnails. |
| `core/clustering.py` | k-means (greedy k-means++, restarts), `choose_k` and `palette`. |
| `core/transport.py` | `transport_plan`: exact (successive shortest paths), Sinkhorn, unbalanced and partial optimal transport. |
| `core/regions.py` | Connected regions of each colour, for spatial transfer. |
| `core/matching.py` | Pairing a target's clusters with a palette (`match=`): how far each cluster moves. |
| `core/recolour.py` | Repainting: `posterise`, `TransferPlan`, `plan_transfer`, `transfer`, `transfer_frames` and `colour_mask`. |
| `dither.py` | Dithering for `posterise`: Floyd-Steinberg as a wavefront, and ordered pattern dithering with a Bayer or blue-noise map. |
| `temporal.py` | Video over time: `scene_cuts`, `plan_scenes` (one plan per scene, in one pass) and `temporal_flicker`. |
| `wide.py` | Wide gamut: `WideImage` (extended sRGB), Display P3 conversions and gamut mapping into P3. |
| `icc.py` | ICC matrix/TRC profiles read and applied in floating point, with a choice of chromatic adaptation from D50 to D65 (`adaptation_matrix`: Bradford, CAT02, CAT16, von Kries), and the generated Display P3 profile written with wide pictures. |
| `rawio.py` | 16-bit PNG decoding and encoding with zlib and NumPy, and Radiance HDR reading and tone mapping (`tone_map`: Reinhard, ACES, Hable, clip). |
| `imageio.py` | Files: `load_image`, `save_image` (atomic writes, `depth=16`, P3 profiles), animations (`load_frames`, `iter_frames`, `save_frames`, `frame_info`, `transfer_animation`) and colour management (`to_srgb`, CMYK with or without a profile). Damaged files are reported as `UnreadableFileError`, whatever the decoder tripped over. |
| `warnings.py` | `PaletteThiefWarning` for pictures read approximately, and `StrictModeError`, raised instead under `load_image(..., strict=True)`. |
| `vision.py` | Colour-vision deficiency: Machado et al.'s (2009) matrices (`cvd_matrix`), `simulate_cvd` and `cvd_confusions`. |
| `metrics.py` | Colour differences (`colour_difference`: CIE76, CIE94, CIEDE2000, CMC, CAM16-UCS; `lab_to_cam16_ucs`) and picture measures (`sliced_wasserstein`, `picture_difference`, `gamut_clipping`, `quantisation_error`). |
| `gamutplot.py` | SVG pictures of a palette: the CIE 1931 xy chromaticity diagram with the sRGB and P3 gamuts (`gamut_svg`), and an OKLCh hue wheel (`hue_wheel_svg`). |
| `export.py` | Palette formats: hex, JSON, CSS, SCSS, Tailwind, GIMP, SVG, W3C design tokens and Adobe ASE, with Display P3 values for wide palettes. |
| `design.py` | WCAG 2.2 contrast, `readable`, `best_contrast`, `best_text_colour` and OKLCh harmonies. |
| `api.py` | `Palette`: colours, shares, space, gamut and provenance as one immutable value that reads and writes every format. |
| `plans.py` | Transfer plans as versioned JSON (`save_plan`, `load_plan`, `fit_plan`, `PlanFile`); `TransferPlan.save`, `load`, `to_dict`, `from_dict` and `fit` call these. |
| `plugins.py` | Registries of clustering and matching methods, filled by decorator or by package entry points. `palette` clusters through `plugins.clustering` and `plan_transfer` matches through `plugins.matching`; the built-in k-means, exact transport and Sinkhorn are registry entries. |
| `errors.py` | `PaletteThiefError` and its kinds, each also a subclass of the built-in exception it replaces (`MissingFileError` is also a `FileNotFoundError`). |
| `schemas/` | The JSON Schemas for palette files, plan files and settings, shipped in the package; `schemas.path(name)` and `schemas.load(name)`. |
| `scenes.py` | The demo pictures drawn in code (`scene:sunset`, `scene:forest`, `scene:neon`). |
| `cli.py` | The `palette-thief` command: `extract`, `transfer`, `posterise`, `contrast`, `video`, `cvd`, `gamut`, `app`. |
| `app.py` | The optional drag-and-drop window (`palette-thief app`). |

#### Dependency rules

`tests/test_architecture.py` reads every import with `ast` and enforces these:

- Inside `core/`, each module imports only the modules below it: `colourspace`, `filtering`, `transport`, `validation`
  and `bands` import nothing from core; `difference` uses `colourspace`; `sampling` uses `colourspace`, `filtering`
  and `validation`; `clustering` uses `colourspace` and `sampling`; `regions` uses `clustering` and `sampling`;
  `matching` uses `transport`; `recolour` sits on top.
- `core/` needs only NumPy and the standard library. Outside core it imports `errors` at the top of a file and,
  only inside the functions that need them, `wide`, `plugins`, `plans`, `api`, `metrics`, `temporal` and `dither`
  (they import core themselves, so a top-level import would be a cycle). It never imports file input/output
  (`imageio`, `rawio`, `icc`), the command line or the app.
- No module imports `cli` (only `__main__.py` does).
- The imports made when modules load form no cycle.
- No module is longer than 800 lines.

A test or benchmark that swaps a function or constant for its own must swap it in the module that uses it
(`palette_thief.core.recolour._CHUNK`, `palette_thief.core.clustering._lloyd`); swapping it in `palette_thief.core`
changes only that package's copy of the name.

### JavaScript (`docs/`, packaged from `js/`)

| File | What it holds |
| --- | --- |
| `js/src/palette.js`, `js/src/lib/*.js` | The JavaScript port of the algorithms: `palette.js` is the public entry and re-exports the topic modules in `lib/` (colour, k-means, palettes, transport, transfer, design, export, WebAssembly loader, constants). The npm package ships them; the website runs generated copies in `docs/` (`npm run build:docs` writes them, `npm test` checks they match). |
| `js/src/palette-wasm.js`, `js/src/palette.wasm` | WebAssembly SIMD kernels, built from `js/wasm/kernels.ts` (AssemblyScript) by `js/build-wasm.mjs`; the `.js` file embeds the bytes so they compile synchronously. |
| `js/src/palette-async.js`, `js/src/palette-worker-api.js` | `palette-thief/async`: the functions as promises, run in a Web Worker or a Node `worker_threads` worker, with cancellation and superseding by key. |
| `docs/app.js` | The browser app's page logic. |
| `docs/worker.js` | The app's worker: decodes pictures, finds palettes, repaints. |
| `docs/pool.js` | A pool of workers in lanes (source, preview, downloads), with superseding, crash recovery and the `Latest` generation counter. |
| `docs/history.js`, `docs/settings.js` | Undo/redo snapshots, and saving and reading settings and palette files. No DOM, so Node tests them. |
| `docs/sw.js` | The service worker for offline use; its cache version is a hash of the files it holds (`js/sw-version.mjs`). |
| `js/` | The npm package: `copy.mjs` copies the files above in, plus types (`palette.d.ts`, `palette-async.d.ts`), tests and benchmarks. |
| `figma/` | The Figma plugin: `src/code.js` (the document side), `src/ui.html` and `src/ui.js` (the interface), and `build.mjs`, which builds `code.js` and `ui.html` with the engine from `js/src/` inlined. It adds no algorithm of its own: the plugin's tests check that the inlined engine gives the engine's answers. |

### Around the code

| Folder | What it holds |
| --- | --- |
| `tests/` | The Python tests, the shared fixture file (`fixtures/parity.json`), the API snapshot (`api/snapshot.json`), the Node runner the Python tests call (`web/run.mjs`), hostile files for the security tests (`corpus/`) and browser end-to-end tests (`e2e/`). |
| `tools/` | `make_fixtures.py` (writes the parity fixtures), `api_snapshot.py` (records and compares the public API), `mutate.py` (mutation testing), and the scripts for the logo and video. |
| `benchmarks/` | The photo benchmark (`photos.py`, which writes the tables in BENCHMARKS.md and README.md), the side-by-side figure of every method (`comparison.py`, assets/comparison.jpg), the baselines, the paired statistics, the performance comparison (`perf_compare.py`), and the scaling benchmark (`scaling.py`, 1080p to 8K and long animations). |

## Data flow

### Extracting a palette

```
file or scene
  -> imageio.load_image        16-bit PNG and HDR (tone_map, exposure) through rawio; embedded ICC
                               profiles through icc (float, with wide=True or a non-Bradford adaptation)
                               or LittleCMS (to_srgb, CMYK); EXIF orientation. An approximate read warns
                               (PaletteThiefWarning), or raises StrictModeError with strict=True
  -> core.palette
       sample_pixels           up to 6,000 opaque pixels (weighted towards colourful ones with vivid)
       rgb_to_lab              or OKLab / RGB, by `space`
       choose_k                only for k="auto": cluster into 12, merge close colours, drop small ones
       plugins.clustering      method="kmeans" (built in): greedy k-means++ seeds, Lloyd iterations,
                               adaptive restarts; a plugin's centres and labels are checked first
       shares                  counted on an unweighted sample
       back to RGB             gamut-mapped into sRGB, or Display P3 with gamut="p3"
  -> export.export / to_ase    or Palette.save, which picks the format from the extension
```

`Palette.from_image` is the same path, keeping the result together with its provenance; `method=` picks
another clustering method from `plugins.clustering`.

### Repainting a picture

```
target picture(s), palette colours and shares
  -> core.plan_transfer / _plan_from_sample
       _pooled_sample          6,000 pixels, equally from each frame; only the masked pixels with plan_on="mask"
       kmeans                  the target's own clusters, as many as the palette has colours
       _regions                only with spatial > 0: connected areas on a 64-px copy, at most 48
       _cluster_shifts         cost = 3·ΔL² + Δa² + Δb²; a plan from plugins.matching ("transport",
                               "sinkhorn" or an installed method), unbalanced or partial transport_plan,
                               or rank pairing; each cluster moves to the mean of what it receives
       scaled                  by strength, and by lightness for L*
  -> TransferPlan(centres, shifts, spatial, options) plan.save / TransferPlan.load (plans.py)
  -> TransferPlan.apply
       on a copy of at most 512 px: each colour's offset as a soft blend of nearby clusters' offsets
       guided filter            steered by lightness, so offsets change only at edges
       full size, in bands      stretch the filter's coefficients, add the offset (times the mask)
       _from_lab                CSS Color 4 gamut mapping into sRGB, clipping, or into Display P3
       _keep_unmasked           pixels the mask leaves alone are copied back exactly
  -> imageio.save_image        written to a temporary file and moved into place
```

`transfer` is `plan_transfer` followed by `apply`. For video, `transfer_frames` and `transfer_animation` make
one plan for the clip (or one per scene with `scenes=True`, through `temporal.plan_scenes`) and apply it to
every frame; `transfer_animation` reads the file twice, once to plan and once to repaint, so it holds one frame
at a time.

## Python and JavaScript

The browser app and the npm package run `js/src/palette.js` (the app through its generated copy in `docs/`), a port of the same steps. The names correspond:

| Python (`palette_thief`) | JavaScript (`palette-thief`) |
| --- | --- |
| `rgb_to_lab`, `lab_to_rgb` (with `gamut="map"`) | `rgbToLab`, `labToRgb` |
| `kmeans`, `sample_pixels`, `palette`, `choose_k` | `kmeans`, `samplePixels`, `palette`, `chooseK` |
| `posterise` (without `dither`) | `posterise` |
| `colour_mask` | `colourMask` |
| `core._box` (the guided filter's box mean) | `boxMean` |
| `transport_plan` (`"exact"` and `"sinkhorn"`) | `transportPlan` |
| `transfer` (`match` of `"transport"`, `"sinkhorn"` or `"rank"`; `strength`, `lightness`, `gamut`, `mask`) | `transfer` |
| `export`, `to_ase`, `to_hex` | `exportPalette`, `toAse`, `toHex` |
| `contrast_ratio`, `readable`, `best_contrast`, `best_text_colour`, `harmonies` | `contrastRatio`, `readable`, `bestContrast`, `bestTextColour`, `harmonies` |

Python only: unbalanced and partial transport, `spatial`, `plan_on="mask"`, dithering, scene detection and
flicker, wide gamut and Display P3, 16-bit and HDR files, colour-vision simulation, colour-difference
formulas and picture measures, gamut pictures, strict mode, `Palette`, plan files, plugins and the structured
exceptions. JavaScript only: `acceleration()` and `setAcceleration()` (WebAssembly or plain JavaScript),
`round8()`, palette colour locking (`palette(..., locked)`) and the promise-based worker API.

The two use different random number generators, so on photos they can find slightly different clusters;
everything that does not depend on random sampling is expected to match exactly.

## What keeps them honest

- **Shared fixtures.** `tools/make_fixtures.py` runs the Python package on fixed inputs and writes its answers
  to `tests/fixtures/parity.json`: colour conversions, contrast, harmonies, transport plans (exact and Sinkhorn),
  the box filter, posterise, few-colour palettes and transfers, a masked transfer, the colour mask and every
  export format exactly; palettes and transfers on a photo-like picture within a perceptual tolerance.
  `tests/test_fixtures.py` checks that Python still gives those answers, and `js/parity.mjs` checks the
  JavaScript against the same file, once with the WebAssembly kernels and once with `--js` on the plain
  JavaScript path. With WebAssembly it also compares the two paths on larger pictures: k-means labels, centres
  and inertia must be identical. A deliberate change means regenerating the file, which shows up in review.
- **Live cross-checks.** `tests/test_web.py` runs `js/src/palette.js` under Node (through `tests/web/run.mjs`)
  on inputs the Python test builds, and compares the answers with the Python package's directly.
- **Reference implementations.** `tests/test_reference.py` checks each algorithm against an established library
  (colour-science, scikit-image, POT, SciPy, scikit-learn). CI runs it in its own job with those installed, where
  no test may be skipped.
- **API snapshot.** `tools/api_snapshot.py` records three surfaces in `tests/api/snapshot.json`: every Python
  name in `__all__` with its parameters, kinds and defaults; every command-line subcommand and option; and every
  JavaScript export with its parameters. `tests/test_api_compat.py` fails on a breaking change (a name, option
  or parameter removed or renamed, a new parameter without a default, a changed default). CI also compares the
  current API with the latest release on PyPI. Additions are not breaking; `--update` records them.
- **Performance gate.** `pytest -m perf` holds time and peak memory at 1 megapixel under fixed limits (memory
  tight, about 1.5x today's peak, since tracemalloc is the same on every machine; time generous). On every push,
  `benchmarks/perf_compare.py` runs the base commit and the new one alternately on the same machine and fails
  when a workload is more than 1.25x slower than the base by more than the spread between runs, or uses more
  than 1.10x its memory. A commit can accept a deliberate slowdown with an `Accept-Slowdown: <workloads> (reason)`
  trailer; memory limits can't be waived.
- **Mutation testing.** `tools/mutate.py` makes copies of the package with one small change each (an operator
  swapped, a constant nudged, a sign dropped, min for max) in the algorithm functions of `core`, `dither`,
  `temporal`, `wide`, `icc`, `rawio`, `design`, `export`, `vision`, `metrics` and `gamutplot`, and runs the tests for that module against each copy.
  A mutant the tests don't notice is listed with its line, to be read: either the change makes no difference or a
  test is missing. A nightly CI job runs a sample of mutants and fails if fewer than 72% are caught (the full run: 76.6% of 1,970, see MUTATION.md); the same job
  runs the Hypothesis fuzz tests with thousands of cases each.
- **Generated files are checked.** CI rebuilds the WebAssembly kernels and fails if the committed
  `js/src/palette.wasm` or `js/src/palette-wasm.js` differ; `npm test` checks that the service worker's cache
  version matches the files it caches; the benchmark tables in BENCHMARKS.md and README.md are written only by
  `benchmarks/photos.py`, between `<!-- photos:... -->` markers.
- **Guarantees and hostile input.** `tests/test_guarantees.py` states the documented guarantees as Hypothesis
  properties (strength 0 and mask 0 leave pixels alone, transparency is kept, transport plans meet their
  marginals, seeds repeat, exports read back); a property that fails is kept as a strict expected failure until
  the bug is fixed. `tests/test_security.py` builds decompression bombs, lying headers and broken colour profiles
  and requires each to be refused quickly under a memory bound; the same files in `tests/corpus/` are mutated
  by the nightly fuzz job.
- **Installed packages and browsers.** CI installs the wheel and the sdist into clean environments on Linux,
  Windows and macOS and runs the tests against them from outside the checkout, so only the installed package
  can be imported; it packs the npm package and checks its files and exports. The browser tests run in
  Chromium, Firefox and WebKit, including overlapping and abandoned jobs (`tests/e2e/test_concurrency.py`) and
  every page under its Content Security Policy (`tests/e2e/test_csp.py`).
