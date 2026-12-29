# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A 68-second video of how it works (`docs/media/palette-thief.mp4`, on the site and linked from the README), made with Remotion in `video/` from data the real algorithm computes (`tools/video_data.py`), with an original soundtrack made in code (`tools/soundtrack.py`).
- Colour management: pictures with an embedded ICC profile (Display P3 from phones, Adobe RGB and ProPhoto from cameras, CMYK) are converted to sRGB when loaded (`to_srgb`), so their colours are measured as they look instead of coming out dull or shifted. The browser app already gets this from the browser.
- `palette(img, k="auto")`, `choose_k` and `-k auto`: as many colours as a person would tell apart (cluster into 12, merge colours closer than 0.06 in OKLab, drop those under 1%). On test pictures with a known number of colours it is exactly right 95% of the time, against 35% for the usual knee of the error curve (`benchmarks/auto_k.py`).
- `palette` accepts a list of pictures for one palette that suits a whole set; `extract --together`.
- `plan_transfer` and `TransferPlan`: decide how colours move once, then `apply` to any number of pictures. `transfer_frames`, `load_frames`, `save_frames` and the `video` command repaint animated GIF/WebP/PNG or a folder of frames with one plan, so colours don't flicker (`benchmarks/video.py`).
- `transfer(mask=...)` and `colour_mask`: repaint only part of a picture; `transfer --only COLOUR --tolerance D`.
- `palette_thief.design`: WCAG 2.2 `contrast_ratio`, `contrast_table`, `relative_luminance`, `best_text_colour`, `readable` (the nearest colour that reaches a contrast, changing only OKLCh lightness) and `harmonies` (OKLCh). The `contrast` command prints the grid and suggestions.
- Exports: W3C design tokens (`tokens`, `.tokens.json`) and Adobe Swatch Exchange (`to_ase`, `.ase`).
- The browser app: an editable palette (colour picker, lock, unlock all), auto size, a contrast grid with one-click fixes, harmonies, recolouring only a picked colour, design-token and ASE downloads, a large download (up to 3,200 px), pasting pictures, and offline use as an installable web app.
- A JavaScript package (`js/`, `npm install palette-thief` once published) with TypeScript types, and a GitHub Action (`action.yml`) that writes a palette from an image in any workflow.
- An API reference built from the docstrings (`docs/api/`) and a stated stability policy for the public API.
- A blind preference study (`docs/study/`) on photos from the held-out test split, with attention checks and a full trial log in its answer files, a pre-set protocol (`docs/study/PROTOCOL.md`), a power simulation (`benchmarks/study_power.py`) and its analysis (`benchmarks/study.py`: exclusions, Wilson intervals, Bradley–Terry with a participant bootstrap, sign tests with Holm's correction, position bias, Krippendorff's alpha). No one has taken part yet, so there are no results.
- Benchmark: two more established recolouring methods (Pitié's iterative distribution transfer and the linear Monge-Kantorovich transfer), an edges-kept score, an ablation of each part of the default, and every per-pair score in `docs/results.json`.
- A logo, app icons and a social preview card (`tools/brand.py`).
- Engineering: Pyright type checking, 90% coverage required, performance guards (`pytest -m perf`), the built wheel tested in a clean environment, pip-audit, Dependabot, actions pinned to commit SHAs, browser end-to-end tests with Playwright, CONTRIBUTING.md and SECURITY.md.
- Gamut mapping: `transfer` brings colours a screen can't show back into range keeping their lightness and hue, as CSS Color 4 specifies (`gamut="map"`, the default; `--gamut clip` and `gamut="clip"` keep 0.1's per-channel clipping). `lab_to_rgb(..., gamut="map")` does the same for any Lab colours, and the browser demo runs the same code. `benchmarks/gamut.py` measures it on the photo benchmark: about half the hue and lightness drift, on more than 9 in 10 pairs.
- Optimal-transport colour matching for `transfer`, now the default: target colours are paired with the palette in the amounts each picture uses them (`source_shares`, from `palette`). `transport_plan` solves the transport problem exactly as a min-cost flow, checked against SciPy's linear-programming solver, and the browser demo runs the same solver. `match="rank"` (`--match rank`) keeps 0.1's pairing by lightness rank.
- `lightness` (`--lightness`, and a slider in the demo): how far lightness follows the palette, from 0 to 1, default 0.5. Hue and colourfulness move all the way.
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

- The README now gives a short summary of the results; every table, method and confidence interval moved to [BENCHMARKS.md](BENCHMARKS.md), which the benchmark scripts write. Benchmark times are medians, so one photo timed while the computer slept can't swamp them.
- The command never overwrites an existing file unless `--force`, and never writes over one of its input pictures; in a batch, existing outputs are reported and skipped. The window saves to the first free `palette_thief-N.png`.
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
