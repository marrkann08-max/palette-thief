# Python and JavaScript compatibility

Palette Thief has two implementations:

- the **Python package** (`pip install palette-thief`), whose public API is exactly `palette_thief.__all__`;
- the **JavaScript module** (not on npm yet: imported from `https://marrkann08-max.github.io/palette-thief/palette.js`), `js/src/palette.js` with types in `js/palette.d.ts`, and its
  worker wrapper `palette-thief/async` (`js/src/palette-async.js`, types in `js/palette-async.d.ts`).

The JavaScript module is a port of the core of the Python package: palettes, transfer, contrast and export. Everything
else (files, video, wide gamut, metrics, colour-vision simulation, transfer plans) is Python only. This page lists every
public name on both sides, what corresponds to what, and where the two give different answers.

How the two are kept in step: `tools/make_fixtures.py` records the Python package's answers in
`tests/fixtures/parity.json`; `tests/test_fixtures.py` checks the Python package against that file and `js/parity.mjs`
(part of `npm test`) checks `palette.js` against it, on both the WebAssembly and the plain JavaScript paths. See
[Tolerances](#tolerances-between-the-two) below.

**WASM** says whether the JavaScript function runs (some of) its work in the WebAssembly SIMD kernels
(`js/wasm/kernels.ts`, shipped as `palette-wasm.js`). They are used when the runtime has WebAssembly SIMD and may compile
it; otherwise, or after `setAcceleration(false)`, the plain JavaScript path runs and gives the same answers (checked to
1e-12 for palettes and colour conversion and 1e-9 for transfer by `js/parity.mjs`).

## Colour spaces

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| sRGB to CIELAB (D65) | `rgb_to_lab` | `rgbToLab` | no | Python takes any shape `(..., 3)` and keeps float32 as float32 (faster, within about 1e-3 in Lab); JavaScript takes a flat `Float64Array` of RGB triples. The kernels have an `rgbToLab`, but it is only used inside `transfer`: on its own it was slower than JavaScript (see the comment above `rgbToLab` in `palette.js`). |
| CIELAB to sRGB, clip or gamut-map | `lab_to_rgb(lab, gamut="clip"\|"map")` | `labToRgb(lab, gamut)` | yes | Same algorithm (CSS Color 4 gamut mapping in OKLCh). |
| sRGB to and from OKLab | `rgb_to_oklab`, `oklab_to_rgb` | — | — | JavaScript uses OKLab internally (gamut mapping, `chooseK`, `readable`, `harmonies`) but does not export it. |
| Display P3 | `to_display_p3`, `from_display_p3` | — | — | |
| Wide-gamut pictures | `WideImage` | — | — | JavaScript works in sRGB only: values are clipped to [0, 1]. |
| CIE 1931 chromaticity | `chromaticity` | — | — | |
| CAM16-UCS | `lab_to_cam16_ucs` | — | — | |

## Palettes

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| Dominant colours | `palette(img, k, space, seed, sample, vivid, gamut, method)` | `palette(rgb, k, seed, alpha, vivid, locked)` | yes (k-means, Lab to RGB) | JavaScript clusters in CIELAB only (no `space="oklab"\|"rgb"`), in sRGB only (no `gamut="p3"`), with a fixed sample of 6000 pixels (60000 with `vivid`), and has no `method=` clustering plugins. JavaScript only: `locked` colours kept exactly. Python reads transparency from an RGBA picture; JavaScript takes it as a separate `alpha` array. Returns `(colours, shares)` arrays in Python, `{colours, shares}` in JavaScript. |
| Palette object (from an image, hex codes, a file; sort, export, save, transfer, plan) | `Palette` | — | — | |
| How many colours (`k="auto"`) | `choose_k(img, k_max, distinct, min_share, seed, sample)` | `chooseK(rgb, seed, alpha)` | yes (k-means) | JavaScript has Python's defaults fixed (12, 0.06, 0.01, 6000). |
| k-means | `kmeans(x, k, iters, seed, init, restarts)` | `kmeans(x, k, {iters, seed, fixed, restarts})` | yes | Python has `init="random"`; JavaScript has `fixed` centres. Python returns `(centres, labels, inertia)`, JavaScript `{centres, labels, inertia}`. |
| Random sample of pixels | — (internal) | `samplePixels(rgb, n, seed, alpha)` | no | |
| Seeded random numbers | — (NumPy's `default_rng`) | `rng(seed)` | no | Different generators: **the same seed does not give the same sample or clusters in the two**. See [Tolerances](#tolerances-between-the-two). |

## Repainting

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| Colour transfer | `transfer(target, source_colours, k, seed, smooth, strength, source_shares, match, lightness, gamut, mask, spatial, plan_on, strictness, fraction, threads)` | `transfer(rgb, h, w, colours, {smooth, seed, alpha, strength, shares, match, lightness, gamut, mask})` | yes (the final per-pixel pass, when `smooth` and the picture is at least 8 pixels on each side; k-means always) | JavaScript `match` is `"transport"`, `"sinkhorn"` or `"rank"`: no `"unbalanced"` (`strictness`), `"partial"` (`fraction`) or matching plugins. No `spatial`, `plan_on`, `k`, `threads`, or `gamut="p3"`. Python returns RGBA for an RGBA picture (alpha unchanged); JavaScript returns RGB only. |
| Transfer plans (plan once, apply many times, save and load) | `plan_transfer`, `TransferPlan`, `PlanFile`, `fit_plan`, `save_plan`, `load_plan`, `plan_to_dict`, `plan_from_dict` | — | — | |
| Selecting part of a picture | `colour_mask(img, colour, tolerance, softness)` | `colourMask(rgb, colour, tolerance, softness)` | no | |
| Posterise to a palette | `posterise(img, colours, dither, threads)` | `posterise(rgb, colours)` | no | No dithering (`"floyd-steinberg"`, `"bayer"`, `"blue-noise"`) in JavaScript. Python keeps alpha. |
| Edge-aware smoothing | `guided_filter(guide, p, r, eps)` | `boxMean(a, h, w, ch, r)` | no | Not the same function: `boxMean` is the box filter the guided filter is built from; JavaScript's guided filter is internal to `transfer`. |
| Optimal transport plan | `transport_plan(a, b, cost, method, reg, reg_m, mass)` | `transportPlan(a, b, cost, {method, reg})` | no | JavaScript has `"exact"` and `"sinkhorn"`; no `"unbalanced"` or `"partial"`. JavaScript's Sinkhorn does not shift negative costs to zero first (Python's does), so give it non-negative costs. |
| Video and animation (one plan for many frames, scene cuts) | `transfer_frames`, `transfer_animation`, `plan_scenes`, `scene_cuts`, `temporal_flicker` | — | — | |

## Contrast and harmony

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| WCAG relative luminance | `relative_luminance(colours)` | `luminance(c)` | no | Python broadcasts over `(..., 3)`; JavaScript takes one colour. |
| WCAG contrast ratio | `contrast_ratio(a, b)` | `contrastRatio(a, b)` | no | Python broadcasts. |
| Contrast of every pair | `contrast_table(colours)` | — | — | |
| Black or white text | `best_text_colour(bg)` | `bestTextColour(bg)` | no | |
| Most contrast reachable | `best_contrast(bg)` | `bestContrast(bg)` | no | |
| Nearest readable colour | `readable(colour, bg, ratio, strict)` | `readable(colour, bg, ratio, {strict})` | no | Rounding to 8 bits differs at exact halves (see [below](#known-differences-in-answers)); so can the search's end point at OKLCh lightness 1. With `strict`, Python raises `InvalidOptionError` (a `ValueError`), JavaScript a plain `Error`. |
| Round to 8 bits as exported | — (internal `_as_hex`) | `round8(c)` | no | |
| WCAG thresholds | — | `AA`, `AA_LARGE`, `AAA` | — | Python has the same values as `palette_thief.design.AA`, `AA_LARGE`, `AAA`, outside `__all__`. |
| Colour harmonies | `harmonies(colour)` | `harmonies(colour)`, `HARMONIES` | no | Same five harmonies in OKLCh. |

## Export

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| Hex code | `to_hex(colour)` | `toHex(c)` | no | Rounding at exact halves differs (see [below](#known-differences-in-answers)). Python gamut-maps a colour of a wide palette (`WideImage`) to the nearest sRGB hex; JavaScript clips every colour. |
| Text formats | `export(colours, shares, fmt, name)`, `FORMATS` | `exportPalette(colours, shares, fmt, name)`, `FORMATS` | no | Same eight formats (`hex`, `css`, `scss`, `tailwind`, `json`, `gpl`, `svg`, `tokens`). Python only: Display P3 values for a wide palette (`json`, `tokens`, and a `@media (color-gamut: p3)` block in `css`), and cleaning of awkward names (a `css`/`scss` name becomes a valid identifier, `gpl` names lose line breaks, `svg` titles lose control characters); JavaScript writes the name as given. |
| Adobe Swatch Exchange | `to_ase(colours, name)` | `toAse(colours, name)` | no | |
| Palette and hue-wheel diagrams | `gamut_svg`, `hue_wheel_svg` | — | — | |

## Files

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| Reading pictures (anything Pillow reads; 16-bit PNG and TIFF at full precision; CMYK; Radiance `.hdr` with tone mapping; demo scenes) | `load_image` | — | — | JavaScript takes decoded pixels (the browser app reads files with the browser's decoders). |
| ICC colour management | `to_srgb`, and `load_image` (embedded profiles) | — | — | |
| Writing pictures (8 or 16 bits) | `save_image` | — | — | |
| Animations and folders of frames | `load_frames`, `iter_frames`, `save_frames`, `frame_info` | — | — | |

## Measuring

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| CIEDE2000 | `ciede2000` | — | — | |
| Colour difference (`colour_difference`: CIE76, CIE94, CMC, CIEDE2000, CAM16-UCS) | `colour_difference`, `delta_e`, `picture_difference` | — | — | |
| Palette quality | `quantisation_error`, `sliced_wasserstein`, `gamut_clipping` | — | — | |
| Colour-vision deficiency | `simulate_cvd`, `cvd_matrix`, `cvd_confusions`, `CvdPair` | — | — | |

## Errors, warnings and the runtime

| Feature | Python | JavaScript | WASM | Differences |
| --- | --- | --- | --- | --- |
| Error types | `PaletteThiefError` and its subclasses `InvalidImageError`, `InvalidOptionError`, `InvalidPaletteError`, `MissingFileError`, `PlanFormatError`, `PluginError`, `UnreadableFileError`, `UnsupportedFormatError` | — | — | JavaScript throws plain `Error`s. |
| Warnings and strict reading | `PaletteThiefWarning`, `StrictModeError` | — | — | |
| Version | `__version__` | — (read `package.json`) | — | Both are released with the same version number (`tools/check_versions.py`). |
| Which engine runs | — | `acceleration()`, `setAcceleration(enabled)` | — | Python is NumPy only; `transfer` and `posterise` take `threads=`. |
| Running off the main thread | — (`threads=`) | `createPaletteWorker`, `PaletteWorker`, `ARITY` (`palette-thief/async`) | as the function called | The worker has every function in `ARITY` as a promise (abort, progress, keyed requests). Same answers as on the main thread. |

## Known differences in answers

Where both sides have a feature, they follow the same steps, but these differences are real and known:

- **Rounding to 8 bits at exact halves.** Python's `round` and `np.round` round halves to even, JavaScript's
  `Math.round` rounds halves up. A channel whose value times 255 is exactly a half (for example `1/510`) gets a hex
  code one step apart: `to_hex([1/510, 0.5, 3/510])` is `#008002` in Python and `toHex` gives `#018002` in
  JavaScript. The same rounding is used by `readable`'s 8-bit check and `round8`.
- **The OKLCh lightness 1 edge.** A colour with lightness exactly 1 and some chroma is outside the sRGB gamut. Mapping it
  back, Python gives a near-white tint and JavaScript, for some hues, white: the two compute the inverse OKLab
  matrices separately (NumPy's `inv`, JavaScript's `invert3`), and the round trip lands on either side of lightness 1,
  where the gamut mapping turns anything lighter than white into white. It can change which end `readable` searches
  from in rare cases.
- **Random numbers.** The generators differ, so palettes and transfers of pictures with ambiguous clusters differ
  between the two (by up to 1.5 CIEDE2000, checked); with unambiguous clusters palettes agree to 1e-9 and transfers to
  1e-6.
- **Last bits of powers and cube roots** differ between JavaScript engines and between NumPy builds (CPU, SIMD path),
  which is why exact comparisons use small tolerances.

## Tolerances between the two

What `tests/fixtures/parity.json` requires of both sides (checked by `tests/test_fixtures.py` and `js/parity.mjs`):

| Case | Tolerance |
| --- | --- |
| sRGB to Lab, Lab to sRGB (clip and map), contrast, `readable`, harmonies | 1e-9 |
| Exact transport plans | 1e-10 |
| Sinkhorn plans | 1e-6 |
| `boxMean`, `posterise` | 1e-12 |
| Palettes of pictures with few colours | 1e-9 |
| Transfers of pictures with unambiguous clusters, masked transfer | 1e-6 |
| `colourMask` | 1e-5 |
| Exports (text and ASE) | identical |
| Palettes and transfers drawn with different random numbers | 1.5 CIEDE2000 (palette: worst colour; transfer: mean) |

