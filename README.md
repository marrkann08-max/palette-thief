# Palette Thief

[![CI](https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml/badge.svg)](https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/palette-thief)](https://pypi.org/project/palette-thief/)
[![Python](https://img.shields.io/pypi/pyversions/palette-thief)](https://pypi.org/project/palette-thief/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Steal the colours of one picture and repaint another with them.**

**[Try it in your browser →](https://marrkann08-max.github.io/palette-thief/)** Drop in two pictures, copy the palette as CSS or Tailwind, and drag to compare before and after. It runs on your machine; nothing is uploaded.

Palette Thief finds an image's main colours with k-means clustering in CIELAB, a colour space where equal distances *look* equally different. It exports the palette for CSS, SCSS, Tailwind, GIMP/Inkscape or SVG, and it can repaint a second picture in those colours while keeping that picture's shading.

![Each row: a scene's palette, two other scenes repainted with it, and the scene posterised to its 6 colours. All scenes are drawn in code.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/preview.png)

## Install

```sh
pip install palette-thief
```

Python 3.10 or newer, on Windows, macOS or Linux. The only dependencies are NumPy and Pillow. For the drag-and-drop window, install the `app` extra: `pip install "palette-thief[app]"`.

## Command line

```sh
# Print a photo's 6 main colours as swatches
palette-thief extract sunset.jpg

# Save 8 colours as CSS variables (the format follows the file extension)
palette-thief extract sunset.jpg -k 8 -o colours.css --name sunset

# Print a Tailwind colour scale
palette-thief extract sunset.jpg -f tailwind --name sunset

# Repaint a forest in the sunset's colours, keeping its shading
palette-thief transfer sunset.jpg forest.jpg -o forest-at-dusk.png

# Redraw the forest using only the sunset's colours
palette-thief posterise sunset.jpg forest.jpg -o forest-poster.png

# Open the drag-and-drop window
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
| `css` | `:root { --name-1: #...; }` custom properties | `.css` |
| `scss` | `$name-1: #...;` variables | `.scss` |
| `tailwind` | `{ "name": { "1": "#..." } }` for `theme.extend.colors` | |
| `gpl` | GIMP / Inkscape / Krita palette | `.gpl` |
| `svg` | a swatch strip, each colour as wide as its share | `.svg` |

Run `palette-thief COMMAND --help` for every option.

## Python

```python
from palette_thief import export, load_image, palette, save_image, transfer

sunset = load_image("sunset.jpg", max_side=1024)
colours, shares = palette(sunset, k=6)        # (6, 3) RGB floats in [0, 1], sorted by share
print(export(colours, shares, "css", name="sunset"))

forest = load_image("forest.jpg")
save_image(transfer(forest, colours), "forest-at-dusk.png")
```

Images are NumPy float arrays of shape `(height, width, 3)` with values in `[0, 1]`. The building blocks are public too: `rgb_to_lab`, `lab_to_rgb`, `kmeans`, `posterise`, `guided_filter`, `ciede2000` and `delta_e` (`delta_e(a, b, "ciede2000")` for the newer formula).

## How it works

1. **Sample** 6,000 random pixels. That's plenty to find the main colours, and it's fast.
2. **Convert to CIELAB**, written out from the sRGB/D65 formulas. L is lightness, a is green↔red, b is blue↔yellow.
3. **k-means**, from scratch. It starts from *k* centres chosen by **k-means++**: the first at random, each next one with probability proportional to its squared distance from the nearest centre so far, so the starts spread out over the colours. Then it repeats: assign each pixel to its nearest centre, and move each centre to the mean of its pixels.
4. **Palette.** The centres, sorted by how many pixels they cover.
5. **Transfer.** Cluster the *target* picture into the same number of colours, and pair its clusters with the palette by lightness: darkest with darkest, brightest with brightest. Each pixel then moves by its cluster's offset in Lab, blended softly between nearby clusters. The colours change, but the texture and shading stay.
6. **Smoothing.** On a noisy pixel the blend between clusters flickers, and a high-contrast palette turns that flicker into speckle. So the field of offsets goes through a **guided filter** (He, Sun and Tang, 2010) steered by the picture's own lightness: the offsets stay smooth across flat areas and grain, and change only at the picture's real edges. It runs on a copy at most 512 pixels across and is scaled back up (the *fast* guided filter, He and Sun, 2015), so a 10-megapixel photo takes about one second longer and no extra memory. `--no-smooth` turns it off.

Whole-image steps run in chunks, so large photos don't need large amounts of memory.

The [browser demo](https://marrkann08-max.github.io/palette-thief/) is a JavaScript port of the same steps ([`docs/palette.js`](https://github.com/marrkann08-max/palette-thief/blob/main/docs/palette.js)). The tests run it under Node and check it against the Python package: Lab conversion, posterise and every export format match exactly, and its repaints differ from Python's by about 0.5 ΔE₀₀, well under what anyone can see. Only the random numbers differ.

## Results

These numbers come from repainting each demo scene with only its own *k* colours, then measuring how different it looks from the original. Lower is better. The difference is measured two ways: CIE76, the plain distance in Lab (about 2.3 is the smallest difference most people notice), and CIEDE2000, the CIE's newer formula, which matches human judgement more closely. It is written here from Sharma, Wu and Dalal (2005) and checked against their 34 reference pairs. Using two measures matters: Lab clustering is judged partly by a distance in Lab, so a second, independent formula guards against marking its own homework. To reproduce them, run `python benchmarks/benchmark.py`.

| Colours | RGB, CIE76 | Lab, CIE76 | RGB, CIEDE2000 | Lab, CIEDE2000 |
| --- | --- | --- | --- | --- |
| 4 | 7.88 | **7.42** | 5.26 | **5.13** |
| 6 | 6.49 | **5.65** | 4.30 | **3.83** |
| 8 | 5.86 | **5.01** | 3.89 | **3.34** |
| 12 | 4.77 | **4.38** | 3.19 | **2.91** |

At every size, Lab palettes look closer to the original than RGB ones, for the same amount of work: 6–15% closer by CIE76 and 2–14% by CIEDE2000. The advantage is smallest at 4 colours, where both have to merge very different shades. The gap is biggest in the forest and neon scenes, where RGB wastes clusters on dark shades that look the same and merges greens that look different.

**k-means++ against random starts** (6 colours, 20 runs per scene, each run compared with the best result found):

| Start | Average | Worst |
| --- | --- | --- |
| random pixels | 1.27× the best | 1.72× the best |
| k-means++ | **1.10×** | **1.65×** |

k-means only finds a *local* best, so where it starts matters. Spreading the starts out with k-means++ cuts the average gap by almost two thirds.

**Grain after transfer.** Fine detail in the result's lightness (each pixel minus its 3×3 neighbourhood), as a multiple of the original picture's. 1.0 means the texture is kept as it was. Every scene repainted with every other scene's 6 colours:

| Transfer | Average | Worst |
| --- | --- | --- |
| shifts not smoothed (0.1.0) | 1.61× | 3.01× |
| with guided-filter smoothing | **0.96×** | **1.26×** |

Without smoothing, going from a muted palette to a high-contrast one tripled the grain. With it, the texture stays close to the original's.

**Limitations.**

- Clusters are paired by lightness alone, so a hue can land somewhere unexpected: in the neon row the sunset's sun becomes mint, because mint is the neon palette's colour of matching brightness.
- Smoothing follows edges in lightness. Two neighbouring areas of equal lightness but different colour can blend slightly at their border.
- The benchmark scenes are drawn in code, so they are simpler than photographs. The browser demo is the quickest way to try it on your own pictures.

## Development

```sh
git clone https://github.com/marrkann08-max/palette-thief.git
cd palette-thief
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[app]" pytest ruff
pytest
ruff check .
```

Continuous integration runs the tests on Windows, macOS and Linux for Python 3.10 to 3.14. Pushing a `v*` tag builds the package, creates a GitHub release and publishes to PyPI. See [CHANGELOG.md](CHANGELOG.md) for each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](LICENSE) © 2026 Keshav Markan
