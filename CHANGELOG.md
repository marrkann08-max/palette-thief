# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A Figma plugin (`figma/`): take the colours of an image on the canvas, add them as colour styles, a variable collection or a frame of swatches (or copy them as hex, CSS, Tailwind, SCSS, design tokens or JSON), and repaint selected images in them. It runs the same engine as the browser app, inlined, with no network access. Not yet on Figma Community: load it from `figma/manifest.json` in the Figma desktop app ([figma/README.md](figma/README.md)).

## [0.2.1] - 2026-12-30

0.2.0 was published early, before this work was finished; 0.2.1 is the release of it. It fixes a memory problem with tampered PNG files that 0.1.0 and 0.2.0 both have.

### Removed

- The blind preference study is gone (its page, protocol, analysis and tests). The README and the report describe the user study instead: around 30 people tried it and said they liked it, most of them to put the colours of their Pinterest boards into their own photos.

### Added

- `Limits.max_data_file_bytes` (16 MiB by default): the largest palette or transfer-plan file read, checked before reading it.

### Fixed

- `palette-thief video` could write a repainted frame over one of its own input pictures (for example the palette's source, when it sat in the output folder with a frame's name), even past the input check, with `--force`. Every file it will write is now checked against every input before anything is written.
- A transfer plan with huge but finite values (such as a shift of 1e200) loaded, then repainted every pixel as NaN. Plan files must now hold CIELAB values within ±1,000 and at most 4,096 clusters.
- Pictures as integer arrays with negative values (such as `int16` holding -5) were read as black; they are now refused. So are arrays of complex numbers (whose imaginary part was dropped with only a warning), strings, objects and dates.
- Optimal transport with weights near the float limit (such as 1e308) returned an all-zero plan, because their sum overflowed to infinity; `source_shares` that large gave the same. Weights are now scaled by the largest before being summed.
- `palette(sample=0)` crashed with an internal NumPy error and `choose_k(sample=0)` answered 0 colours; `plan_transfer(k=0)` was taken as "one per source colour". All three now say what is wrong. The `sample` must be a whole number, at least 1.
- Palettes from a sequence of pictures: one fully transparent frame made the whole sequence fail; it is now skipped (a sequence with no opaque pixel anywhere is still an error). The pooled sample no longer goes over its budget (`sample=10` over 7 frames drew 14 pixels): it is shared out evenly, so a sequence whose frame count doesn't divide the budget can give slightly different colours than before.
- `TransferPlan` is frozen, but its `centres` and `shifts` arrays could still be written to, or changed through the arrays it was made from. They are now read-only copies.
- `plan_transfer(frames, count=...)` took a wrong `count` silently, drawing more pixels than its budget or wasting half of it; a sequence with more or fewer pictures than `count` says is now an error.
- Spatial planning (`spatial=...`) of a long sequence kept a small copy of every frame, so its memory grew with the video's length. It now keeps at most 128, evenly spread; sequences of up to 128 frames are planned as before.
- SVG export: shares that don't add to 1 made bars run past the strip (or leave it part-empty); they are now scaled to fill it. Names with characters XML doesn't allow (lone surrogates, U+FFFE, U+FFFF, most control characters) made a file that would not open; those characters are now left out. The same in JavaScript and the browser app.
- Writing an animation as a folder of frames no longer leaves the folder half-replaced when it fails part-way: the frames are written to a hidden folder first and moved in once all are done.
- JavaScript: pictures with NaN, infinite or out-of-range values, a size that doesn't match the height and width given, NaN colours, all-zero shares or masses, and unknown export formats (including names like `toString`) are refused with a clear message, as in Python, instead of giving NaN colours, `#NaNff00`, `[object Object]` or an error from inside the transport solver.
- JavaScript: ASE palette names with characters outside the Basic Multilingual Plane, such as emoji, were written with half of each character missing; they are now written as UTF-16, as in Python.
- Browser app: an "Original size" download was not held to the size cap a custom size has. Both are now limited to 16,384 pixels across and 50 megapixels, and the note under the size says when a download is shrunk.
- The published-package check now checks the version a release made (not whichever is latest), checks PyPI even when the release's npm step failed, and fails when a version expected on npm is missing. Workflow inputs reach scripts through the environment, checked, instead of being pasted into them.
- Security: a PNG of a few hundred bytes whose data chunk claims a huge length no longer makes reading it allocate that much memory (about 1.4 GB in the test; Pillow skips the rest of the chunk with one read of the claimed length). Files are now opened through a reader that never reads past their end. Found by the mutated-corpus fuzz test; 0.1.0 and 0.2.0 are affected.
- The release workflow's npm step is skipped when no `NPM_TOKEN` secret is set, as intended (setup-node fills the token with a placeholder, so the old check always passed).
- The published-package check runs each command only on versions that have it, so checking 0.1.0 no longer fails on `contrast`.
- Tests of where the gamut and hue-wheel diagrams draw every grid line, label, ring and dot. The mutation score is 76% (it was 70.4%, under its 72% floor).
- More tests for behaviour the mutation run found unchecked: the exact solver's optimality, the alpha threshold in `picture_difference`, PNG colour profiles and transparency, and malformed HDR runs.

