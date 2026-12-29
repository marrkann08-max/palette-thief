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

## What it does

- **Palettes that look right.** k-means++ in CIELAB, where equal distances look equally different. `k="auto"` picks as many colours as a person would tell apart; `vivid` lets a small red flower in a green field win a slot; one palette can come from a whole set of pictures.
- **Recolouring that keeps the picture.** Colours are paired by exact **optimal transport**, weighted by how much of each picture they cover; shifts are smoothed by an edge-aware guided filter so grain isn't amplified; colours a screen can't show are **gamut-mapped** (CSS Color 4) instead of clipped, so hues don't turn.
- **Repaint just part of a picture** (`--only '#3a7bd5'`, or click it in the browser), and **video without flicker**: one plan for every frame of a GIF, WebP or folder of frames.
- **Design tools.** A WCAG 2.2 contrast grid with the nearest readable colour for each failing pair, colour harmonies in OKLCh, and exports for **CSS, Tailwind, SCSS, W3C design tokens (for Tokens Studio, Style Dictionary), Adobe ASE, GIMP and SVG**.
- **Everywhere you work.** A Python library, a command line, a drag-and-drop window, an **installable offline browser app** with a palette editor, a **JavaScript package** and a **GitHub Action**: the same algorithms, tested against each other.
- **Colour-managed.** Pictures with an embedded ICC profile (Display P3 from phones, Adobe RGB, CMYK) are converted to sRGB first, so their colours are measured as they look.
- **Evidence, not adjectives.** Every claim here comes from a reproducible [benchmark](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md) on 1,000 public-domain and CC0 photos, 900 of them held out from all tuning, against eleven other methods (six for palettes, five for recolouring), with paired significance tests, effect sizes, an ablation of every part, and a list of where other methods win.

## Install

```sh
pip install palette-thief
```

