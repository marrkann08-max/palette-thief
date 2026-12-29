# Palette Thief

[![CI](https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml/badge.svg)](https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/palette-thief)](https://pypi.org/project/palette-thief/)
[![Python](https://img.shields.io/pypi/pyversions/palette-thief)](https://pypi.org/project/palette-thief/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Steal the colours of one picture and repaint another with them.**

**[Try it in your browser →](https://marrkann08-max.github.io/palette-thief/)** Drop in two pictures, copy the palette as CSS or Tailwind, and drag to compare before and after. It runs on your machine; nothing is uploaded.

Palette Thief finds an image's main colours with k-means clustering in CIELAB, a colour space where equal distances *look* equally different. It exports the palette for CSS, SCSS, Tailwind, GIMP/Inkscape or SVG, and it can repaint a second picture in those colours while keeping that picture's shading.

![Each row: a photo and its 6 colours, a second photo, that photo repainted in the first one's colours, and redrawn with only those 6 colours.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/photos.jpg)

<sub>Photos: coffee by Rachel Michetti (CC0); Eileen Collins, NASA (public domain); Chelsea the cat by Stefan van der Walt (CC0); Hubble eXtreme Deep Field, NASA (public domain); DSCOVR launch, SpaceX (public domain). All via scikit-image.</sub>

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

# Go halfway: keep more of the forest's own colours
palette-thief transfer sunset.jpg forest.jpg --strength 0.5 -o forest-half.png

# Repaint a whole folder in the sunset's colours (a bad file is reported and skipped)
palette-thief transfer sunset.jpg photos/*.jpg -d repainted/

# Save each photo's palette as CSS
palette-thief extract photos/*.jpg -f css -d palettes/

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

Images are NumPy arrays of shape `(height, width, 3)`: floats in `[0, 1]`, or 8- or 16-bit integers, which are scaled. Grey `(height, width)` and RGBA `(height, width, 4)` work too. Transparent pixels are left out of the palette, and `posterise` and `transfer` keep the alpha channel (load with `load_image(path, alpha=True)`; the command line does this for you). A picture with *k* or fewer distinct colours, such as pixel art or a logo, gets exactly those colours back. Bad input (NaN, values outside `[0, 1]`, an empty array) raises a `ValueError` that says what is wrong. The building blocks are public too: `rgb_to_lab`, `lab_to_rgb`, `kmeans`, `posterise`, `guided_filter`, `ciede2000` and `delta_e` (`delta_e(a, b, "ciede2000")` for the newer formula).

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

### Real photographs

100 photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random from 60 photographers: landscapes, people, buildings, vehicles, animals, plants, objects and a few photographed paintings. The list is frozen in [`benchmarks/photo_set.json`](benchmarks/photo_set.json) with each file's licence, author and SHA-256. Each photo is scored at most 512 pixels across, against the tools people usually reach for; ± is the half-width of a 95% bootstrap confidence interval over the photos. The benchmark writes these tables itself, so they always match the full per-photo results in [benchmarks/photos.md](benchmarks/photos.md). To reproduce: `pip install -e . --group bench`, then `python benchmarks/photos.py` (about 25 minutes).

**Palettes.** Each method's palette redraws the photo (every pixel takes its closest palette colour) and the score is the mean CIEDE2000 left over. Lower is better. "Palette Thief closer on" is the share of photos where Palette Thief's palette beats that method's.

<!-- photos:palettes -->
| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Time per photo |
| --- | --- | --- | --- | --- |
| scikit-learn KMeans in Lab | **5.42 ± 0.32** | **4.27 ± 0.25** | 44% / 40% | 38 ms |
| **Palette Thief (k-means++ in Lab)** | 5.48 ± 0.33 | 4.31 ± 0.25 |  | 54 ms |
| scikit-learn KMeans in RGB | 5.58 ± 0.35 | 4.43 ± 0.28 | 60% / 68% | 11 ms |
| Palette Thief, clustering in RGB | 5.59 ± 0.34 | 4.48 ± 0.28 | 63% / 71% | 56 ms |
| Palette Thief, clustering in OKLab | 5.70 ± 0.35 | 4.53 ± 0.28 | 73% / 81% | 60 ms |
| Pillow fast octree | 6.03 ± 0.35 | 4.86 ± 0.29 | 90% / 97% | 10 ms |
| Pillow median cut | 6.57 ± 0.34 | 5.29 ± 0.31 | 97% / 100% | 122 ms |
| colorthief (modified median cut) | 7.57 ± 0.37 | 5.83 ± 0.29 | 100% / 100% | 343 ms |
| Pillow maximum coverage | 12.50 ± 0.69 | 9.87 ± 0.59 | 100% / 100% | 56 ms |
<!-- /photos:palettes -->

Palette Thief and scikit-learn's k-means in Lab are level: scikit-learn is slightly ahead on average, well inside the margin of error, and Palette Thief is closer on 40–44% of the photos. That is expected, since both run k-means in Lab; scikit-learn's compiled loops are faster. Against everything else Palette Thief wins on most photos: about 10% less error than Pillow's octree, 17–19% less than median cut, 26–28% less than colorthief, and less than half of Pillow's maximum coverage. Clustering in Lab instead of RGB helps by 2–4%. OKLab does slightly worse than Lab here, but this score is itself measured in Lab (CIEDE2000), which favours clustering in Lab.

**Recolouring.** 100 random pairs of photos, the target repainted in the source's colours, against the two classic methods: Reinhard's colour transfer (2001), which matches each Lab channel's mean and spread, and per-channel histogram matching.

<!-- photos:recolouring -->
| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Grain | Time per photo |
| --- | --- | --- | --- | --- |
| (photo left as it is) | 13.7 ± 1.1 | 1.000 | 1.00× | |
| **Palette Thief transfer (smoothed)** | 7.8 ± 0.9 | 0.917 ± 0.014 | 0.96× | 0.64 s |
| Palette Thief at strength 0.75 | 8.6 ± 0.8 | 0.945 ± 0.011 | 0.97× | 0.64 s |
| Palette Thief at strength 0.5 | 10.0 ± 0.8 | 0.969 ± 0.008 | 0.98× | 0.63 s |
| Palette Thief at strength 0.25 | 11.7 ± 0.9 | 0.988 ± 0.005 | 0.99× | 0.68 s |
| Palette Thief transfer, not smoothed | 7.7 ± 0.9 | 0.879 ± 0.016 | 1.05× | 0.28 s |
| Reinhard colour transfer | 5.1 ± 0.4 | 0.862 ± 0.026 | 0.99× | 0.19 s |
| Lab histogram matching | 2.8 ± 0.3 | 0.731 ± 0.034 | 1.28× | 0.37 s |
<!-- /photos:recolouring -->

This is a trade-off, not a win. At full strength Palette Thief keeps more of a photo's shading and edges than either classic method (SSIM 0.92 against 0.86 and 0.73) and adds no grain, but it moves the colours less of the way toward the source: histogram matching copies the source's colours most faithfully and damages the picture most. Lowering the strength walks along the same trade-off: at 0.5 it still makes about 60% of the full colour change and keeps an SSIM of 0.97. Palette Thief is the choice when the result should still look like the original photo in a new palette; Reinhard or histogram matching when it should look like the source.

**Speed and memory**, on the CPU of a mid-range laptop (Ryzen 7 5825U). Memory is the peak above the input image, including the result.

<!-- photos:speed -->
| Image | `palette` | `posterise` | `transfer` |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.09 s, 2 MiB | 0.12 s, 73 MiB | 0.40 s, 63 MiB |
| 1200 × 800 (1 MP) | 0.09 s, 2 MiB | 0.58 s, 85 MiB | 1.39 s, 89 MiB |
| 2400 × 1600 (4 MP) | 0.05 s, 2 MiB | 2.09 s, 117 MiB | 4.35 s, 159 MiB |
| 4200 × 2800 (12 MP) | 0.09 s, 2 MiB | 6.65 s, 359 MiB | 12.23 s, 339 MiB |
<!-- /photos:speed -->

`palette` samples 6,000 pixels, so its cost doesn't grow with the picture. `posterise` and `transfer` touch every pixel, in chunks; a 12-megapixel result is itself 269 MiB.

### Drawn scenes

![Each row: a drawn scene's palette, the two other scenes repainted with it, and the scene redrawn with only its 6 colours.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/preview.png)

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
- Transfer moves colours only part of the way toward the source photo (see the recolouring table): it is built to keep the picture's shading, not to copy the source's look.
- Everything is NumPy, with no compiled code. k-means is slower than scikit-learn's (54 against 38 ms per photo), and a 12-megapixel transfer takes about 12 seconds.
- Scores are formulas (CIEDE2000, sliced Wasserstein distance, SSIM). Judgements from people would make the recolouring comparison stronger.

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

Continuous integration runs the tests on Linux and Windows for Python 3.10 to 3.14, and on macOS for 3.10 and 3.14. Pushing a `v*` tag builds the package, creates a GitHub release and publishes to PyPI. See [CHANGELOG.md](CHANGELOG.md) for each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](LICENSE) © 2026 Keshav Markan