## [0.2.0] - 2026-12-30

Everything since 0.1.0. Breaking changes are listed under *Changed*, each with the way to get 0.1's behaviour back.

### Added

**Recolouring**

- Optimal-transport colour matching for `transfer`, now the default: target colours are paired with the palette in the amounts each picture uses them (`source_shares`, from `palette`). `transport_plan` solves the transport problem exactly as a min-cost flow, checked against SciPy's linear-programming solver and POT, and the browser demo runs the same solver. `match="rank"` (`--match rank`) keeps 0.1's pairing by lightness rank.
- Sinkhorn transport: `transport_plan(method="sinkhorn")` and `match="sinkhorn"` (`--match sinkhorn`), entropy-regularised and solved in the log domain with epsilon scaling. Each target colour takes a blend of nearby palette colours, which is softer than the exact plan. In Python and JavaScript.
- Unbalanced transport: `transport_plan(method="unbalanced", reg_m=...)` and `match="unbalanced"` with `strictness` (`--match unbalanced --strictness S`). The palette's shares become a preference instead of a rule, so a picture that is mostly blue can stay mostly blue under a mostly orange palette. Uses the scaling algorithm of Chizat et al. (2018) with the translation-invariant step of Séjourné et al. (2022), so it stays fast as `strictness` grows.
- Partial transport: `transport_plan(method="partial", mass=...)` and `match="partial"` with `fraction` (`--match partial --fraction F`). Only the cheapest `fraction` of the picture moves, and colours far from every palette colour keep their colour. Solved exactly by adding one dummy point to each side (Chapel et al. 2020).
- Spatially aware transfer: `transfer(spatial=...)` (0 to 2) and `--spatial`. Each connected area of a colour is matched on its own, so one colour in two places (a sky and its reflection) can take two palette colours.
- Planning from a mask: `transfer(mask=..., plan_on="mask")` and `plan_transfer(mask=...)` sample only the pixels where the mask is at least 0.5, so repainting just the sky matches the sky's colours with the whole palette. The default stays `plan_on="picture"`.
- `transfer(mask=...)` and `colour_mask`: repaint only part of a picture; `transfer --only COLOUR --tolerance D`.
- `plan_transfer` and `TransferPlan`: decide how colours move once, then `apply` to any number of pictures.
- `lightness` (`--lightness`, and a slider in the demo): how far lightness follows the palette, from 0 to 1, default 0.5. Hue and colourfulness move all the way.
- `strength` (0 to 1) for `transfer`, as `--strength` and a slider in the browser demo, to keep more of the target's own colours.
- Gamut mapping: `transfer` brings colours a screen can't show back into range keeping their lightness and hue, as CSS Color 4 specifies (`gamut="map"`, the default; `gamut="clip"` and `--gamut clip` keep 0.1's per-channel clipping). `lab_to_rgb(..., gamut="map")` does the same for any Lab colours, and the browser demo runs the same code.
- Edge-aware smoothing of the colour shifts with a fast guided filter; `guided_filter` is public, and `smooth=False` (`--no-smooth`) gives the unsmoothed result.
- Dithering for `posterise`: `posterise(img, colours, dither=...)` and `posterise --dither` with `"floyd-steinberg"`, `"bayer"` (8 x 8) or `"blue-noise"` (a 64 x 64 void-and-cluster map). The error is measured and spread in CIELAB. Floyd-Steinberg gives exactly the textbook result; the ordered methods use Knoll's pattern dithering, which works with any palette. `dither=None`, the default, is the old behaviour.

**Palettes**

