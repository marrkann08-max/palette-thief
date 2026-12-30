# Palette Thief guide

Everything the [README](../README.md) leaves out: every command-line task, the Python API beyond the basics, the
JavaScript worker API and the GitHub Action's options. The [API reference](https://marrkann08-max.github.io/palette-thief/api/palette_thief.html)
documents every public function, and `palette-thief COMMAND --help` lists every option.

- [Command line](#command-line)
- [Export formats](#export-formats)
- [Python](#python)
  - [Pictures as arrays](#pictures-as-arrays)
  - [Palette objects and saved plans](#palette-objects-and-saved-plans)
  - [Matching options](#matching-options)
  - [Video, dithering, wide gamut](#video-dithering-wide-gamut)
  - [Colour vision, colour differences and gamut pictures](#colour-vision-colour-differences-and-gamut-pictures)
  - [Reading pictures](#reading-pictures)
  - [Errors, plugins and schemas](#errors-plugins-and-schemas)
- [JavaScript](#javascript)
- [GitHub Action](#github-action)

## Command line

Every image argument also accepts a built-in scene: `scene:sunset`, `scene:forest` or `scene:neon`.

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

# Let the picture keep its own proportions of colour, or move only the part nearest the palette
palette-thief transfer sunset.jpg forest.jpg --match unbalanced --strictness 0.3 -o loose.png
palette-thief transfer sunset.jpg forest.jpg --match partial --fraction 0.6 -o near-only.png

# Match each area on its own, so one colour in two places can go two ways
palette-thief transfer sunset.jpg forest.jpg --spatial 1 -o regions.png

# Keep colours beyond sRGB (Display P3 in and out), or write a 16-bit PNG
palette-thief transfer sunset.jpg phone-photo.jpg --wide -o wide.png
palette-thief transfer sunset.jpg forest.jpg --depth 16 -o deep.png

# Repaint a whole folder (a bad file is reported and skipped; existing files are never overwritten without --force)
palette-thief transfer sunset.jpg photos/*.jpg -d repainted/

# Repaint an animation or a folder of frames without flicker, with one plan per scene if you like
palette-thief video sunset.jpg clip.gif -o clip-at-dusk.gif
palette-thief video sunset.jpg clip.gif --scenes -o clip-at-dusk.gif

# Redraw the forest using only the sunset's colours, plain or dithered
palette-thief posterise sunset.jpg forest.jpg -o forest-poster.png
palette-thief posterise sunset.jpg forest.jpg --dither blue-noise -o poster.png

# How does a picture look with colour-blindness, and which palette colours become hard to tell apart?
palette-thief cvd sunset.jpg --type deutan -o sunset-deutan.png
palette-thief cvd sunset.jpg --check          # exit status 1 if any pair is confusable

# Draw the palette in the CIE 1931 chromaticity diagram, or on an OKLCh hue wheel (SVG)
palette-thief gamut sunset.jpg -o gamut.svg
palette-thief gamut sunset.jpg --wheel -o wheel.svg

# Refuse pictures over 25 megapixels (the default follows Pillow's limit, about 89 megapixels)
palette-thief --max-pixels 25000000 extract upload.png

# Open the drag-and-drop window
palette-thief app
```

```text
$ palette-thief extract scene:sunset -k 4
#342c5c  rgb( 52,  44,  92)   48.9%
#623d53  rgb( 98,  61,  83)   26.4%
#97594f  rgb(151,  89,  79)   21.7%
#f9d98a  rgb(249, 217, 138)    3.0%
```

In a colour terminal, each line also starts with a swatch.

## Export formats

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

In Python, `export(colours, shares, "tokens", name="sunset")` gives the same text, and `Palette.save` picks the format
from the extension. A palette with colours beyond sRGB also writes them in Display P3 (`color(display-p3 ...)` in CSS).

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

### Pictures as arrays

Images are NumPy arrays of shape `(height, width, 3)`: floats in `[0, 1]`, or 8- or 16-bit integers, which are
scaled. Grey `(height, width)` and RGBA `(height, width, 4)` work too. Transparent pixels are left out of the palette,
and `posterise` and `transfer` keep the alpha channel (load with `load_image(path, alpha=True)`; the command line
does this for you). A picture with *k* or fewer distinct colours, such as pixel art or a logo, gets exactly those
colours back. Bad input (NaN, values outside `[0, 1]`, an empty array) raises an error that says what is wrong. The
public API is the names in `palette_thief.__all__`.

`transfer` and `posterise` take `threads=` (a number, `None` for one per CPU up to 8, or `"auto"`, the default: one
thread below 4 megapixels, where threads save little and double the memory, and one per CPU from there) and give the same bytes
whatever it is.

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

`TransferPlan.load`, `to_dict`, `from_dict` and `TransferPlan.fit(picture, palette, ...)` do the same as methods,
and `plan.options` says how a plan was made. Files saved by earlier versions keep loading: see
[COMPATIBILITY.md](COMPATIBILITY.md).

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

### Reading pictures

`load_image` converts an embedded ICC profile (Display P3 from phones, Adobe RGB, CMYK) so colours are measured as
they look. It also takes `adaptation` (`"bradford"`, `"cat02"`, `"cat16"` or `"von kries"`) for colour profiles,
`tone_map` (`"reinhard"`, `"aces"`, `"hable"` or `"clip"`) and `exposure` for HDR pictures, and `strict=True` to
refuse a picture it can only read approximately instead of warning with a `PaletteThiefWarning`.

Pictures from strangers are checked against resource limits before they are decoded:

```python
from palette_thief import limits, load_image

load_image("upload.png", limits=limits.Limits(max_pixels=25_000_000))   # one call
with limits.using(max_pixels=25_000_000, max_frames=500):               # a block of code, this thread
    ...
limits.set_default(limits.Limits(max_file_bytes=50 << 20))               # the whole process
```

By default a picture may have as many pixels as Pillow's `MAX_IMAGE_PIXELS` (about 89 megapixels, where Pillow warns
of a decompression bomb), an animation 10,000 frames, `load_frames` 100 million pixels in all, and a file 512 MiB.
The [threat model](THREAT_MODEL.md) explains each limit and what it stops.

### Errors, plugins and schemas

Errors are subclasses of `PaletteThiefError` (`InvalidImageError`, `InvalidPaletteError`, `InvalidOptionError`,
`UnsupportedFormatError`, `UnreadableFileError`, `MissingFileError`, `PlanFormatError`, `PluginError`) that also
subclass the `ValueError`, `OSError` or `RuntimeError` raised before, so existing `except` clauses keep working.
Other clustering and matching methods can be added as [plugins](../src/palette_thief/plugins.py) and used with
`palette(..., method="name")` and `transfer(..., match="name")`. JSON Schemas for palettes, plans and settings ship
with the package: `palette_thief.schemas.load("plan")`.

## JavaScript

```js
import { palette, transfer, readable, exportPalette } from "palette-thief";

const { colours, shares } = palette(rgb, "auto");               // rgb: Float64Array of 0..1 triples
const out = transfer(rgb2, height, width, colours, { shares });
```

The busiest loops run as WebAssembly with SIMD where the runtime supports it, with the plain JavaScript as a
fallback that gives the same clusters. `palette-thief/async` runs the same functions in a worker, as promises, with
cancellation:

```js
import { createPaletteWorker } from "palette-thief/async";

const worker = createPaletteWorker();
const { colours, shares } = await worker.palette(rgb, 6);
const out = await worker.transfer(rgb, h, w, colours, { shares }, { signal, key: "preview" });
```

TypeScript types are included. The port covers palettes, `posterise`, exact and Sinkhorn transfer, masks, contrast
and exports, and gives the Python package's answers on all of them (checked on random cases in CI); spatial matching,
unbalanced and partial transport, dithering, wide gamut and scene detection are Python only. See
[js/README.md](../js/README.md) and [COMPATIBILITY.md](COMPATIBILITY.md).

## GitHub Action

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

`output`'s extension picks the format (`.tokens.json`, `.css`, `.json`, `.scss`, `.gpl`, `.ase`, `.svg`); `format`,
`vivid` and `together` (one palette for several images) are optional. Several images go one per line, and paths with
spaces work.
