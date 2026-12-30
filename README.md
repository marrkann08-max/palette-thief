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

## Highlights

- **Recolouring by exact optimal transport.** The target's colours are paired with the palette's by solving a transport problem, weighted by how much of each picture every colour covers, so a sky that fills half the picture can't all become a colour that covers 5% of the source. Exact, entropic (Sinkhorn), unbalanced and partial transport are all built in and checked against [POT](https://pythonot.github.io/).
- **Tested on 900 held-out photo pairs.** On a 1,000-photo benchmark, with 900 photos never used for tuning, Palette Thief's default is 27–30% closer to the source's colours than Reinhard or Monge-Kantorovich at 50% strength, which keep about the same structure (6.0 against 8.6 and 8.2; Wilcoxon p < 1e-100, rank-biserial r ≥ +0.97). No published method was significantly better on colour distance and structure at once. Where other methods do win, that is [listed too](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win).
- **Wide gamut and high precision.** Display P3 palettes and repaints, ICC matrix profiles read in floating point, 16-bit PNG in and out, Radiance HDR in, and CSS `color(display-p3 ...)` exports.
- **Video.** One plan for a whole clip, so colours don't flicker; scene-cut detection with one plan per scene; long animations streamed one frame at a time.
- **In the browser too.** An [installable offline app](https://marrkann08-max.github.io/palette-thief/) runs a JavaScript port of the same algorithms, with WebAssembly SIMD kernels, a worker pool and a promise-based worker API (`palette-thief/async`). Your pictures never leave the page.
- **Checked, not just tested.** More than 700 Python tests, including property tests of the documented guarantees and a corpus of hostile files; every algorithm compared with an established implementation (colour-science, scikit-image, POT, SciPy, scikit-learn); Python and JavaScript checked against one shared fixture file; nightly mutation testing and fuzzing; a recorded public API that CI keeps from breaking; and a performance gate that times every push against its base commit.

## What it does

- **Palettes that look right.** k-means++ in CIELAB, where equal distances look equally different. `k="auto"` picks as many colours as a person would tell apart; `vivid` lets a small red flower in a green field win a slot; one palette can come from a whole set of pictures.
- **Recolouring that keeps the picture.** Optimal-transport matching; shifts smoothed by an edge-aware guided filter so grain isn't amplified; colours a screen can't show **gamut-mapped** (CSS Color 4) instead of clipped, so hues don't turn. Optional spatially aware matching, so a sky and its reflection can take different colours.
- **Part of a picture** (`--only '#3a7bd5'`, a mask, or a click in the browser), planned from just that part if you like.
- **Posterise with dithering** in CIELAB: Floyd-Steinberg, Bayer or blue noise.
- **Design tools.** A WCAG 2.2 contrast grid with the nearest readable colour for each failing pair (checked on the hex code you will export), colour harmonies in OKLCh, and exports for **CSS, Tailwind, SCSS, W3C design tokens, Adobe ASE, GIMP and SVG**.
- **Everywhere you work.** A Python library, a command line, a drag-and-drop window, the browser app, a **JavaScript package** and a **GitHub Action**.
- **Colour-managed.** Pictures with an embedded ICC profile (Display P3 from phones, Adobe RGB, CMYK) are converted first, so their colours are measured as they look. A picture that can only be read approximately says so with a warning, or is refused with `strict=True`.
- **Colour science.** See a picture or a palette as people with colour-blindness do (Machado et al. 2009) and find the palette colours they would confuse; CIE94, CMC, CIEDE2000 and CAM16-UCS colour differences; four chromatic adaptation transforms for colour profiles; four tone-map operators for HDR; palettes drawn in the CIE 1931 diagram or on an OKLCh wheel. The CVD matrices, colour differences and adaptation transforms are checked against colour-science.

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

# How does a picture look with colour-blindness, and which palette colours become hard to tell apart?
palette-thief cvd sunset.jpg --type deutan -o sunset-deutan.png
palette-thief cvd sunset.jpg --check          # exit status 1 if any pair is confusable

# Draw the palette in the CIE 1931 chromaticity diagram, or on an OKLCh hue wheel (SVG)
palette-thief gamut sunset.jpg -o gamut.svg
palette-thief gamut sunset.jpg --wheel -o wheel.svg

# Redraw the forest using only the sunset's colours, or open the drag-and-drop window
palette-thief posterise sunset.jpg forest.jpg -o forest-poster.png
palette-thief app
```

Newer options, all on `transfer` (and most on `video`):

```sh
# Let the picture keep its own proportions of colour, or move only the part nearest the palette
palette-thief transfer sunset.jpg forest.jpg --match unbalanced --strictness 0.3 -o loose.png
palette-thief transfer sunset.jpg forest.jpg --match partial --fraction 0.6 -o near-only.png

# Match each area on its own, so one colour in two places can go two ways
palette-thief transfer sunset.jpg forest.jpg --spatial 1 -o regions.png

# Keep colours beyond sRGB (Display P3 in and out), or write a 16-bit PNG
palette-thief transfer sunset.jpg phone-photo.jpg --wide -o wide.png
palette-thief transfer sunset.jpg forest.jpg --depth 16 -o deep.png

# One plan per scene of a video, and a dithered poster
palette-thief video sunset.jpg clip.gif --scenes -o clip-at-dusk.gif
palette-thief posterise sunset.jpg forest.jpg --dither blue-noise -o poster.png
```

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

### Palette objects and saved plans

```python
from palette_thief import Palette, load_image, load_plan

p = Palette.from_image("sunset.jpg", colours=6)   # colours, shares, gamut and where they came from
p.save("sunset.tokens.json")                       # any export format, chosen by the extension
Palette.from_file("sunset.tokens.json").hex        # read back: the same hex codes

forest = load_image("forest.jpg")
plan = p.plan(forest, strength=0.8)                # decide how colours move, once
plan.save("forest.plan.json")                      # versioned JSON, exact to the bit, with the options used
load_plan("forest.plan.json").apply(forest)        # repaints exactly as the original plan does
```

`TransferPlan.load`, `to_dict`, `from_dict` and `TransferPlan.fit(picture, palette, ...)` do the same as methods, and `plan.options` says how a plan was made.

### Matching options

```python
p.transfer(forest, match="unbalanced", strictness=0.3)  # the palette's shares are a preference, not a rule
p.transfer(forest, match="partial", fraction=0.6)       # only the 60% cheapest to move changes colour
p.transfer(forest, match="sinkhorn")                    # entropic transport: softer blends
p.transfer(forest, spatial=1)                           # each connected area is matched on its own
p.transfer(forest, mask=sky, plan_on="mask")            # plan from the masked pixels only (sky: from colour_mask)
```

### Video, dithering, wide gamut

```python
from palette_thief import (iter_frames, posterise, save_image, scene_cuts, temporal_flicker,
                           transfer, transfer_animation)

scene_cuts(iter_frames("clip.gif"))               # [index of each new scene's first frame, ...]
transfer_animation("clip.gif", "out.gif", p.colours, p.shares, scenes=True)   # one frame in memory at a time

save_image(posterise(forest, p.colours, dither="floyd-steinberg"), "poster.png")   # or "bayer", "blue-noise"

wide = load_image("phone-photo.jpg", wide=True)   # a WideImage: colours beyond sRGB are kept
p3 = Palette.from_image("phone-photo.jpg", gamut="p3", wide=True)
save_image(transfer(wide, p3.colours, source_shares=p3.shares, gamut="p3"), "out.png")   # saved in Display P3
save_image(transfer(forest, p.colours), "deep.png", depth=16)                            # 16-bit PNG
```

`temporal_flicker(frames, repainted)` measures how much a repaint changes the still parts of a video.

### Colour vision, colour differences and gamut pictures

```python
from palette_thief import (colour_difference, cvd_confusions, gamut_svg, picture_difference, rgb_to_lab,
                           simulate_cvd, sliced_wasserstein, to_hex)

save_image(simulate_cvd(forest, "deutan"), "forest-deutan.png")   # or "protan", "tritan"; severity 0 to 1
for kind, pairs in cvd_confusions(p.colours).items():              # palette colours that become hard to tell apart
    for pair in pairs:
        print(kind, to_hex(p.colours[pair.i]), to_hex(p.colours[pair.j]))

lab = rgb_to_lab(p.colours)
colour_difference(lab[0], lab[1], "cam16-ucs")      # or "cie76", "cie94", "ciede2000", "cmc", "cmc-1:1"
out = p.transfer(forest)
picture_difference(forest, out)                     # {"mean": ..., "p95": ..., "max": ...}, CIEDE2000
sliced_wasserstein(out, load_image("sunset.jpg"))   # how far apart two pictures' colour distributions are
with open("gamut.svg", "w") as f:
    f.write(gamut_svg(p.colours, p.shares, image=forest))   # CIE 1931 xy, with the sRGB and P3 triangles
```

`load_image` also takes `adaptation` (`"bradford"`, `"cat02"`, `"cat16"` or `"von kries"`) for colour profiles, `tone_map` (`"reinhard"`, `"aces"`, `"hable"` or `"clip"`) and `exposure` for HDR pictures, and `strict=True` to refuse a picture it can only read approximately instead of warning with a `PaletteThiefWarning`.

### Errors, plugins and schemas

Errors are subclasses of `PaletteThiefError` (`InvalidImageError`, `InvalidPaletteError`, `InvalidOptionError`, `UnsupportedFormatError`, `UnreadableFileError`, `MissingFileError`, `PlanFormatError`, `PluginError`) that also subclass the `ValueError`, `OSError` or `RuntimeError` raised before, so existing `except` clauses keep working. Other clustering and matching methods can be added as [plugins](https://github.com/marrkann08-max/palette-thief/blob/main/src/palette_thief/plugins.py) and used with `palette(..., method="name")` and `transfer(..., match="name")`. JSON Schemas for palettes, plans and settings ship with the package: `palette_thief.schemas.load("plan")`.

## JavaScript

```js
import { palette, transfer, readable, exportPalette } from "palette-thief";

const { colours, shares } = palette(rgb, "auto");               // rgb: Float64Array of 0..1 triples
const out = transfer(rgb2, height, width, colours, { shares });
```

The busiest loops run as WebAssembly with SIMD where the runtime supports it, with the plain JavaScript as a fallback that gives the same clusters. `palette-thief/async` runs the same functions in a worker, as promises, with cancellation:

```js
import { createPaletteWorker } from "palette-thief/async";

const worker = createPaletteWorker();
const { colours, shares } = await worker.palette(rgb, 6);
const out = await worker.transfer(rgb, h, w, colours, { shares }, { signal, key: "preview" });
```

TypeScript types are included. The port covers palettes, `posterise`, exact and Sinkhorn transfer, masks, contrast and exports; see [js/README.md](https://github.com/marrkann08-max/palette-thief/blob/main/js/README.md).

## Browser app

[marrkann08-max.github.io/palette-thief](https://marrkann08-max.github.io/palette-thief/) runs entirely in the page and works offline once visited. Drop or paste two pictures; edit and lock palette colours; fix contrast in one click; recolour just a picked colour; undo and redo everything; compare before and after with a slider; download at preview size, full size or a size you choose; save your settings and load them later. Work runs in a pool of workers, so the newest change always wins and a crashed worker is replaced. The page is checked with axe-core at desktop and phone sizes, and runs under a strict Content Security Policy: no inline scripts, nothing loaded from other sites.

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

## How it works

1. **Load** the picture, converting an embedded colour profile so colours are measured as they look.
2. **Sample** 6,000 pixels and convert them to **CIELAB**.
3. **k-means** with greedy k-means++ seeding and adaptive restarts. With `k="auto"`, cluster into 12 and merge colours closer than 0.06 in OKLab (about three just-noticeable differences); `vivid` weights the sample towards colourful pixels.
4. **Match** the target's clusters to the palette by optimal transport. The cost is the Lab distance with lightness counted three times, so shading order mostly survives; each cluster moves to the mean of the colours it receives.
5. **Move** each pixel by a soft blend of nearby clusters' offsets: hue and colourfulness fully, lightness halfway by default.
6. **Smooth** the offsets with a guided filter steered by the picture's own lightness, so they change only at real edges.
7. **Gamut-map** colours a screen can't show, the CSS Color 4 way: keep lightness and hue, reduce chroma.

The [technical report](https://github.com/marrkann08-max/palette-thief/blob/main/docs/REPORT.md) has the equations, complexity, verification and limitations of every step; [ARCHITECTURE.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/ARCHITECTURE.md) maps the modules and how the Python and JavaScript ports are kept in step.

- [COMPATIBILITY.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/COMPATIBILITY.md): every Python and JavaScript function side by side, and where their answers differ.
- [GUARANTEES.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUARANTEES.md): what the library promises, the test behind each promise, its tolerances and known limits.
- [RELEASING.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/RELEASING.md): how releases are built, signed, published, verified and rolled back.

## Results

The short version. [BENCHMARKS.md](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md) has every table, method and confidence interval, and the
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
- **Speed**: a palette takes about 0.1 s; a 12-megapixel transfer takes 3.5–6 s on a laptop CPU, depending on what else it is running. On synthetic pictures at 1080p, 4K and 8K a transfer took 1.0, 3.4 and 12.6 s, with peak memory 2.1, 1.5 and 1.2 times the (float64) input's own size; see [scaling](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#scaling-to-4k-8k-and-long-animations).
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

## Limitations

- **No human judgements yet.** The photo benchmark's scores are formulas (CIEDE2000, sliced Wasserstein distance, SSIM, edge correlation), and its photos are Commons "Quality images", which are sharper and better exposed than typical snapshots. The [blind preference study](https://marrkann08-max.github.io/palette-thief/study/) is ready, but **nobody has taken part yet, so there are no results**. Its [protocol](docs/study/PROTOCOL.md) fixes the hypotheses, exclusions, sample size (120 participants, from a power simulation) and analysis in advance; results will be added here once that many people have taken it (`python benchmarks/study.py answers/*.json`).
- Transport counts lightness three times as heavily as hue and colourfulness, so shading order survives but a hue can still land somewhere unexpected when the palette's colour of matching brightness has a different hue.
- The method does not know what things are: a colour is matched the same way everywhere unless `spatial`, a mask or `--only` separates it. Sky-to-sky, skin-to-skin transfer would need a segmentation model, which this project leaves out to stay small and dependency-free.
- On high-contrast photos the guided-filter smoothing softens a little fine texture; there some other methods' 50% blends keep slightly more (see [where others win](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win)).
- Smoothing follows edges in lightness, so two neighbouring areas of equal lightness but different colour can blend slightly at their border. Transfer averages the colours a cluster receives, so a palette with many similar colours can come out a little flatter than the source.
- Everything is NumPy, with no compiled code or GPU. A 12-megapixel transfer takes about 3.5–6 seconds on a mid-range laptop CPU, and an 8K one about 13 seconds and 855 MiB beyond the input. The browser app previews at up to 1,600 pixels across; full-size downloads are limited by the browser's memory.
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
pytest
ruff check .
pyright
```

How the code is kept honest:

- **Reference checks.** Every algorithm is compared with an established implementation (colour-science, scikit-image, POT, SciPy, scikit-learn) in a CI job where no test may be skipped (`tests/test_reference.py`).
- **Python and JavaScript parity.** Both ports answer the same cases from one fixture file (`tests/fixtures/parity.json`, written by `tools/make_fixtures.py`); the JavaScript runs them on both its WebAssembly and plain paths.
- **Mutation testing** (`tools/mutate.py`): nightly, the algorithms are broken one small change at a time and at least 72% of the changes must make a test fail (the full run catches 76.6% of 1,970; [MUTATION.md](MUTATION.md) lists the survivors and why). Hypothesis fuzzing runs thousands of cases per test the same night.
- **API snapshot.** The public Python API, command-line options and JavaScript exports are recorded in `tests/api/snapshot.json`; CI fails on a breaking change against it and against the latest release on PyPI.
- **Performance gate.** Fixed time and memory limits at 1 megapixel (`pytest -m perf`), and every push timed against its base commit on the same machine (`benchmarks/perf_compare.py`).

CI also runs the tests on Linux and Windows for Python 3.10 to 3.14 (macOS weekly), type-checks with Pyright, requires 91.5% coverage with branches and 90% on changed lines, audits dependencies, drives the browser app with Playwright in Chromium, Firefox and WebKit, installs the built wheel and sdist into clean environments and runs the tests against them, and checks that builds are reproducible. Hostile files (decompression bombs, lying headers, broken colour profiles) are tested in `tests/test_security.py`, and the nightly fuzz job mutates them. See [CONTRIBUTING.md](https://github.com/marrkann08-max/palette-thief/blob/main/CONTRIBUTING.md) to help and [SECURITY.md](https://github.com/marrkann08-max/palette-thief/blob/main/SECURITY.md) to report a vulnerability. [CHANGELOG.md](https://github.com/marrkann08-max/palette-thief/blob/main/CHANGELOG.md) lists each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](https://github.com/marrkann08-max/palette-thief/blob/main/LICENSE) © 2026 Keshav Markan
