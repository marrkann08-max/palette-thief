# Palette Thief

[![CI](https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml/badge.svg)](https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/palette-thief)](https://pypi.org/project/palette-thief/)
[![Python](https://img.shields.io/pypi/pyversions/palette-thief)](https://pypi.org/project/palette-thief/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Steal the colours of one picture and repaint another with them.**

**[Try it in your browser →](https://marrkann08-max.github.io/palette-thief/)** Drop in two pictures, copy the palette as CSS or Tailwind, and drag to compare before and after. It runs on your machine; nothing is uploaded.

Palette Thief finds an image's main colours with k-means clustering in CIELAB, a colour space where equal distances *look* equally different. It exports the palette for CSS, SCSS, Tailwind, GIMP/Inkscape or SVG, and it can repaint a second picture in those colours while keeping that picture's shading, pairing colours by **optimal transport** so each one is used in the amounts the source picture uses it.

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

# Let small, striking colours (a red door, a yellow sign) into the palette
palette-thief extract photo.jpg --vivid 1

# Save 8 colours as CSS variables (the format follows the file extension)
palette-thief extract sunset.jpg -k 8 -o colours.css --name sunset

# Print a Tailwind colour scale
palette-thief extract sunset.jpg -f tailwind --name sunset

# Repaint a forest in the sunset's colours, keeping its shading
palette-thief transfer sunset.jpg forest.jpg -o forest-at-dusk.png

# Go halfway: keep more of the forest's own colours
palette-thief transfer sunset.jpg forest.jpg --strength 0.5 -o forest-half.png

# Let lightness follow the sunset fully too (default 0.5 keeps most of the forest's shading)
palette-thief transfer sunset.jpg forest.jpg --lightness 1 -o forest-dark.png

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
accents, _ = palette(sunset, k=6, vivid=1)    # favour colourful pixels, so small striking colours get a slot
print(export(colours, shares, "css", name="sunset"))

forest = load_image("forest.jpg")
save_image(transfer(forest, colours, source_shares=shares), "forest-at-dusk.png")
```

Images are NumPy arrays of shape `(height, width, 3)`: floats in `[0, 1]`, or 8- or 16-bit integers, which are scaled. Grey `(height, width)` and RGBA `(height, width, 4)` work too. Transparent pixels are left out of the palette, and `posterise` and `transfer` keep the alpha channel (load with `load_image(path, alpha=True)`; the command line does this for you). A picture with *k* or fewer distinct colours, such as pixel art or a logo, gets exactly those colours back. Bad input (NaN, values outside `[0, 1]`, an empty array) raises a `ValueError` that says what is wrong. The building blocks are public too: `rgb_to_lab`, `lab_to_rgb`, `kmeans`, `posterise`, `guided_filter`, `transport_plan`, `ciede2000` and `delta_e` (`delta_e(a, b, "ciede2000")` for the newer formula).

## How it works

1. **Sample** 6,000 random pixels. That's plenty to find the main colours, and it's fast.
2. **Convert to CIELAB**, written out from the sRGB/D65 formulas. L is lightness, a is green↔red, b is blue↔yellow.
3. **k-means**, from scratch. It starts from *k* centres chosen by **k-means++**: the first at random, each next one with probability proportional to its squared distance from the nearest centre so far, so the starts spread out over the colours. Then it repeats: assign each pixel to its nearest centre, and move each centre to the mean of its pixels.
4. **Palette.** The centres, sorted by how many pixels they cover. k-means gives every pixel one vote, so a small red flower in a green field loses its slot to another shade of green. With `vivid` (0 to 1) the clustering sample is drawn with each pixel weighted by `(1 + chroma / 30) ** (4 * vivid)`, so striking colours win slots in proportion to how striking they are; shares are still counted on an unweighted sample, so they stay honest.
5. **Transfer.** Cluster the *target* picture into the same number of colours, then decide which palette colour each cluster becomes by solving an **optimal transport** problem: move the target's colours onto the palette's at the least total cost, where each side has the share of its picture that the colour covers. A sky that fills half the target can't all become a colour that covers 5% of the source, so it is shared out, and each cluster moves to the mean of the colours it receives. The cost is the Lab distance with lightness counted three times, so shading order mostly survives. `transport_plan` solves it exactly as a min-cost flow (successive shortest paths); the tests check it against SciPy's linear-programming solver. Each pixel then moves by its cluster's offset in Lab, blended softly between nearby clusters: hue and colourfulness all the way, lightness halfway by default (`--lightness`), because a photo's shading lives in its lightness and matching it fully can turn a bright sky dark. `--match rank` is 0.1's pairing, darkest with darkest.
6. **Smoothing.** On a noisy pixel the blend between clusters flickers, and a high-contrast palette turns that flicker into speckle. So the field of offsets goes through a **guided filter** (He, Sun and Tang, 2010) steered by the picture's own lightness: the offsets stay smooth across flat areas and grain, and change only at the picture's real edges. It runs on a copy at most 512 pixels across and is scaled back up (the *fast* guided filter, He and Sun, 2015), so a 10-megapixel photo takes about one second longer and no extra memory. `--no-smooth` turns it off.
7. **Gamut mapping.** Shifted colours can fall outside what a screen can show. Instead of clipping each RGB channel, which turns hues, they are brought in the way CSS Color 4 specifies: in OKLCh, keep lightness and hue and binary-search the chroma down to the gamut's edge, stopping early once a plain clip would be within a just-noticeable difference (0.02 in OKLab). `--gamut clip` turns it off.

Whole-image steps run in chunks, so large photos don't need large amounts of memory.

The [browser demo](https://marrkann08-max.github.io/palette-thief/) is a JavaScript port of the same steps ([`docs/palette.js`](https://github.com/marrkann08-max/palette-thief/blob/main/docs/palette.js)). The tests run it under Node and check it against the Python package: Lab conversion, posterise and every export format match exactly, and so do transport plans and repaints whenever both sides find the same clusters. On photos the two cluster with different random numbers, so their repaints differ by about 1 ΔE₀₀, as much as Python's own do between two seeds.

## Results

### Real photographs

100 photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random from 60 photographers: landscapes, people, buildings, vehicles, animals, plants, objects and a few photographed paintings. The list is frozen in [`benchmarks/photo_set.json`](benchmarks/photo_set.json) with each file's licence, author and SHA-256. Each photo is scored at most 512 pixels across, against the tools people usually reach for; ± is the half-width of a 95% bootstrap confidence interval over the photos. The benchmark writes these tables itself, so they always match the full per-photo results in [benchmarks/photos.md](benchmarks/photos.md). To reproduce: `pip install -e . --group bench`, then `python benchmarks/photos.py` (about 25 minutes).

**Palettes.** Each method's palette redraws the photo (every pixel takes its closest palette colour) and the score is the mean CIEDE2000 left over. Lower is better. "Palette Thief closer on" is the share of photos where Palette Thief's palette beats that method's.

<!-- photos:palettes -->
| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) | Time per photo |
| --- | --- | --- | --- | --- | --- |
| scikit-learn KMeans in Lab | **5.42 ± 0.32** | **4.27 ± 0.25** | 44% / 40% | 7.93 ± 0.68 | 97 ms |
| **Palette Thief (k-means++ in Lab)** | 5.48 ± 0.33 | 4.31 ± 0.26 |  | 7.80 ± 0.69 | 55 ms |
| scikit-learn KMeans in RGB | 5.58 ± 0.34 | 4.43 ± 0.27 | 60% / 68% | 9.69 ± 1.01 | 11 ms |
| Palette Thief, clustering in RGB | 5.59 ± 0.35 | 4.48 ± 0.28 | 63% / 71% | 9.56 ± 0.91 | 53 ms |
| Palette Thief, clustering in OKLab | 5.70 ± 0.34 | 4.53 ± 0.28 | 73% / 81% | 10.41 ± 1.07 | 55 ms |
| Palette Thief, vivid 0.5 | 5.77 ± 0.38 | 4.50 ± 0.29 | 79% / 82% | 6.30 ± 0.52 | 154 ms |
| Pillow fast octree | 6.03 ± 0.35 | 4.86 ± 0.28 | 90% / 97% | 11.66 ± 1.46 | 8 ms |
| Palette Thief, vivid 1 | 6.27 ± 0.43 | 4.88 ± 0.33 | 92% / 96% | **5.51 ± 0.46** | 146 ms |
| Pillow median cut | 6.57 ± 0.36 | 5.29 ± 0.31 | 97% / 100% | 13.36 ± 1.32 | 136 ms |
| colorthief (modified median cut) | 7.57 ± 0.38 | 5.83 ± 0.29 | 100% / 100% | 10.69 ± 1.05 | 295 ms |
| Pillow maximum coverage | 12.50 ± 0.66 | 9.87 ± 0.56 | 100% / 100% | 11.69 ± 1.00 | 54 ms |
<!-- /photos:palettes -->

Palette Thief and scikit-learn's k-means in Lab are level: scikit-learn is slightly ahead on average, well inside the margin of error, and Palette Thief is closer on 40–44% of the photos. That is expected, since both run k-means in Lab. Against everything else Palette Thief wins on most photos: about 10% less error than Pillow's octree, 17–19% less than median cut, 26–28% less than colorthief, and less than half of Pillow's maximum coverage. Clustering in Lab instead of RGB helps by 2–4%. OKLab does slightly worse than Lab here, but this score is itself measured in Lab (CIEDE2000), which favours clustering in Lab.

**Vivid colours.** A palette weighted by area can leave out the colours people notice first: a red door, a yellow sign, the blue in stained glass. The "Vivid colours" column scores each palette on the photo's most colourful 2% of pixels. With `vivid=0.5` that error drops by 19% (7.80 to 6.30) for 5% more overall error, and with `vivid=1` by 29%, the best of any method in the table. Shares are still measured on unweighted pixels, so a vivid accent shows up as the small share it really is.

![Three photos, each with its 6 colours at vivid 0 and at vivid 1: the stained glass gains its gold, red and blue, the town its red timbers and green shutters.](assets/vivid.jpg)

<!-- photos:vivid-credits -->
<sub>Photos: [Saint Joseph Church (Macon, GA) - stained glass, Ss. Teresa of Ávila & Bridget of Kildare](https://commons.wikimedia.org/wiki/File:Saint_Joseph_Church_(Macon,_GA)_-_stained_glass,_Ss._Teresa_of_%C3%81vila_%26_Bridget_of_Kildare.jpg) by Nheyob (CC0); [Marktbreit BW 9](https://commons.wikimedia.org/wiki/File:Marktbreit_BW_9.jpg) by Berthold Werner (Public domain); [Reformierte Kirche Scuol. 15-09-2023. (actm.) 02](https://commons.wikimedia.org/wiki/File:Reformierte_Kirche_Scuol._15-09-2023._(actm.)_02.jpg) by Agnes Monkelbaan (CC0).</sub>
<!-- /photos:vivid-credits -->

**Recolouring.** 100 random pairs of photos, the target repainted in the source's colours, against the two classic methods: Reinhard's colour transfer (2001), which matches each Lab channel's mean and spread, and per-channel histogram matching. Two scores pull against each other: how close the result's colours are to the source's (sliced Wasserstein distance in Lab) and how much of the target's structure survives (SSIM on lightness). Every method can be dialled back, Palette Thief with `strength` or `lightness` and the others by mixing their result with the original, so the fair comparison is at equal structure:

![Colour distance against structure kept: the Palette Thief line lies above and to the left of Reinhard's and histogram matching's at every setting.](assets/tradeoff.svg)

<!-- photos:recolouring -->
| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Grain | Time per photo |
| --- | --- | --- | --- | --- |
| (photo left as it is) | 13.9 ± 1.0 | 1.000 | 1.00× | |
| **Palette Thief (optimal transport)** | 6.0 ± 0.5 | 0.951 ± 0.010 | 0.94× | 0.55 s |
| Palette Thief, lightness followed fully | 3.9 ± 0.3 | 0.852 ± 0.024 | 0.88× | 0.55 s |
| Palette Thief, lightness kept | 9.1 ± 0.8 | 0.999 ± 0.000 | 1.00× | 0.57 s |
| Palette Thief at strength 0.5 | 9.3 ± 0.6 | 0.982 ± 0.005 | 0.97× | 0.56 s |
| Palette Thief, not smoothed | 5.8 ± 0.5 | 0.933 ± 0.011 | 0.97× | 0.25 s |
| Palette Thief 0.1 (pairing by lightness rank) | 7.8 ± 0.8 | 0.932 ± 0.012 | 0.99× | 0.56 s |
| Reinhard colour transfer | 5.5 ± 0.4 | 0.872 ± 0.022 | 0.97× | 0.13 s |
| Reinhard at 50% | 8.7 ± 0.5 | 0.956 ± 0.010 | 0.98× | 0.25 s |
| Lab histogram matching | 2.9 ± 0.3 | 0.731 ± 0.032 | 1.23× | 0.34 s |
| Lab histogram matching at 50% | 7.7 ± 0.5 | 0.902 ± 0.014 | 1.05× | 0.46 s |
<!-- /photos:recolouring -->

Palette Thief's line is above and to the left of both others: at any amount of structure kept, its colours are closer to the source's. At its default it keeps about as much structure as Reinhard at 50% (SSIM 0.95 against 0.96) and is about 30% closer to the source (6.0 against 8.7); at Reinhard's full-strength structure (0.87) it is about a fifth closer. The default also beats 0.1's transfer on both scores at once (6.0 and 0.95 against 7.8 and 0.93). Histogram matching still gets closest to the source's colours, at the cost of about a fifth more grain and the least structure.

**Colours a screen can't show.** Moving a picture's colours towards another's can ask for colours outside the sRGB gamut, such as a red more saturated than a screen can light. 0.1 clipped each RGB channel, which can turn the hue (an intense blue drifts towards purple) and shift lightness. Palette Thief now maps them the way CSS Color 4 specifies: keep the colour's lightness and hue in OKLCh and reduce only its chroma until it fits, stopping as soon as a plain clip would be within a just-noticeable difference. Measured on the out-of-gamut pixels of the same 100 repaints (`python benchmarks/gamut.py`):

<!-- photos:gamut -->
| Lightness | Pixels off screen | Method | Hue moved, ΔH* ↓ | Lightness moved, ΔL* ↓ | CIEDE2000 ↓ |
| --- | --- | --- | --- | --- | --- |
| 0.5 | 3.1% ± 0.9% | Clip each channel (0.1) | 2.27 ± 0.40 | 0.40 ± 0.06 | 3.16 ± 0.36 |
| 0.5 | 3.1% ± 0.9% | **Gamut mapping (CSS Color 4, the default)** | 1.27 ± 0.29 (93% of pairs better) | 0.19 ± 0.03 (93% of pairs better) | 3.80 ± 0.48 (25% of pairs better) |
| 1 | 4.9% ± 1.3% | Clip each channel (0.1) | 2.02 ± 0.33 | 0.39 ± 0.06 | 3.24 ± 0.30 |
| 1 | 4.9% ± 1.3% | **Gamut mapping (CSS Color 4, the default)** | 1.15 ± 0.23 (94% of pairs better) | 0.17 ± 0.03 (99% of pairs better) | 3.88 ± 0.41 (23% of pairs better) |
<!-- /photos:gamut -->

About 3–5% of a repaint's pixels land off screen. On those, mapping roughly halves how far hue and lightness move, on more than 9 in 10 pairs. It costs colourfulness, and CIEDE2000 counts that as a bigger difference than the hue turn clipping causes, so by that single score clipping is closer on most pairs. Which looks better is a judgement about the picture: mapping is the default because a sky should stay the sky's blue and a face shouldn't turn orange, and `--gamut clip` (`gamut="clip"`) keeps 0.1's behaviour.

**Speed and memory**, on the CPU of a mid-range laptop (Ryzen 7 5825U). Memory is the peak above the input image, including the result.

<!-- photos:speed -->
| Image | `palette` | `posterise` | `transfer` |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.08 s, 2 MiB | 0.04 s, 17 MiB | 0.27 s, 37 MiB |
| 1200 × 800 (1 MP) | 0.07 s, 2 MiB | 0.16 s, 29 MiB | 0.62 s, 66 MiB |
| 2400 × 1600 (4 MP) | 0.04 s, 2 MiB | 0.66 s, 117 MiB | 1.67 s, 158 MiB |
| 4200 × 2800 (12 MP) | 0.08 s, 2 MiB | 2.06 s, 359 MiB | 4.53 s, 376 MiB |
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

- Transport counts lightness three times as heavily as hue and colourfulness, so shading order survives but a hue can still land somewhere unexpected when the palette's colour of matching brightness has a different hue.
- Smoothing follows edges in lightness. Two neighbouring areas of equal lightness but different colour can blend slightly at their border.
- Transfer averages the colours a cluster receives, so a palette with many similar colours can come out a little flatter than the source. Clusters are global: a colour is matched the same way everywhere in the picture, not by what it shows (sky, skin, foliage).
- Everything is NumPy, with no compiled code. A 12-megapixel transfer takes about 4.5 seconds on a mid-range laptop CPU.
- Scores are formulas (CIEDE2000, sliced Wasserstein distance, SSIM). Judgements from people would make the recolouring comparison stronger.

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

Continuous integration runs the tests on Linux and Windows for Python 3.10 to 3.14 on every push, and on macOS for 3.10 and 3.14 weekly. It also type-checks with Pyright, requires 90% test coverage, guards time and peak memory at 1 megapixel (`pytest -m perf`), installs the built wheel in a clean environment and tests that, audits dependencies with pip-audit, and drives the browser demo in Chromium with Playwright. Actions are pinned to commit SHAs and kept current by Dependabot. See [CONTRIBUTING.md](CONTRIBUTING.md) to help, and [SECURITY.md](SECURITY.md) to report a vulnerability. Pushing a `v*` tag builds the package, creates a GitHub release and publishes to PyPI. See [CHANGELOG.md](CHANGELOG.md) for each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](LICENSE) © 2026 Keshav Markan