- `palette(img, k="auto")`, `choose_k` and `-k auto`: as many colours as a person would tell apart (cluster into 12, merge colours closer than 0.06 in OKLab, drop those under 1%).
- `vivid` for `palette` (`--vivid`, and a slider in the demo): favours colourful pixels so small, striking colours get a slot; shares stay unweighted.
- `palette` accepts a list of pictures for one palette that suits a whole set; `extract --together`.
- OKLab as a clustering space: `palette(..., space="oklab")` and `--space oklab`, checked against Ottosson's reference values.
- k-means is seeded greedily (each centre is the best of 2 + ln k candidates drawn the k-means++ way) and, with `restarts="auto"`, restarted until two restarts in a row improve the result by less than 0.5% (at most 8 runs), in Python and JavaScript. The assignment step is one matrix product per iteration.
- `Palette`: a palette's colours, shares, colour space, gamut and provenance as one immutable value. `Palette.from_image`, `.from_hex` and `.from_file` (any format the exports write); `.save` and `.export` in every format, written atomically; `.transfer` and `.plan`. The native `.palette.json` keeps every float exactly.
- Plugin registries (`palette_thief.plugins`) for clustering and matching methods, filled with a decorator or from an installed package's `palette_thief.clustering` and `palette_thief.matching` entry points. `palette(..., method="name")` and `Palette.from_image(..., method="name")` cluster with any registered method (the built-in `"kmeans"` gives the same palettes as before), and `transfer`, `plan_transfer` and `--match` accept any registered matching method (`"transport"` and `"sinkhorn"` are themselves registry entries and give the same plans as before). A plugin's result is checked before it is used, and a bad one raises `PluginError`.

**Video and animation**

- `transfer_frames`, `load_frames`, `save_frames` and the `video` command repaint animated GIF, WebP and PNG files or a folder of frames with one plan, so colours don't flicker.
- Streaming: `iter_frames`, `frame_info` and `transfer_animation` repaint a long animation file to file with one frame in memory at a time, with the same result as `transfer_frames`. Two passes: one samples every frame for the plan, the other repaints and writes each frame. `plan_transfer` takes a one-pass iterator with `count=`.
- Scene detection: `scene_cuts` compares consecutive frames' soft CIELAB histograms with the chi-square distance and a threshold that adapts to the clip, so fades and camera moves are not cut into pieces. `plan_scenes` makes one plan per scene in a single pass. `transfer_frames(scenes=True)`, `transfer_animation(scenes=True)` and `video --scenes` use them; the default is still one plan for the whole clip.
- `temporal_flicker`: how much a repaint changes the still parts of a video from frame to frame.

**Wide gamut and high precision**

- `WideImage`: pictures and palettes in extended sRGB, with colours beyond sRGB kept instead of clipped. Accepted by every function that takes a picture.
- Display P3: `palette(..., gamut="p3")` and `transfer(..., gamut="p3")` gamut-map into Display P3 instead of sRGB; `to_display_p3` and `from_display_p3`. Exports of a wide palette add CSS `color(display-p3 ...)` under `@media (color-gamut: p3)`, Display P3 design tokens and JSON values, with the nearest hex code as the fallback. sRGB palettes export exactly as before.
- ICC matrix/TRC profiles (Display P3, Adobe RGB, ProPhoto, Rec. 2020) are read in floating point with `load_image(..., wide=True)`, agreeing with LittleCMS to under one 8-bit step where colours fit sRGB. A saved `WideImage` carries a generated ICC v4 Display P3 profile. `--wide` for `extract` and `transfer`.
- 16-bit PNGs are read at full precision (Pillow reads them in 8 bits) and written with `save_image(..., depth=16)` and `transfer --depth 16`.
- Radiance `.hdr` pictures are read and tone-mapped with Reinhard's extended operator.
- Colour management: pictures with an embedded ICC profile (Display P3 from phones, Adobe RGB and ProPhoto from cameras, CMYK) are converted to sRGB when loaded (`to_srgb`), so their colours are measured as they look.

**Design tools and files**

