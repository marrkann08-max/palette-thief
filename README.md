<p align="center"><img src="https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/logo.svg" width="88" height="88" alt=""></p>

<h1 align="center">Palette Thief</h1>

<p align="center"><b>Steal the colours of one picture. Repaint another.</b><br>
Perceptual palettes, optimal-transport colour transfer, contrast checking and design tokens: in Python, on the command line, in your browser and in JavaScript.</p>

<p align="center">
<a href="https://marrkann08-max.github.io/palette-thief/"><b>Try it in your browser →</b></a> ·
<a href="https://marrkann08-max.github.io/palette-thief/media/palette-thief.mp4">Watch the 68-second video</a> ·
<a href="https://marrkann08-max.github.io/palette-thief/api/palette_thief.html">API reference</a> ·
<a href="https://marrkann08-max.github.io/palette-thief/benchmarks.html">Interactive benchmarks</a> ·
<a href="https://github.com/marrkann08-max/palette-thief/blob/main/CHANGELOG.md">Changelog</a>
</p>

<p align="center">
<a href="https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml"><img src="https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="https://pypi.org/project/palette-thief/"><img src="https://img.shields.io/pypi/v/palette-thief" alt="PyPI"></a>
<a href="https://pypi.org/project/palette-thief/"><img src="https://img.shields.io/pypi/pyversions/palette-thief" alt="Python versions"></a>
<a href="https://github.com/marrkann08-max/palette-thief/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence"></a>
</p>