Python 3.10 or newer, on Windows, macOS or Linux. The only dependencies are NumPy and Pillow. For the drag-and-drop window, install the `app` extra: `pip install "palette-thief[app]"`. In JavaScript: `npm install palette-thief` ([js/](https://github.com/marrkann08-max/palette-thief/blob/main/js/README.md)).

## Command line

```sh
# Print a photo's main colours as swatches: as many as a person would tell apart
palette-thief extract sunset.jpg -k auto

# Let small, striking colours (a red door, a yellow sign) into the palette
palette-thief extract photo.jpg --vivid 1

# Save 8 colours as CSS variables, design tokens or an Adobe swatch file (the format follows the extension)
palette-thief extract sunset.jpg -k 8 -o colours.css --name sunset
palette-thief extract sunset.jpg -o brand.tokens.json --name brand
palette-thief extract sunset.jpg -o sunset.ase

# One palette for a whole photo series
palette-thief extract shoot/*.jpg --together -k 6 -f tailwind --name shoot

# Which palette colours can be read on which? (WCAG 2.2, with readable suggestions)
palette-thief contrast sunset.jpg -k 5

# Repaint a forest in the sunset's colours, keeping its shading
palette-thief transfer sunset.jpg forest.jpg -o forest-at-dusk.png

# Go halfway, or let lightness follow the sunset fully too (default 0.5 keeps most of the forest's shading)
palette-thief transfer sunset.jpg forest.jpg --strength 0.5 -o forest-half.png
palette-thief transfer sunset.jpg forest.jpg --lightness 1 -o forest-dark.png

# Repaint only the sky: the parts of the picture near a colour
palette-thief transfer sunset.jpg forest.jpg --only '#a9cfd8' --tolerance 20 -o sky-only.png

# Repaint an animation or a folder of frames, without flicker
palette-thief video sunset.jpg clip.gif -o clip-at-dusk.gif

# Repaint a whole folder (a bad file is reported and skipped; existing files are never overwritten without --force)
palette-thief transfer sunset.jpg photos/*.jpg -d repainted/

# Redraw the forest using only the sunset's colours, or open the drag-and-drop window
palette-thief posterise sunset.jpg forest.jpg -o forest-poster.png
palette-thief app
```

No photo to hand? Every image argument also accepts a built-in demo scene: `scene:sunset`, `scene:forest` or `scene:neon`.

```text
$ palette-thief extract scene:sunset -k 4
#342c5c  rgb( 52,  44,  92)   48.9%
#623d53  rgb( 98,  61,  83)   26.4%
#97594f  rgb(151,  89,  79)   21.7%
#f9d98a  rgb(249, 217, 138)    3.0%
```

In a colour terminal, each line also starts with a swatch.

| `--format` | Output | Picked for `-o` files ending in |
| --- | --- | --- |
| `hex` | one `#rrggbb` per line | `.txt` |
| `json` | hex, RGB and share of the picture for each colour | `.json` |
| `tokens` | W3C design tokens (DTCG): read by Tokens Studio for Figma, Style Dictionary and other token tools | `.tokens.json` |
| `css` | `:root { --name-1: #...; }` custom properties | `.css` |
| `scss` | `$name-1: #...;` variables | `.scss` |
| `tailwind` | `{ "name": { "1": "#..." } }` for `theme.extend.colors` | |
| `ase` | Adobe Swatch Exchange, for Photoshop, Illustrator, InDesign and Affinity | `.ase` |
| `gpl` | GIMP / Inkscape / Krita palette | `.gpl` |
| `svg` | a swatch strip, each colour as wide as its share | `.svg` |

Run `palette-thief COMMAND --help` for every option.

## Python

```python
from palette_thief import (colour_mask, contrast_ratio, export, harmonies, load_frames, load_image,
                           palette, plan_transfer, readable, save_frames, save_image, transfer)

sunset = load_image("sunset.jpg", max_side=1024)
colours, shares = palette(sunset, k="auto")   # RGB floats in [0, 1], sorted by share
print(export(colours, shares, "tokens", name="sunset"))

forest = load_image("forest.jpg")
save_image(transfer(forest, colours, source_shares=shares), "forest-at-dusk.png")

# Only the sky, fading out at its edges
sky = colour_mask(forest, [0.66, 0.81, 0.85], tolerance=20)
save_image(transfer(forest, colours, source_shares=shares, mask=sky), "sky-only.png")

# One plan, many pictures: consistent colours across a set, or a video without flicker
frames, info = load_frames("clip.gif")
plan = plan_transfer(frames, colours, source_shares=shares)
save_frames([plan.apply(f) for f in frames], "clip-at-dusk.gif", info)

# Is the first colour readable on the second? If not, the nearest colour that is.
if contrast_ratio(colours[0], colours[1]) < 4.5:
    colours[0] = readable(colours[0], colours[1], 4.5)
print(harmonies(colours[0])["triadic"])
```

Images are NumPy arrays of shape `(height, width, 3)`: floats in `[0, 1]`, or 8- or 16-bit integers, which are scaled. Grey `(height, width)` and RGBA `(height, width, 4)` work too. Transparent pixels are left out of the palette, and `posterise` and `transfer` keep the alpha channel (load with `load_image(path, alpha=True)`; the command line does this for you). A picture with *k* or fewer distinct colours, such as pixel art or a logo, gets exactly those colours back. Bad input (NaN, values outside `[0, 1]`, an empty array) raises a `ValueError` that says what is wrong. The [API reference](https://marrkann08-max.github.io/palette-thief/api/palette_thief.html) documents every public function; the public API is the names in `palette_thief.__all__`.

## GitHub Action

Turn a brand image into design tokens in any workflow:

```yaml
- uses: marrkann08-max/palette-thief@main
  id: palette
  with:
    image: assets/brand.jpg
    colours: auto              # or a number
    output: tokens/brand.tokens.json
    name: brand
- run: echo "Brand colours: ${{ steps.palette.outputs.colours }}"
```

`output`'s extension picks the format (`.tokens.json`, `.css`, `.json`, `.scss`, `.gpl`, `.ase`, `.svg`); `format`, `vivid` and `together` (one palette for several images) are optional.

## JavaScript

```js
import { palette, transfer, readable, exportPalette } from "palette-thief";

const { colours, shares } = palette(rgb, "auto");               // rgb: Float64Array of 0..1 triples
const out = transfer(rgb2, height, width, colours, { shares });
```

The same file runs the browser app, has TypeScript types, and is checked against the Python package by the test suite ([js/README.md](https://github.com/marrkann08-max/palette-thief/blob/main/js/README.md)).

## How it works

1. **Load** the picture in sRGB. A picture with an embedded colour profile (Display P3 from a phone, Adobe RGB from a camera, CMYK) is converted with LittleCMS through Pillow, as a browser would show it; read as plain numbers, a P3 orange would come out noticeably duller.
2. **Sample** 6,000 random pixels. That's plenty to find the main colours, and it's fast.
3. **Convert to CIELAB**, written out from the sRGB/D65 formulas. L is lightness, a is green↔red, b is blue↔yellow.
4. **k-means**, from scratch. It starts from *k* centres chosen by **k-means++**: the first at random, each next one with probability proportional to its squared distance from the nearest centre so far, so the starts spread out over the colours. Then it repeats: assign each pixel to its nearest centre, and move each centre to the mean of its pixels.
5. **Palette.** The centres, sorted by how many pixels they cover. With `k="auto"`, the picture is first clustered into 12 colours and the two closest are merged, again and again, while they are less than 0.06 apart in OKLab (about three just-noticeable differences); colours covering under 1% are dropped; what is left is *k*. k-means gives every pixel one vote, so a small red flower in a green field loses its slot to another shade of green. With `vivid` (0 to 1) the clustering sample is drawn with each pixel weighted by `(1 + chroma / 30) ** (4 * vivid)`, so striking colours win slots in proportion to how striking they are; shares are still counted on an unweighted sample, so they stay honest.
6. **Transfer.** Cluster the *target* picture into the same number of colours, then decide which palette colour each cluster becomes by solving an **optimal transport** problem: move the target's colours onto the palette's at the least total cost, where each side has the share of its picture that the colour covers. A sky that fills half the target can't all become a colour that covers 5% of the source, so it is shared out, and each cluster moves to the mean of the colours it receives. The cost is the Lab distance with lightness counted three times, so shading order mostly survives. `transport_plan` solves it exactly as a min-cost flow (successive shortest paths); the tests check it against SciPy's linear-programming solver. Each pixel then moves by its cluster's offset in Lab, blended softly between nearby clusters: hue and colourfulness all the way, lightness halfway by default (`--lightness`), because a photo's shading lives in its lightness and matching it fully can turn a bright sky dark. `--match rank` is 0.1's pairing, darkest with darkest.
7. **Smoothing.** On a noisy pixel the blend between clusters flickers, and a high-contrast palette turns that flicker into speckle. So the field of offsets goes through a **guided filter** (He, Sun and Tang, 2010) steered by the picture's own lightness: the offsets stay smooth across flat areas and grain, and change only at the picture's real edges. It runs on a copy at most 512 pixels across and is scaled back up (the *fast* guided filter, He and Sun, 2015), so a 10-megapixel photo takes about one second longer and no extra memory. `--no-smooth` turns it off.
8. **Gamut mapping.** Shifted colours can fall outside what a screen can show. Instead of clipping each RGB channel, which turns hues, they are brought in the way CSS Color 4 specifies: in OKLCh, keep lightness and hue and binary-search the chroma down to the gamut's edge, stopping early once a plain clip would be within a just-noticeable difference (0.02 in OKLab). `--gamut clip` turns it off.

Whole-image steps run in chunks, so large photos don't need large amounts of memory.

The [browser demo](https://marrkann08-max.github.io/palette-thief/) is a JavaScript port of the same steps ([`docs/palette.js`](https://github.com/marrkann08-max/palette-thief/blob/main/docs/palette.js)). The tests run it under Node and check it against the Python package: Lab conversion, posterise and every export format match exactly, and so do transport plans and repaints whenever both sides find the same clusters. On photos the two cluster with different random numbers, so their repaints differ by about 1 ΔE₀₀, as much as Python's own do between two seeds.

## Results

The short version. The [full report](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md) has every table, method and confidence interval, and the
[interactive benchmarks page](https://marrkann08-max.github.io/palette-thief/benchmarks.html) has the per-pair scores.
All of it comes from scripts in [`benchmarks/`](https://github.com/marrkann08-max/palette-thief/tree/main/benchmarks) on 1,000 public-domain and CC0 photos.
The numbers below are from the 900-photo test split, which was never used to tune anything (the defaults were tuned on the other 100).

![Colour distance against structure kept: the Palette Thief line lies above and to the left of the lines for Reinhard, histogram matching, Monge-Kantorovich, iterative distribution transfer and Chang et al. (2015) at every setting.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/tradeoff.svg)

- **Recolouring**: against Reinhard, histogram matching, Pitié's Monge-Kantorovich and iterative distribution transfer, and Chang et al.'s
  palette-based recolouring on 900 test pairs, Palette Thief keeps the best balance: no method is significantly better on colour distance
  and structure at once. At about the same structure kept (SSIM 0.94) its colours are 27–30% closer to the source's than Reinhard's or
  Monge-Kantorovich at 50% (6.0 against 8.6 and 8.2; Wilcoxon p < 1e-100, rank-biserial r ≥ +0.97), though Reinhard at 50% keeps
  slightly more structure and edges. The methods that get closer lose the most structure and add 21–45% more grain.
- **Where others win**: mostly on high-contrast photos, where the 50% blends keep a little more fine texture; see
  [where others win](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win).
- **Palettes**: slightly ahead of scikit-learn's k-means in Lab (5.75 against 5.78; significant on 900 photos but small, r = +0.18), and
  11–27% less error than Pillow's octree and median cut and colorthief. With `vivid=1`, the colours people notice first are matched 29%
  better than by default.
- **How many colours**: `k="auto"` finds the right number on 95% of test pictures, against 35% for the usual elbow method.
- **Colours a screen can't show**: gamut mapping roughly halves how far hue and lightness move on those pixels.
- **Video**: one plan for the whole clip removes the flicker that repainting each frame adds (4.42 → 3.22; the input itself is 3.24).
- **Speed**: a palette takes about 0.1 s; a 12-megapixel transfer takes 3.5–6 s on a laptop CPU, depending on what else it is running.
- **Which parts matter**: optimal transport is the biggest single gain; see the [ablation](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#real-photographs).

Paired comparisons on the test split (r > 0 favours Palette Thief; bold where the Holm-corrected p < 0.05; "a–b" is wins–losses for Palette Thief):

<!-- photos:headline -->
| Test split, 900 pairs: Palette Thief against | Colour distance to the source | Structure kept (SSIM) | Edges kept | Grain change |
| --- | --- | --- | --- | --- |
| Reinhard colour transfer | **r = -0.42**, 313–564, p 3e-26 | **r = +0.99**, 849–34, p 9e-143 | **r = +0.26**, 414–398, p 4e-10 | **r = +0.91**, 785–88, p 5e-122 |
| Reinhard at 50% | **r = +0.99**, 867–29, p 2e-143 | **r = -0.43**, 245–561, p 5e-27 | **r = -0.60**, 147–644, p 1e-52 | **r = +0.27**, 486–344, p 3e-11 |
| Lab histogram matching | **r = -0.91**, 88–802, p 5e-122 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.82**, 714–162, p 4e-99 |
| Lab histogram matching at 50% | **r = +0.82**, 729–142, p 6e-98 | **r = +0.97**, 834–35, p 5e-137 | **r = +1.00**, 884–9, p 5e-146 | **r = +0.35**, 501–354, p 3e-18 |
| Monge-Kantorovich linear (Pitié 2007) | **r = -0.84**, 135–741, p 4e-103 | **r = +0.99**, 883–12, p 2e-145 | **r = +0.76**, 663–171, p 1e-84 | **r = +0.89**, 761–111, p 9e-116 |
| Monge-Kantorovich linear at 50% | **r = +0.97**, 853–45, p 2e-139 | r = -0.02, 383–434, p 0.531 | **r = -0.19**, 286–481, p 9e-6 | **r = +0.25**, 474–375, p 1e-9 |
| Iterative distribution transfer (Pitié 2005) | **r = -0.97**, 16–884, p 1e-139 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.82**, 709–180, p 4e-100 |
| Iterative distribution transfer at 50% | **r = +0.56**, 603–268, p 7e-47 | **r = +1.00**, 898–2, p 3e-146 | **r = +1.00**, 899–0, p 7e-147 | **r = +0.41**, 508–354, p 2e-25 |
| Palette-based recolouring (Chang 2015) | **r = +0.86**, 770–118, p 2e-109 | **r = +0.80**, 763–131, p 2e-95 | **r = +0.99**, 880–14, p 6e-145 | **r = +0.43**, 558–316, p 2e-27 |
| Palette-based recolouring at 50% | **r = +1.00**, 896–4, p 7e-147 | **r = -0.46**, 306–560, p 6e-31 | **r = +0.64**, 651–179, p 6e-61 | **r = -0.27**, 325–527, p 2e-11 |
<!-- /photos:headline -->

**Limitations.**

- Transport counts lightness three times as heavily as hue and colourfulness, so shading order survives but a hue can still land somewhere unexpected when the palette's colour of matching brightness has a different hue.
- Clusters are global: a colour is matched the same way everywhere in the picture, not by what it shows. Sky-to-sky, skin-to-skin transfer would need a segmentation model, which this project leaves out to stay small, fast and dependency-free; `--only` and masks cover the cases where you know which part to change.
- Smoothing follows edges in lightness. Two neighbouring areas of equal lightness but different colour can blend slightly at their border.
- Transfer averages the colours a cluster receives, so a palette with many similar colours can come out a little flatter than the source.
- Everything is NumPy, with no compiled code or GPU. A 12-megapixel transfer takes about 3.5–6 seconds on a mid-range laptop CPU. The browser app works on copies up to 1,600 pixels across (3,200 for *Download large*).
- The photo benchmark's scores are formulas (CIEDE2000, sliced Wasserstein distance, SSIM, edge correlation), not people's judgements, and its photos are Commons "Quality images", which are sharper and better exposed than typical snapshots. The [blind preference study](https://marrkann08-max.github.io/palette-thief/study/) is ready for people's judgements, but **nobody has taken part yet, so there are no results**. Its [protocol](docs/study/PROTOCOL.md) fixes the hypotheses, exclusions, sample size (120 participants, from a power simulation) and analysis in advance; results will be added here once that many people have taken it (`python benchmarks/study.py answers/*.json`).

<!-- photos:study -->
<!-- /photos:study -->

## Development

```sh
git clone https://github.com/marrkann08-max/palette-thief.git
cd palette-thief
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[app]" --group dev
pytest
ruff check .
pyright
```

Continuous integration runs the tests on Linux and Windows for Python 3.10 to 3.14 on every push, and on macOS for 3.10 and 3.14 weekly. It also type-checks with Pyright, requires 90% test coverage, guards time and peak memory at 1 megapixel (`pytest -m perf`), installs the built wheel in a clean environment and tests that, audits dependencies with pip-audit, and drives the browser demo in Chromium with Playwright. Actions are pinned to commit SHAs and kept current by Dependabot. See [CONTRIBUTING.md](https://github.com/marrkann08-max/palette-thief/blob/main/CONTRIBUTING.md) to help, and [SECURITY.md](https://github.com/marrkann08-max/palette-thief/blob/main/SECURITY.md) to report a vulnerability. Pushing a `v*` tag builds the package, creates a GitHub release and publishes to PyPI. See [CHANGELOG.md](https://github.com/marrkann08-max/palette-thief/blob/main/CHANGELOG.md) for each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](https://github.com/marrkann08-max/palette-thief/blob/main/LICENSE) © 2026 Keshav Markan