- `palette_thief.design`: WCAG 2.2 `contrast_ratio`, `contrast_table`, `relative_luminance`, `best_text_colour`, `readable` (the nearest colour that reaches a contrast, changing only OKLCh lightness) and `harmonies` (OKLCh). The `contrast` command prints the grid and suggestions.
- `best_contrast(background)`: the highest ratio any colour can reach on a background. `readable(..., strict=True)` raises when the ratio can't be reached. The JavaScript port has `bestContrast`, `round8` and `readable(..., { strict: true })`.
- Exports: W3C design tokens (`tokens`, `.tokens.json`) and Adobe Swatch Exchange (`to_ase`, `.ase`).
- Plan files: `save_plan`, `load_plan`, `plan_to_dict`, `plan_from_dict` and `PlanFile` write a transfer plan as versioned JSON that repaints bit for bit as the original plan did. `fit_plan` is `plan_transfer` that also records its options and palette. A file from a newer format version is refused.
- `TransferPlan` has the same as methods: `plan.save(path)`, `TransferPlan.load(path)`, `to_dict`, `from_dict` and `TransferPlan.fit(target, colours_or_palette, ...)`. A plan records the options it was made with (`k`, `seed`, `strength`, `match`, `lightness`, `spatial`, `strictness`, `fraction`) in `plan.options`, which is saved with it and does not count for equality.
- JSON Schemas (draft 2020-12) for palettes, transfer plans and processing settings, shipped inside the package: `palette_thief.schemas.path(name)` and `load(name)` for `"palette"`, `"plan"` and `"settings"`. The tests validate the library's own output against them.
- Structured exceptions: `PaletteThiefError` and its kinds `InvalidImageError`, `InvalidPaletteError`, `InvalidOptionError`, `UnsupportedFormatError`, `PlanFormatError`, `UnreadableFileError`, `MissingFileError` and `PluginError`. Each also subclasses the built-in exception raised before (`ValueError`, `OSError`, `RuntimeError`; `MissingFileError` is also a `FileNotFoundError`), with the same message, so existing `except` clauses keep working. They are raised by the core functions (`palette`, `transfer`, `posterise`, `transport_plan`, `kmeans` and the rest), exports, design tools, wide-gamut, video and dithering code, reading and writing pictures, `Palette`, plan files and plugins. The colour-science functions added in this release (CVD simulation, colour-difference formulas, gamut pictures, the adaptation and tone-map options) still raise plain `ValueError`.
- Batch processing: `extract`, `transfer` and `posterise` take several pictures and write them to a folder with `-d`. A file that fails is reported and skipped, and the exit code says whether any did.
- Transparency: transparent pixels are left out of palettes, and `posterise` and `transfer` keep the alpha channel. `load_image(..., alpha=True)` keeps it on load; the command line uses it, and JPEG output is flattened onto white. Grey, grey + alpha and 8- or 16-bit integer images are accepted.
- `ciede2000` and `delta_e(..., formula="ciede2000")`, checked against Sharma, Wu and Dalal's 34 reference pairs.

**Colour science**

