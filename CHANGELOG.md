# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A browser demo at https://marrkann08-max.github.io/palette-thief/: a JavaScript port of the palette, posterise and transfer steps, tested against the Python package under Node.
- `ciede2000` and `delta_e(..., formula="ciede2000")`, checked against Sharma, Wu and Dalal's 34 reference pairs.
- `guided_filter`, an edge-preserving smoother, in the public API.
- `transfer --no-smooth` (and `transfer(..., smooth=False)`) for the unsmoothed result.
- Transparency: transparent pixels are left out of palettes, and `posterise` and `transfer` keep the alpha channel. `load_image(..., alpha=True)` keeps it on load; the command line uses it, and JPEG output is flattened onto white.
- Grey, grey + alpha and 8- or 16-bit integer images are accepted.
- A benchmark on five public-domain and CC0 photographs against Pillow, colorthief, scikit-learn, Reinhard colour transfer and histogram matching, with speed and peak memory up to 12 megapixels (`benchmarks/photos.py`).

### Changed

- `transfer` smooths its colour shifts with a fast guided filter, so it no longer amplifies grain: 0.96× the original's on average instead of 1.61× (worst case 1.26× instead of 3.01×).
- The benchmark scores palettes with CIEDE2000 as well as CIE76, and measures grain after transfer.
- A picture with *k* or fewer distinct colours (pixel art, logos, tiny images) gets exactly those colours instead of an error; `extract` says so.
- NaN, out-of-range and empty images, and malformed palettes, raise a clear `ValueError`.
- Float images are no longer copied while they are checked, so `palette` needs about 2 MiB beyond the image at any size.
- The browser demo handles transparency and few-colour pictures the same way, and releases each uploaded file's object URL.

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