![Each row: a photo and its 6 colours, a second photo, that photo repainted in the first one's colours, and redrawn with only those 6 colours.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/photos.jpg)

<sub>Photos: coffee by Rachel Michetti (CC0); Eileen Collins, NASA (public domain); Chelsea the cat by Stefan van der Walt (CC0); Hubble eXtreme Deep Field, NASA (public domain); DSCOVR launch, SpaceX (public domain). All via scikit-image.</sub>

On 900 held-out photo pairs, its repaints are **27–30% closer to the source's colours** than Reinhard's or Monge-Kantorovich's at 50% strength, which keep about the same structure, and no method tested beats it on colour and structure at once ([benchmarks](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#headline); [where others win](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win)). These are measurements, not yet people's preferences: the [blind study](https://marrkann08-max.github.io/palette-thief/study/) is open.

![Colour distance against structure kept: the Palette Thief line lies above and to the left of the lines for Reinhard, histogram matching, Monge-Kantorovich, iterative distribution transfer and Chang et al. (2015) at every setting.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/tradeoff.svg)

## Quick start

```sh
pip install palette-thief          # Python 3.10+ on Windows, macOS or Linux; needs only NumPy and Pillow
pip install "palette-thief[app]"   # adds the drag-and-drop window
npm install palette-thief          # the JavaScript package
```

```python
from palette_thief import load_image, palette, transfer, save_image

colours, shares = palette(load_image("sunset.jpg"), k="auto")      # as many colours as a person would tell apart
forest = load_image("forest.jpg")
save_image(transfer(forest, colours, source_shares=shares), "forest-at-dusk.png")
```

Or on the command line: `palette-thief transfer sunset.jpg forest.jpg -o forest-at-dusk.png`. No photo to hand? Every image argument also accepts a built-in scene: `scene:sunset`, `scene:forest` or `scene:neon`.

## What it does

- **Palettes that look right.** k-means++ in CIELAB, where equal distances look equally different. `k="auto"` picks as many colours as a person would tell apart; `vivid` lets a small red flower in a green field win a slot.
- **Recolouring by optimal transport.** Colours are paired by how much of each picture they cover, so a sky that fills half the picture can't all become a colour that covers 5% of the source. Shifts are smoothed along edges so grain isn't amplified, and colours a screen can't show are gamut-mapped (CSS Color 4), not clipped. Masks, one picked colour, or each area on its own.
- **Video, wide gamut, high precision.** One plan per clip or per scene, so colours don't flicker; Display P3, ICC profiles, 16-bit PNG and HDR.
- **Design tools.** A WCAG 2.2 contrast grid that suggests the nearest readable colour, OKLCh harmonies, colour-blindness checks, posterising with dithering, and exports for **CSS, Tailwind, SCSS, W3C design tokens, Adobe ASE, GIMP and SVG**.
- **Everywhere you work.** A Python library, a command line, a drag-and-drop window, a private [offline browser app](https://marrkann08-max.github.io/palette-thief/), a **JavaScript package** (WebAssembly SIMD) that gives the Python package's answers, and a **GitHub Action**.
- **Checked, not just tested.** More than 1,100 tests, including fuzzing of every file reader and property tests of every documented guarantee; each algorithm compared with an established implementation; nightly mutation testing; and CI gates on the public API, speed and memory.

## Command line

```sh
palette-thief extract sunset.jpg -k auto                       # print the main colours as swatches
palette-thief extract sunset.jpg -o brand.tokens.json          # design tokens, CSS, ASE...: the extension picks
palette-thief contrast sunset.jpg -k 5                         # which colours are readable on which (WCAG 2.2)
palette-thief transfer sunset.jpg forest.jpg -o dusk.png       # repaint the forest in the sunset's colours
palette-thief video sunset.jpg clip.gif -o clip-at-dusk.gif    # an animation, without flicker
palette-thief posterise sunset.jpg forest.jpg --dither blue-noise -o poster.png
palette-thief app                                              # the drag-and-drop window
```

The [guide](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#command-line) has every task (masks, matching options, wide gamut, 16-bit, folders, colour-blindness, gamut diagrams) and the [export formats](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#export-formats); `palette-thief COMMAND --help` lists every option.

## Python

```python
from palette_thief import Palette, contrast_ratio, load_image, readable

p = Palette.from_image("sunset.jpg", colours="auto")   # colours, shares and where they came from
p.save("sunset.tokens.json")                           # any export format, by extension

forest = load_image("forest.jpg")
plan = p.plan(forest)                                  # decide how colours move once...
plan.save("forest.plan.json")                          # ...keep it, exact to the bit...
out = plan.apply(forest)                               # ...and apply it to any number of pictures

if contrast_ratio(p.colours[0], p.colours[1]) < 4.5:   # the nearest colour that is readable
    fixed = readable(p.colours[0], p.colours[1], 4.5)
```

Images are NumPy arrays (floats in `[0, 1]`, or 8- or 16-bit integers; grey, RGB or RGBA). The [guide](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#python) covers masks, matching options, video, dithering, wide gamut, colour vision, resource limits for untrusted files, errors and plugins; the [API reference](https://marrkann08-max.github.io/palette-thief/api/palette_thief.html) documents every public function.

## JavaScript

```js
import { palette, transfer, exportPalette } from "palette-thief";

const { colours, shares } = palette(rgb, "auto");               // rgb: Float64Array of 0..1 triples
const out = transfer(rgb2, height, width, colours, { shares });
```

WebAssembly SIMD where the runtime has it, TypeScript types, and a promise-based worker API (`palette-thief/async`). See [js/README.md](https://github.com/marrkann08-max/palette-thief/blob/main/js/README.md) and [what the port covers](https://github.com/marrkann08-max/palette-thief/blob/main/docs/COMPATIBILITY.md).

## Browser app

[marrkann08-max.github.io/palette-thief](https://marrkann08-max.github.io/palette-thief/) runs entirely in the page and works offline once visited. Drop or paste two pictures; edit and lock palette colours; fix contrast in one click; recolour just a picked colour; undo and redo; compare before and after with a slider; download (or share, on a phone) at any size; save your settings. It is checked with axe-core at desktop and phone sizes and runs under a strict Content Security Policy.

## GitHub Action

```yaml
- uses: marrkann08-max/palette-thief@main
  with:
    image: assets/brand.jpg
    output: tokens/brand.tokens.json
```

More options are in the [guide](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#github-action).

## How it works

1. **Load** the picture, converting an embedded colour profile so colours are measured as they look.
2. **Sample** 6,000 pixels, convert them to **CIELAB** and cluster them with **k-means++** (with `k="auto"`, into 12, then merge colours closer than about three just-noticeable differences).
3. **Match** the target's clusters to the palette by **optimal transport**, counting lightness three times so shading order mostly survives.
4. **Move** each pixel by a soft blend of nearby clusters' offsets, **smoothed** by a guided filter so they change only at real edges.
5. **Gamut-map** colours a screen can't show, the CSS Color 4 way: keep lightness and hue, reduce chroma.

In depth:

- [REPORT.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/REPORT.md): the equations, complexity, verification and limitations of every step.
- [ARCHITECTURE.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/ARCHITECTURE.md): the modules, their dependency rules, and how the two ports are kept in step.
- [GUARANTEES.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUARANTEES.md): what the library promises, and the test behind each promise.
- [COMPATIBILITY.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/COMPATIBILITY.md): Python and JavaScript side by side, and saved-file compatibility.
- [THREAT_MODEL.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/THREAT_MODEL.md) and [SECURITY.md](https://github.com/marrkann08-max/palette-thief/blob/main/SECURITY.md): untrusted files and how they are handled.
- [RELEASING.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/RELEASING.md): how releases are built, signed, published and rolled back.

## Results

On 1,000 public-domain and CC0 photos, reported on the 900 never used for tuning. [BENCHMARKS.md](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#headline) has every table, method and confidence interval, and the [interactive benchmarks page](https://marrkann08-max.github.io/palette-thief/benchmarks.html) has the per-pair scores.

- **Recolouring**: against Reinhard, histogram matching, Monge-Kantorovich, iterative distribution transfer and Chang et al.'s palette-based recolouring, no method is significantly better on colour distance and structure at once; at the same structure kept, colours are 27–30% closer to the source's. Others win mostly on high-contrast photos ([where others win](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win)).
- **Palettes**: slightly ahead of scikit-learn's k-means in Lab (small but significant), and 11–27% less error than Pillow's octree and median cut and colorthief.
- **How many colours**: `k="auto"` finds the right number on 95% of test pictures, against 35% for the elbow method.
- **Video**: one plan per clip removes the flicker that repainting each frame adds (4.42 → 3.22; the input itself is 3.24).
- **Speed**: a palette takes about 0.1 s; a 12-megapixel transfer about 2 s on an 8-core laptop, 4.7 s on one core ([scaling](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#scaling-to-4k-8k-and-long-animations)).

## Limitations

- **No human judgements yet.** The photo benchmark's scores are formulas (CIEDE2000, sliced Wasserstein distance, SSIM, edge correlation), and its photos are Commons "Quality images", which are sharper and better exposed than typical snapshots. The [blind preference study](https://marrkann08-max.github.io/palette-thief/study/) is ready, but **nobody has taken part yet, so there are no results**. Its [protocol](docs/study/PROTOCOL.md) fixes the hypotheses, exclusions, sample size (120 participants, from a power simulation) and analysis in advance; results will be added here once that many people have taken it (`python benchmarks/study.py answers/*.json`).
- Transport counts lightness three times as heavily as hue and colourfulness, so shading order survives but a hue can still land somewhere unexpected when the palette's colour of matching brightness has a different hue.
- The method does not know what things are: a colour is matched the same way everywhere unless `spatial`, a mask or `--only` separates it. Sky-to-sky, skin-to-skin transfer would need a segmentation model, which this project leaves out to stay small and dependency-free.
- On high-contrast photos the guided-filter smoothing softens a little fine texture; there some other methods' 50% blends keep slightly more (see [where others win](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win)).
- Smoothing follows edges in lightness, so two neighbouring areas of equal lightness but different colour can blend slightly at their border. Transfer averages the colours a cluster receives, so a palette with many similar colours can come out a little flatter than the source.
- Everything is NumPy, with no compiled code or GPU. A 12-megapixel transfer takes about 2 seconds on an 8-core laptop (pictures from 4 megapixels are repainted on all cores; 4.7 seconds on one), and an 8K one about 13 seconds on one core and 855 MiB beyond the input. The browser app previews at up to 1,600 pixels across; full-size downloads are limited by the browser's memory.
- `transfer_animation` streams one frame at a time: writing a folder of frames, 1,000 frames at 720p peaked at 123 MiB, about the same as 100 (119 MiB). With a GIF in and out, peak memory still grew with length (52 MiB for 100 frames of 320 × 180, 108 MiB for 1,000), and an animated PNG output gathers its 8-bit frames before writing.
- The JavaScript port does not have spatial matching, unbalanced or partial transport, dithering, wide gamut or scene detection; those are Python only.
- HDR pictures are read and tone-mapped to a normal display range; results are written as ordinary (8- or 16-bit) pictures, not HDR.

<!-- photos:study -->
<!-- /photos:study -->

## Development

```sh
git clone https://github.com/marrkann08-max/palette-thief.git
cd palette-thief
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[app]" --group dev
pytest && ruff check . && pyright
```

CI runs the tests on Linux, Windows and macOS for Python 3.10 to 3.14, drives the browser app in Chromium, Firefox and WebKit, compares every algorithm with an established implementation and the two ports with each other, requires 91.5% coverage (branches included), and gates every push on speed, memory and the public API. [CONTRIBUTING.md](https://github.com/marrkann08-max/palette-thief/blob/main/CONTRIBUTING.md) has the details and how to help, [MUTATION.md](https://github.com/marrkann08-max/palette-thief/blob/main/MUTATION.md) the mutation-testing results, and [CHANGELOG.md](https://github.com/marrkann08-max/palette-thief/blob/main/CHANGELOG.md) each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](https://github.com/marrkann08-max/palette-thief/blob/main/LICENSE) © 2026 Keshav Markan