- Colour-vision deficiency (`palette_thief.vision`): `simulate_cvd(img, kind, severity)` shows a picture or a palette as people with protan, deutan or tritan vision see it, using Machado, Oliveira and Fernandes's (2009) model: their published matrices for severities 0, 0.1, ..., 1, applied in linear sRGB and interpolated linearly between. `cvd_matrix` gives the matrix. `cvd_confusions(colours)` lists the pairs of palette colours (`CvdPair`) whose CIEDE2000 difference is at least `threshold` (default 10) for normal vision but falls below it for each deficiency.
- `palette-thief cvd IMAGE -o FILE` saves the simulated picture (`--type`, `--severity`); `--check` lists the palette's confusable pairs and exits with status 1 if there are any, so it can gate a build.
- More colour-difference formulas (`palette_thief.metrics`): `colour_difference(lab1, lab2, formula)` with `"cie76"`, `"cie94"`, `"cie94-textiles"`, `"ciede2000"`, `"cmc"` (2:1), `"cmc-1:1"` and `"cam16-ucs"`, and `lab_to_cam16_ucs` (CAM16-UCS, Li et al. 2017, under colour-science's default sRGB viewing conditions).
- Measures of how far apart two pictures are: `sliced_wasserstein` (the sliced 2-Wasserstein distance between their colour distributions in CIELAB, whatever the layout), `picture_difference` (pixel by pixel: mean, 95th percentile and maximum of any formula above), `gamut_clipping` (the percentage of CIELAB colours sRGB or Display P3 can't show) and `quantisation_error` (the mean difference a palette's `posterise` makes).
- Chromatic adaptation for ICC profiles: `load_image(..., adaptation=...)` with `"bradford"` (the default, as LittleCMS does), `"cat02"`, `"cat16"` or `"von kries"`; `icc.adaptation_matrix` gives the matrix. Any choice but Bradford converts matrix/TRC profiles in floating point, as `wide=True` does.
- Tone mapping for Radiance HDR: `load_image(..., tone_map=..., exposure=..., white=...)` with `"reinhard"` (the default, as before), `"aces"` (Narkowicz's fit), `"hable"` (Hable's filmic curve) or `"clip"`; `exposure` is in stops. Colours are scaled by the change in luminance, so hue and saturation are kept.
- Strict mode: a picture that can only be read approximately (a profile only LittleCMS can apply, in 8 bits, with `wide=True`; a 16-bit picture Pillow decodes in 8 bits; a colour profile that can't be read or doesn't fit; a CMYK picture with no profile) is read with a `PaletteThiefWarning` saying why, or refused with `StrictModeError` (a `PaletteThiefError` and `ValueError`) under `load_image(..., strict=True)`.
- CMYK input: CMYK JPEGs (Adobe's inverted CMYK included) and TIFFs are converted with their embedded profile by LittleCMS; without one, with the naive R = (1 - C)(1 - K) conversion and a warning.
- Pictures of where colours lie, as SVG (`palette_thief.gamutplot`): `gamut_svg` draws a palette, and optionally a sample of a picture's pixels, in the CIE 1931 xy chromaticity diagram with the sRGB and Display P3 triangles and D65; `hue_wheel_svg` draws them on an OKLCh hue and chroma wheel; `chromaticity` gives the xy coordinates. On the command line: `palette-thief gamut IMAGE -o gamut.svg` (`--wheel`, `--samples`, `--wide`).
- All of these are checked against colour-science in `tests/test_reference.py`: the CVD matrices at the published severities and the simulation to 1e-12, CIE76, CIE94, CMC and CIEDE2000 to 1e-9, CAM16-UCS to 1e-9, the four adaptation matrices to 1e-12, and the CIE 1931 colour-matching table to its published digits. `sliced_wasserstein` matches POT's to a relative 1e-9. The tone-map operators are tested against their formulas, not against another library.

**JavaScript and the browser app**

- A JavaScript package (`js/`, `npm install palette-thief`) with TypeScript types, and a GitHub Action (`action.yml`) that writes a palette from an image in any workflow.
- WebAssembly SIMD kernels (AssemblyScript, in `js/wasm/`) for the JavaScript port's busiest loops: k-means distances and assignment, CIELAB to sRGB with gamut mapping, and the last pass of `transfer`. They are used automatically where WebAssembly SIMD is available, with the plain JavaScript as the fallback; `acceleration()` reports which runs and `setAcceleration(false)` forces the JavaScript. The parity tests run on both paths, and CI checks that the committed `.wasm` is built from its source.
- `palette-thief/async`: a promise-based API that runs the functions in a Web Worker or a Node `worker_threads` worker, with `AbortSignal` cancellation, a `key` so a newer request supersedes an older one, and results returned as transferred buffers.
- The browser app: an editable palette (colour picker, lock, unlock all), auto size, a contrast grid with one-click fixes, harmonies, recolouring only a picked colour, design-token and ASE downloads, pasting pictures, and offline use as an installable web app.
- The app runs on a worker pool with separate lanes for the source, the preview and downloads. Every result carries a generation number and only the newest is shown; superseded work is stopped.
- The app recovers from worker crashes: a worker that throws, fails to load or can't read a message rejects its pending work, the status line says why and offers "Repaint again", and the next request gets a fresh worker.
- Progress and Cancel for repaints and downloads; undo and redo for palette edits, locks, harmonies, loaded files and every setting (Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z, Ctrl+Y); a keyboard-operable before/after slider.
- Download size: preview, original, or a custom longest side. Full-size downloads are decoded and repainted from the original file in their own worker.
- Save the app's settings as JSON and load them back, or load a palette file (the app's JSON, Tailwind, design tokens, GIMP `.gpl`, or text with hex codes).
- Accessibility: visible focus on every control, drop zones are buttons, the export format tabs follow the tabs pattern, status changes are announced, and the page is checked with axe-core at desktop and phone sizes.
- A strict Content Security Policy on every page (the app, the benchmarks page and the study): scripts only from the site itself, no inline scripts or event handlers (the benchmark and study pages' scripts moved to their own files), nothing loaded from other sites, WebAssembly allowed through `wasm-unsafe-eval` only. `tests/e2e/test_csp.py` checks the policy and loads each page with it enforced.

**Documentation**

- A technical report (`docs/REPORT.md`): equations, complexity, how each algorithm is verified, results and limitations.
- An architecture overview (`docs/ARCHITECTURE.md`): the modules, the data flow, and how the Python and JavaScript ports are kept in step.
- An API reference built from the docstrings (`docs/api/`) and a stated stability policy for the public API.
- A 68-second video of how it works (`docs/media/palette-thief.mp4`), made with Remotion in `video/` from data the real algorithm computes, with an original soundtrack made in code.
- A logo, app icons and a social preview card (`tools/brand.py`).

**Engineering**

- Both languages are checked against one shared fixture file of reference answers (`tests/fixtures/parity.json`).
- Every algorithm is checked against an established implementation (colour-science, scikit-image, POT, SciPy, scikit-learn) in a CI job where no test may be skipped.
- Property-based tests and fuzzing (Hypothesis) of corrupted files, non-finite numbers, odd shapes and random command lines; nightly runs use thousands of cases per test.
- Mutation testing (`tools/mutate.py`): the algorithms are broken one small change at a time and the tests must notice. It runs nightly in CI and fails below 72% of mutants caught. The full run catches 76.6% of 1,970 mutants; MUTATION.md explains the survivors, most of them equivalent changes.
- The public API (Python names and signatures, command-line options and JavaScript exports) is recorded in `tests/api/snapshot.json`; CI fails on a breaking change against it and against the latest release on PyPI.
- Performance: time and peak memory at 1 megapixel against fixed limits (`pytest -m perf`), and every push is timed against its base commit on the same machine (`benchmarks/perf_compare.py`). A commit can accept a deliberate slowdown with an `Accept-Slowdown:` trailer; memory limits can't be waived.
- Property tests of the documented guarantees (`tests/test_guarantees.py`): strength 0 and a zero mask leave pixels alone, transparency is kept exactly, transport plans meet their marginals and the exact plan is never beaten by another feasible one, a seed repeats bit for bit, palettes are sorted and on screen, and every export reads back with the same hex codes. The bugs they found are kept as strict expected failures until fixed.
- Hostile-file tests (`tests/test_security.py`): decompression bombs, lying headers and broken colour profiles in PNG, GIF, WebP, animated PNG and Radiance HDR files, each a few hundred bytes to a few kilobytes, must be refused with `OSError` or `ValueError` quickly and under a memory bound; command-line outputs may never overwrite an input, an existing file without `--force`, or leave a partial file. The same files are kept in `tests/corpus/` as seeds that the nightly fuzz job mutates.
- The browser end-to-end tests run in Chromium, Firefox and WebKit, and test overlapping and abandoned jobs (`tests/e2e/test_concurrency.py`): uploads and edits faster than the worker answers, switching modes back and forth, reloading, leaving or closing the page mid-job.
- CI installs the built wheel and the sdist into clean environments on Linux, Windows and macOS and runs the tests against the installed package, away from the checkout. It also packs the npm package and checks its files, its exports and, on Node 22 and later, `require()`.
- Configurable resource limits for untrusted files (`palette_thief.Limits`, `limits.using(...)`, `limits.set_default(...)`, and `--max-pixels N|none` on the command line): pixels, total frame pixels, frame count, ICC profile size and file size, checked after the header is read and before anything is decoded. A file over a limit raises `UnreadableFileError`.
- Fuzzing of every reader of untrusted text (palette files in every format, plan files): each input must load or raise a `PaletteThiefError`, within 2 s and 20 MB.
- A threat model ([docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)): every input, its threat, what stops it (with the test that proves it) and what risk is left.
- The algorithms are split into a `core` package of focused modules (colour spaces, sampling, clustering, transport, recolouring, ...); `from palette_thief.core import X` still works for every name. `tests/test_architecture.py` enforces which module may import which and keeps every file under 800 lines.
- Pyright type checking, 91.5% coverage (branches included) and 90% on changed lines required, the built wheel tested in a clean environment, pip-audit, Dependabot, actions pinned to commit SHAs, ARM64 and Intel macOS runners, browser end-to-end tests with Playwright, CONTRIBUTING.md and SECURITY.md.
- Reproducible releases with an SBOM and signed build provenance; npm publishing with provenance; the published PyPI and npm packages are installed and tested on every platform.

### Changed

- `transfer` and `posterise` use every core (up to 8) on pictures from 4 megapixels (`threads="auto"`, the default): at 12 megapixels on an 8-core laptop, transfer takes 2.0 s instead of 4.7 and posterise 0.45 s instead of 1.9, for about 14 MiB more memory a thread. Smaller pictures stay on one thread, where threads would save little and double the memory. The result is the same, byte for byte, either way.
- Reading untrusted pictures is bounded more tightly by default: a picture may have as many pixels as Pillow's `MAX_IMAGE_PIXELS` (about 89 megapixels, where Pillow warns of a decompression bomb) rather than twice that, `load_frames` may hold 100 million pixels in all, an animation may have 10,000 frames and a file 512 MiB. Each is one argument to raise (`limits.Limits`, `--max-pixels`).
- The README is half as long; the full command-line reference, every Python topic, the JavaScript worker API and the Action's options moved to [docs/GUIDE.md](docs/GUIDE.md), and the results table to [BENCHMARKS.md](BENCHMARKS.md#headline).
- **`transfer` uses optimal transport and moves lightness only halfway by default**, so results differ from 0.1. Its colours are much closer to the source's while more of the picture's structure is kept (see the README's results). For 0.1's look, use `match="rank", lightness=1`.
- `transfer` smooths its colour shifts with a fast guided filter, so it no longer amplifies grain: 0.96x the original's on average instead of 1.61x (worst case 1.26x instead of 3.01x) on the drawn scenes.
- `transfer` maps colours a screen can't show into the gamut instead of clipping each channel (`gamut="clip"` for 0.1's behaviour).
- In a masked transfer, pixels where the mask is 0 are now returned exactly as they were, bit for bit, rather than after a round trip through CIELAB (a change below 1e-6).
- `readable()` checks the ratio on the colour rounded to 8 bits, as a hex code will have it, and returns that rounded colour, so the exported hex code always passes. A colour that already passes is returned unchanged. When no colour can reach the ratio it returns black or white, which does not pass; `strict=True` raises instead. The JavaScript port and the app's contrast advice do the same, and the app says when a target can't be reached.
- An animation that plays once stays one: `loop` of `None` means once and 0 forever, mapped to each format's own convention.
- Folders of frames sort numbers by value, so `frame-2` comes before `frame-10`.
- Every picture and frame is written to a temporary file and moved into place, so an error never leaves a half-written file.
- Every export format checks that colours are (n, 3), finite and in range, with one finite, non-negative share per colour, and raises `ValueError` otherwise.
- The command never overwrites an existing file unless `--force`, and never writes over one of its input pictures; in a batch, existing outputs are reported and skipped. The window saves to the first free `palette_thief-N.png`.
- `transfer` and `posterise` are about 3x faster on large photos (12 megapixels on the benchmark laptop: transfer 12.2 s to 4.5 s, posterise 6.7 s to 2.1 s). Lab conversions keep float32 input in float32; results stay within 1e-5.
- A picture with *k* or fewer distinct colours (pixel art, logos, tiny images) gets exactly those colours instead of an error; `extract` says so.
- NaN, out-of-range and empty images, and malformed palettes, raise a clear `ValueError`. Float images are no longer copied while they are checked, so `palette` needs about 2 MiB beyond the image at any size.
- The app's *Download large* (capped at 3,200 px) is replaced by a choice of download size, up to the original's full size.
- The app's service worker names its cache after a hash of the files it holds, fetches the page and its code network-first, and deletes only its own older caches. Before, a new version was used only on the visit after the one that downloaded it, and activation deleted every cache on the origin.
- The browser demo decodes and shrinks uploads in its worker, so a 48-megapixel photo no longer freezes the page (the longest pause went from 833 ms to 17 ms).
- The README gives a short summary of the results; every table moved to [BENCHMARKS.md](BENCHMARKS.md), which the benchmark scripts write.

### Fixed

- The browser app saves pictures on phones: the download's file was thrown away a second after the tap, before Safari's download question could be answered, and a download that starts once a long repaint is done can be refused. The finished picture now also stays on offer as a Save link and, where the browser can share files, a Share button.
- In the browsers built into Instagram, Facebook, TikTok and other apps, which download no files, the app says so (with how to open the page in a real browser) and offers the repainted picture to press and hold instead of starting a download that would fail or replace the page.
- Malformed palette and plan files always raise `InvalidPaletteError` or `PlanFormatError`, never a bare `ValueError`, `TypeError`, `OverflowError` or `RecursionError` (ragged colour lists, huge integers, numbered keys like "²", deeply nested JSON; found by fuzzing). Reading CSS and SCSS custom properties is now linear in the file's size, where some inputs took quadratic time.
- `transfer` and `posterise` give the same bytes on any number of `threads=` on every platform: their colour maths no longer goes through BLAS, which rounded differently when called from worker threads (a few pixels took a neighbouring palette colour on ARM64 with NumPy 2.2) and has hung under such calls. No slower.
- A `Palette` from a dict whose `space` is a list or an object raises `InvalidOptionError` instead of a `TypeError` (found by fuzzing).
- The GitHub Action takes image paths with spaces (several paths go one per line) and file names starting with `-`.
- The JavaScript library now gives Python's answers where it did not (found by randomised differential testing, which now allows no differences at all): Sinkhorn with negative costs maximised the cost instead of minimising it; 8-bit codes rounded halves up where Python rounds them to even (0.3 was `#4d` in JavaScript, `#4c` in Python); CSS/SCSS variable names and the GPL `Name:` header are made safe from the palette name; and the JSON exports write non-ASCII names and whole-number shares as Python does.
- Gamut mapping treats OKLCh lightness within 1e-12 of 1 as white (and of 0 as black) in Python, JavaScript and WebAssembly. Before, the round trip from lightness 1 could land a few ulps below it, and Python returned a tinted near-white where JavaScript gave white.
- The browser app imports the Python package's own palette files (`Palette.save`, `*.palette.json`).
- GIF and WebP frame times: WebP frame durations are read correctly on Pillow before 12, and GIF's 10 ms steps are allowed for.
- Transparent GIF, WebP and APNG animations keep their transparency when repainted (`iter_frames` and `load_frames` take `alpha=True`; `frame_info` reports whether any frame is transparent).
- Decompression bombs: a PNG header claiming more pixels than Pillow would open is refused before anything is allocated, zlib output is capped at the size the header states, and an HDR file too short for its stated size is refused.
- Grey and RGB 16-bit PNGs with a `tRNS` colour get an alpha channel.
- An unknown output extension is a clear error that lists the formats that can be written.
- Damaged files are reported as `OSError`, and non-finite transport costs are refused (both found by fuzzing).
- Contrast suggestions could fail once rounded to a hex code; they are now checked on the hex code (see *Changed*).
- The app: a slow scene fetch or upload that finished after a newer one could replace it; a crashed worker left the page waiting forever.
- The benchmark's test split contained a copy of a development photo (two Commons file names differed only in case); it now has its own photo, and manifests with repeated names or checksums are refused.

### Benchmarks and research

- The photo benchmark grew from 100 to 1,000 public-domain and CC0 photos from Wikimedia Commons (frozen in `benchmarks/photo_set.json` with each file's SHA-256). The original 100, used while tuning, are the development split; the 900 added later are a held-out test split, and every headline number comes from it.
- Paired statistics for every comparison: Wilcoxon signed-rank tests, rank-biserial r and Cohen's d_z, bootstrap intervals of the median difference, win/tie/loss counts, and Holm's correction per split.
- Baselines: Reinhard, histogram matching, Pitié's linear Monge-Kantorovich and iterative distribution transfer, and Chang et al.'s (2015) palette-based recolouring, implemented from the paper (`benchmarks/chang2015.py`); for palettes, Pillow, colorthief and scikit-learn.
- A "where others win" section: the methods that beat the default on any score, overall and within thirds of measured image statistics. The main finding is that on high-contrast photos the 50% blends of other methods keep slightly more fine texture.
- An ablation of each part of the default, an edges-kept score, a trade-off chart, and every per-pair score in `docs/results.json` with an interactive page.
- Measurements of gamut mapping (`benchmarks/gamut.py`), automatic palette size (`benchmarks/auto_k.py`, right on 95% of test pictures against 35% for the knee of the error curve) and video flicker (`benchmarks/video.py`), on the development photos.
- A blind preference study (`docs/study/`) on photos from the held-out test split, with attention checks and a full trial log; a protocol fixed in advance (`docs/study/PROTOCOL.md`); a power simulation (`benchmarks/study_power.py`) that sets the sample size at 120 participants; and its analysis (`benchmarks/study.py`: exclusions, Wilson intervals, Bradley-Terry with a participant bootstrap, sign tests with Holm's correction, position bias, Krippendorff's alpha), tested on simulated votes with a known answer. **No one has taken part yet, so there are no results.**
- A benchmark of the WebAssembly kernels against the plain JavaScript (`js/bench.mjs`; numbers in `js/README.md`).
- A scaling benchmark (`benchmarks/scaling.py`, results in `benchmarks/scaling.md` and BENCHMARKS.md): time and memory at 1080p, 4K and 8K, the float32 full-size pass's accuracy against float64, and `transfer_animation` on animations of 100 to 1,000 frames.

## [0.1.0] - 2026-12-25

First release as a package. It was previously Day 020 of the [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

### Added

- `palette-thief` command with `extract`, `transfer`, `posterise` and `app` subcommands.
- Palette export as hex, JSON, CSS, SCSS, Tailwind, GIMP palette (`.gpl`) and SVG.
- Built-in demo scenes (`scene:sunset`, `scene:forest`, `scene:neon`) usable wherever an image is expected.
- Python API: `palette`, `transfer`, `posterise`, `export`, `load_image`, `save_image` and the CIELAB/k-means building blocks.
- Chunked whole-image processing, so large photos use little memory.
- Images are rotated according to their EXIF orientation when loaded.
- The drag-and-drop window is now an optional extra: `pip install "palette-thief[app]"`.

[Unreleased]: https://github.com/marrkann08-max/palette-thief/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/marrkann08-max/palette-thief/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/marrkann08-max/palette-thief/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/marrkann08-max/palette-thief/releases/tag/v0.1.0
