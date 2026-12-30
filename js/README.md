# palette-thief (JavaScript)

The JavaScript engine of [Palette Thief](https://github.com/marrkann08-max/palette-thief): the same code the [browser app](https://marrkann08-max.github.io/palette-thief/) runs, checked against the Python package by its test suite. Plain ES modules, no dependencies; works in browsers, web workers and Node 18+.

It isn't published on npm yet. Until it is, import it from the browser app's site (served with CORS, so any page
can), or copy `js/src/` into your project:

```js
import { palette, transfer, contrastRatio, readable, exportPalette, toHex }
  from "https://marrkann08-max.github.io/palette-thief/palette.js";

// rgb: Float64Array of [r, g, b, r, g, b, ...] in 0..1 (e.g. from canvas ImageData / 255)
const { colours, shares } = palette(sourceRgb, "auto");          // as many colours as a person would tell apart
const repainted = transfer(targetRgb, height, width, colours, { shares });   // optimal-transport colour transfer
console.log(colours.map(toHex), exportPalette(colours, shares, "tokens", "brand"));

contrastRatio([0, 0, 0], [1, 1, 1]);                              // 21
readable([0.95, 0.6, 0.2], [1, 1, 1], 4.5);                      // the nearest orange that passes WCAG AA on white
```

Types are included. See the [main README](https://github.com/marrkann08-max/palette-thief#readme) for how the methods work and how they compare.

## WebAssembly

The busiest loops also exist as WebAssembly with SIMD ([`wasm/kernels.ts`](wasm/kernels.ts), AssemblyScript), used automatically where the runtime has WebAssembly SIMD (every current browser, Node 16.4+). The bytes are embedded in `palette-wasm.js` and compiled synchronously on first use, so there is nothing to fetch or set up and the API stays synchronous. Elsewhere, or where compiling is refused (a Content-Security-Policy without `wasm-unsafe-eval`), the plain JavaScript runs instead; it gives the same answers: k-means finds exactly the same clusters, and colours differ at most in the last bit of a floating-point number.

```js
import { acceleration, setAcceleration } from "https://marrkann08-max.github.io/palette-thief/palette.js";
acceleration();          // "wasm-simd" or "js"
setAcceleration(false);  // always use the plain JavaScript
```

`node bench.mjs` (in a source checkout) times both on a synthetic 1.5 megapixel picture. On one laptop (AMD Ryzen 7 5825U, Windows 11, Node 24, while other work was running, so the fastest of 9 runs is taken; expect other machines and browsers to differ):

| | JavaScript | WebAssembly | speed-up |
|---|---:|---:|---:|
| `palette(rgb, 6)` | 47 ms | 25 ms | 1.9x |
| `palette(rgb, "auto")` | 171 ms | 83 ms | 2.1x |
| `transfer(...)` | 779 ms | 533 ms | 1.5x |
| `transfer(..., { smooth: false })` | 724 ms | 560 ms | 1.3x |
| `labToRgb(lab, "clip")` | 244 ms | 104 ms | 2.3x |
| `labToRgb(lab, "map")`, colours a screen can't show | 1055 ms | 248 ms | 4.3x |

Repeated runs on the busy machine moved the speed-ups by up to a third either way (`palette` 1.4 to 2.1x, `transfer` 1.3 to 1.6x).

The k-means kernel compares two points at a time with SIMD; the colour conversions spend their time in `pow` and `cbrt`, which have no vector instructions, so they gain from avoiding allocations rather than from SIMD. A WebAssembly `rgbToLab` gained nothing on its own (0.9 to 1.0x: copying the pixels in and out cost what the kernel saved), so `rgbToLab` stays JavaScript; `transfer` uses the kernel inside its single pass over the picture. Rebuild the kernels with `npm run build:wasm` (the build is deterministic, and CI checks the committed `.wasm` matches its source).

## Source layout

In the [repository](https://github.com/marrkann08-max/palette-thief/tree/main/js), `js/` owns the library; the website in `docs/` only uses it.

| Path | What it is |
|---|---|
| `src/palette.js` | The public API (`palette-thief`): re-exports the functions from `src/lib/`. |
| `src/lib/*.js` | The code, by topic: `colour` (sRGB, CIELAB, OKLab, gamut), `constants` (matrices shared with the WebAssembly), `wasm` (loading the kernels), `kmeans`, `palettes`, `transport`, `transfer`, `design` (contrast, harmonies), `export`. Internal: import `palette.js`, not these. |
| `src/palette-async.js`, `src/palette-worker-api.js` | `palette-thief/async` and `palette-thief/worker`: the functions as promises, run in a worker. |
| `src/palette-wasm.js`, `src/palette.wasm` | The WebAssembly kernels, built from `wasm/kernels.ts` by `build-wasm.mjs` (committed). |
| `palette.d.ts`, `palette-async.d.ts` | The types. |
| `copy.mjs` | Copies `src/` to the top of `js/` for the package (`npm pack`, `npm test`); those copies are not committed. |
| `sync-docs.mjs` | Copies the files the website imports into `docs/` (`npm run build:docs`). GitHub Pages serves `docs/` without a build, so the copies are committed; `npm test` fails if they differ from `src/`, and `sw-version.mjs` checks the service worker caches them all. |

Edit `src/`, never the copies in `docs/`; then run `npm run build:docs` and `node sw-version.mjs`, and `npm test`.

MIT licence.
