<p align="center"><img src="https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/logo.svg" width="88" height="88" alt=""></p>

<h1 align="center">Palette Thief</h1>

<p align="center"><b>Steal the colours of one picture. Repaint another.</b><br>
Love the colours of a photo on your Pinterest board? Put them into your own photos in a couple of clicks.<br>
Free, open source, and private: your pictures never leave your device.</p>

<p align="center">
<a href="https://marrkann08-max.github.io/palette-thief/"><b>Try it in your browser →</b></a> ·
<a href="https://marrkann08-max.github.io/palette-thief/media/palette-thief.mp4">Watch the 68-second video</a>
</p>

<p align="center">
<a href="https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml"><img src="https://github.com/marrkann08-max/palette-thief/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="https://pypi.org/project/palette-thief/"><img src="https://img.shields.io/pypi/v/palette-thief" alt="PyPI"></a>
<a href="https://pypi.org/project/palette-thief/"><img src="https://img.shields.io/pypi/pyversions/palette-thief" alt="Python versions"></a>
<a href="https://github.com/marrkann08-max/palette-thief/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence"></a>
</p>

![Each row: a photo and its 6 colours, a second photo, that photo repainted in the first one's colours, and redrawn with only those 6 colours.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/photos.jpg)

<sub>Each row: a photo and its main colours → another photo → that photo repainted in those colours → redrawn with only those colours. Photos: coffee by Rachel Michetti (CC0); Eileen Collins, NASA (public domain); Chelsea the cat by Stefan van der Walt (CC0); Hubble eXtreme Deep Field, NASA (public domain); DSCOVR launch, SpaceX (public domain). All via scikit-image.</sub>

In a user study, around 30 people tried it and said they liked it; most use it to put the colours of their Pinterest boards into their own photos.

## What you can do with it

- 🎨 **Repaint a photo in another photo's colours.** Give your holiday pictures the look of a film still, a painting or a mood board, without the result looking fake.
- 🖌️ **Pull the main colours out of any picture.** As many as a person would actually tell apart, or as many as you ask for.
- 🔤 **Check that text will be readable.** See which of your colours work on which, and get the nearest colour that does.
- 📦 **Use the colours anywhere.** Download them for CSS, Tailwind, design tokens, Adobe (ASE), GIMP or as an SVG strip.
- 🎞️ **Recolour GIFs and animations** without the colours flickering from frame to frame.
- 🧩 **Use it in Figma.** A [Figma plugin](https://github.com/marrkann08-max/palette-thief/tree/main/figma) takes colours from an image on your canvas, adds them as styles or variables, and repaints other images in them.
- 🔒 **Keep it private.** Everything runs on your computer or in your browser tab. Nothing is uploaded.

## How well it works

![The same three photo pairs repainted by Palette Thief and five published methods, each labelled with its colour gap to the source and the share of detail it keeps. Methods with the smallest colour gap make the cat nearly black; Palette Thief keeps the most detail in every row.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/comparison.jpg)

<sub>The README's three photo pairs, fixed in advance, every method at full strength. "Colour gap": how far the result's colours are from the source's (lower is closer). "Detail kept": structural similarity to the original. Matching colours exactly is easy if you're allowed to wreck the photo; the hard part is both at once. Drawn by [benchmarks/comparison.py](https://github.com/marrkann08-max/palette-thief/blob/main/benchmarks/comparison.py).</sub>

![Colour distance against structure kept: the Palette Thief line lies above and to the left of the lines for Reinhard, histogram matching, Monge-Kantorovich, iterative distribution transfer and Chang et al. (2015) at every setting.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/tradeoff.svg)

Tested on 900 pairs of real photos, against five well-known recolouring methods:

- **More detail kept.** On all 900 pairs it keeps more of the photo's detail than histogram matching or iterative distribution transfer, and on 849 of 900 more than Reinhard.
- **Closer colours.** Its repaints are **27–30% closer to the source's colours** than Reinhard's or Monge-Kantorovich's at 50% strength, while keeping about the same detail. No method tested beats it on colour and detail at once.
- **Better palettes.** 11–27% less error than Pillow's built-in palettes and colorthief, and slightly ahead of scikit-learn's k-means.
- **The right number of colours.** `k="auto"` finds it on 95% of test pictures, against 35% for the usual "elbow" method.
- **Fast enough.** A palette takes about 0.1 seconds; repainting a 12-megapixel photo takes about 2 seconds on a laptop.

These scores come from standard colour and detail formulas, not people's ratings. [BENCHMARKS.md](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#headline) has every table, and [where other methods win](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#where-others-win). You can also browse the [interactive benchmarks](https://marrkann08-max.github.io/palette-thief/benchmarks.html).

## Under the hood

One person built this, and almost all of it is written from scratch on NumPy: no machine-learning model and no colour library.

- **Colour science:** sRGB, CIELAB, OKLab, CIEDE2000 and the CSS Color 4 gamut mapping; ICC profiles read in floating point with Bradford, CAT02 and CAT16 adaptation; Machado's colour-vision simulation.
- **Clustering:** k-means++ with automatic restarts, and an automatic palette size.
- **Optimal transport:** an exact solver (successive shortest paths), plus Sinkhorn, unbalanced and partial transport.
- **Image processing:** an edge-aware guided filter, Floyd–Steinberg, Bayer and blue-noise dithering in CIELAB, and scene-cut detection for video.
- **File readers:** 16-bit PNG and Radiance HDR decoders (Pillow reads neither at full precision), fuzzed with broken and hostile files.
- **A second implementation in JavaScript,** with WebAssembly SIMD kernels, that gives the Python package's answers: the tests check the two against each other.

Pillow decodes ordinary picture files, and LittleCMS (through Pillow) handles unusual colour profiles. scikit-learn, SciPy, POT, colour-science and scikit-image appear only in the tests and benchmarks, where every algorithm is checked against an established implementation.

### What this project adds

The building blocks above are known algorithms. What's new is how they're put together for photos, and every choice is measured on 900 held-out photo pairs ([ablation](https://github.com/marrkann08-max/palette-thief/blob/main/BENCHMARKS.md#real-photographs)):

1. **Pair colours by how much of each picture they cover,** with optimal transport between the two palettes, instead of by brightness order. Pairing by brightness puts results 2.51 further from the source's colours.
2. **Smooth the colour change, not the picture.** Each pixel's shift is filtered along the photo's own edges, so colours change only at real boundaries and grain isn't amplified. Without it, edges kept and structure kept both drop (by 0.025 and 0.018).
3. **Move lightness only halfway,** and weight it three times as heavily when pairing, so the photo's shading survives. Following the palette's lightness fully lowers structure kept by 0.11.
4. **Choose the number of colours the way people would:** cluster into 12, then merge colours closer than about three just-noticeable differences in OKLab. That gets the right count on 95% of test pictures, against 35% for the usual elbow method.
5. **One plan per scene for video,** so colours stay steady: flicker drops from 4.42 to 3.22, about the input's own 3.24.
6. **Reproducible to the bit.** A saved plan repaints exactly the same on any machine, and Python and JavaScript give the same answers.

### Checked, not just tested

More than 1,100 tests run on Windows, macOS and Linux, plus browser tests in Chrome, Firefox and Safari's engine. Every algorithm is checked against an established implementation, every file reader is fuzzed, and mutation testing checks that the tests catch planted bugs. [GUARANTEES.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUARANTEES.md) lists what the library promises and the test behind each promise; [SECURITY.md](https://github.com/marrkann08-max/palette-thief/blob/main/SECURITY.md) covers untrusted files.

## Try it

**No install: [open the browser app](https://marrkann08-max.github.io/palette-thief/).** Drop in two pictures: the one whose colours you like, and the one to repaint. Then download the result. It works on phones too, and offline once you've visited it once.

**On your computer** (Python 3.10 or newer, on Windows, macOS or Linux):

```sh
pip install "palette-thief[app]"
palette-thief app                  # opens a drag-and-drop window
```

**On the command line:**

```sh
palette-thief transfer sunset.jpg forest.jpg -o forest-at-dusk.png   # repaint the forest in the sunset's colours
palette-thief extract sunset.jpg -k auto                             # show the sunset's main colours
palette-thief extract sunset.jpg -o brand.css                        # save them for your website
palette-thief contrast sunset.jpg -k 5                               # which colours are readable on which
palette-thief video sunset.jpg clip.gif -o clip-at-dusk.gif          # recolour an animation
```

No photo to hand? Use a built-in one: `scene:sunset`, `scene:forest` or `scene:neon`. Run `palette-thief COMMAND --help` for every option, or see the [guide](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#command-line).

## For developers

### Python

```sh
pip install palette-thief          # needs only NumPy and Pillow
```

```python
from palette_thief import load_image, palette, transfer, save_image

colours, shares = palette(load_image("sunset.jpg"), k="auto")      # the sunset's main colours
forest = load_image("forest.jpg")
save_image(transfer(forest, colours, source_shares=shares), "forest-at-dusk.png")
```

You can also save a recolouring as a reusable plan and apply it to many pictures, use masks to repaint only part of a picture, and work with wide-gamut (Display P3), 16-bit and HDR images. The [guide](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#python) shows how, and the [API reference](https://marrkann08-max.github.io/palette-thief/api/palette_thief.html) documents every function.

### JavaScript

The browser app's engine is a plain JavaScript module with no dependencies. It isn't on npm yet, so import it straight from the app's site:

```js
import { palette, transfer, exportPalette } from "https://marrkann08-max.github.io/palette-thief/palette.js";

const { colours, shares } = palette(rgb, "auto");               // rgb: Float64Array of 0..1 triples
const out = transfer(rgb2, height, width, colours, { shares });
```

See [js/README.md](https://github.com/marrkann08-max/palette-thief/blob/main/js/README.md) and [what the JavaScript version covers](https://github.com/marrkann08-max/palette-thief/blob/main/docs/COMPATIBILITY.md).

### GitHub Action

Turn a brand image into design tokens on every push:

```yaml
- uses: marrkann08-max/palette-thief@main
  with:
    image: assets/brand.jpg
    output: tokens/brand.tokens.json
```

More options are in the [guide](https://github.com/marrkann08-max/palette-thief/blob/main/docs/GUIDE.md#github-action).

## How it works

1. **Find the colours.** Sample the picture and group similar pixels together, in a colour space where equal distances look equally different to people (CIELAB).
2. **Pair them up.** Match each colour of your photo to a colour of the source using *optimal transport*: colours are paired by how much of each picture they cover, so a sky that fills half your photo can't all turn into a colour that covers 5% of the source.
3. **Repaint smoothly.** Shift every pixel towards its new colour, smoothing the change so it follows real edges and doesn't make grain or noise worse.
4. **Keep colours showable.** Colours a screen can't display are toned down gently, keeping their lightness and hue, instead of being clipped.

The [technical report](https://github.com/marrkann08-max/palette-thief/blob/main/docs/REPORT.md) has the maths, and [ARCHITECTURE.md](https://github.com/marrkann08-max/palette-thief/blob/main/docs/ARCHITECTURE.md) how the code is organised.

## Good to know

- It matches colours, not objects: it doesn't know what's sky and what's skin. Use a mask or pick one colour to repaint when you want only part of a picture to change.
- Very high-contrast photos can lose a little fine texture.
- Big pictures take a few seconds, since everything runs on your own computer, without a GPU.
- Video files (MP4, MOV) aren't supported yet: GIFs, animated WebP/PNG and folders of frames are.

The [technical report](https://github.com/marrkann08-max/palette-thief/blob/main/docs/REPORT.md#11-limitations) lists every known limitation in detail.

## Contributing

```sh
git clone https://github.com/marrkann08-max/palette-thief.git
cd palette-thief
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[app]" --group dev
pytest && ruff check . && pyright
```

[CONTRIBUTING.md](https://github.com/marrkann08-max/palette-thief/blob/main/CONTRIBUTING.md) explains how to help, and the [changelog](https://github.com/marrkann08-max/palette-thief/blob/main/CHANGELOG.md) lists each release's changes.

Palette Thief began as Day 020 of my [30 Days, 30 Projects](https://github.com/marrkann08-max/100-days-ai-ml) series.

## License

[MIT](https://github.com/marrkann08-max/palette-thief/blob/main/LICENSE) © 2026 Keshav Markan
