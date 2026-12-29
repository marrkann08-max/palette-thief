# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Optimal-transport colour matching for `transfer`, now the default: target colours are paired with the palette in the amounts each picture uses them (`source_shares`, from `palette`). `transport_plan` solves the transport problem exactly as a min-cost flow, checked against SciPy's linear-programming solver, and the browser demo runs the same solver. `match="rank"` (`--match rank`) keeps 0.1's pairing by lightness rank.
- `lightness` (`--lightness`, and a slider in the demo): how far lightness follows the palette, from 0 to 1, default 0.5. Hue and colourfulness move all the way.
- Gamut mapping: `transfer` brings colours a screen can't show back into range keeping their lightness and hue, as CSS Color 4 specifies (`gamut="map"`, the default; `--gamut clip` and `gamut="clip"` keep 0.1's per-channel clipping). `lab_to_rgb(..., gamut="map")` does the same for any Lab colours, and the browser demo runs the same code. `benchmarks/gamut.py` measures it on the photo benchmark: about half the hue and lightness drift, on more than 9 in 10 pairs.
- `vivid` for `palette` (`--vivid`, and a slider in the demo): favours colourful pixels so small, striking colours get a slot; shares stay unweighted. The benchmark scores it on each photo's most colourful 2% of pixels.
- A trade-off chart in the README, drawn by the benchmark: colour distance against structure kept for every method at several settings.
- A browser demo at https://marrkann08-max.github.io/palette-thief/: a JavaScript port of the palette, posterise and transfer steps, tested against the Python package under Node.
- `ciede2000` and `delta_e(..., formula="ciede2000")`, checked against Sharma, Wu and Dalal's 34 reference pairs.
- `guided_filter`, an edge-preserving smoother, in the public API.
- `transfer --no-smooth` (and `transfer(..., smooth=False)`) for the unsmoothed result.
- Transparency: transparent pixels are left out of palettes, and `posterise` and `transfer` keep the alpha channel. `load_image(..., alpha=True)` keeps it on load; the command line uses it, and JPEG output is flattened onto white.
- Grey, grey + alpha and 8- or 16-bit integer images are accepted.
- `strength` (0 to 1) for `transfer`, as `--strength` on the command line and a slider in the browser demo, to keep more of the target's own colours.
- OKLab as a clustering space: `palette(..., space="oklab")` and `--space oklab`, checked against Ottosson's reference values.
- Batch processing: `extract`, `transfer` and `posterise` take several pictures and write them to a folder with `-d`. A file that fails is reported and skipped, and the exit code says whether any did.
- A benchmark on 100 public-domain and CC0 photographs from Wikimedia Commons (frozen in `benchmarks/photo_set.json`, each checked by SHA-256) against Pillow, colorthief, scikit-learn, Reinhard colour transfer and histogram matching, with bootstrap confidence intervals, a strength sweep, and speed and peak memory up to 12 megapixels. It writes the README's result tables itself.

### Changed

- `transfer` and `posterise` are about 3× faster on large photos (12 megapixels on the benchmark laptop: transfer 12.2 s → 4.5 s, posterise 6.7 s → 2.1 s). Lab conversions keep float32 input in float32 and compute only the branch each pixel needs; results stay within 1e-5.
- `transfer` moves colours much closer to the source's than 0.1 did while keeping more of the picture's structure (see the README's recolouring results). For 0.1's look, use `match="rank", lightness=1`.
- `transfer` smooths its colour shifts with a fast guided filter, so it no longer amplifies grain: 0.96× the original's on average instead of 1.61× (worst case 1.26× instead of 3.01×).
- The benchmark scores palettes with CIEDE2000 as well as CIE76, and measures grain after transfer.
- A picture with *k* or fewer distinct colours (pixel art, logos, tiny images) gets exactly those colours instead of an error; `extract` says so.
- NaN, out-of-range and empty images, and malformed palettes, raise a clear `ValueError`.
- Float images are no longer copied while they are checked, so `palette` needs about 2 MiB beyond the image at any size.
- The browser demo handles transparency and few-colour pictures the same way, and releases each uploaded file's object URL.
- The browser demo decodes and shrinks uploads in its worker, so a 48-megapixel photo no longer freezes the page: the longest pause went from 833 ms to 17 ms.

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

[Unreleased]: https://github.com/marrkann08-max/palette-thief/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/marrkann08-max/palette-thief/releases/tag/v0.1.0
