# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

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

[0.1.0]: https://github.com/marrkann08-max/palette-thief/releases/tag/v0.1.0
