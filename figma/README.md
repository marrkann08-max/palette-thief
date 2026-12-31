# Palette Thief for Figma

Take the colours of any image on your canvas, and repaint other images in them, without leaving Figma.

- **Take colours from an image.** Select a layer with an image fill, choose how many colours (or Auto), and press *Take colours*.
- **Use them.** Add them as **colour styles** or a **variable collection**, insert a frame of labelled **swatches**, or copy them as hex, CSS, Tailwind, SCSS, design tokens or JSON. Click a colour to copy its hex code.
- **Repaint other images in those colours.** Select images (or frames holding them) and press *Repaint selected images*. Each image fill is replaced by its repainted copy, keeping its crop, scale and filters. Undo with Ctrl/Cmd+Z.

It uses the same engine as the [Palette Thief browser app](https://marrkann08-max.github.io/palette-thief/): colours paired by optimal transport and edge-aware smoothing, so a repaint keeps the photo's detail. Everything runs inside Figma: the plugin has no network access, and no image leaves your computer.

## Try it in the Figma desktop app

1. Get this folder: clone the repository or download it as a ZIP from GitHub.
2. In Figma's desktop app, open a design file, then **Plugins → Development → Import plugin from manifest…** and choose `figma/manifest.json`.
3. Run it from **Plugins → Development → Palette Thief**.

## Working on it

The files Figma loads are built from the sources:

| File | What it is |
|---|---|
| `src/code.js` | The main code, which talks to the document: reads image fills, writes repainted images, adds styles, variables and swatches. |
| `src/ui.html`, `src/ui.js` | The interface, which decodes images and runs the engine. |
| `build.mjs` | Builds `code.js` and `ui.html`, inlining the engine from `js/src/` (a Figma interface must be one file). No dependencies. |
| `test/plugin.test.mjs` | The inlined engine against the real one, and `code.js` against a stand-in for the Figma API. |

After changing anything in `src/` or `js/src/`, run `node figma/build.mjs`. The tests (`npm test` in `js/`, and `tests/e2e/test_figma_ui.py`, which drives the interface in Chromium, Firefox and WebKit) fail if the built files are out of date.

## Publishing to Figma Community

The `id` in `manifest.json` is a placeholder for development. To publish, create the plugin from your Figma account (**Plugins → Development → New plugin**), copy the ID Figma gives it into `manifest.json`, rebuild, and publish from **Plugins → Development → Palette Thief → Publish**. Figma reviews new plugins before they appear in the Community. The listing's icon (128 × 128) and cover (1920 × 1080) are [assets/icon.png](assets/icon.png) and [assets/cover.png](assets/cover.png), and the carousel pictures are [assets/carousel-1.png](assets/carousel-1.png) and [assets/carousel-2.png](assets/carousel-2.png). `python figma/make_assets.py` redraws them from the promo video's real repaints (public-domain and CC0 photos, credited on each picture).
