# palette-thief (JavaScript)

The JavaScript engine of [Palette Thief](https://github.com/marrkann08-max/palette-thief): the same code the [browser app](https://marrkann08-max.github.io/palette-thief/) runs, checked against the Python package by its test suite. One file, no dependencies; works in browsers, web workers and Node 18+.

```sh
npm install palette-thief
```

```js
import { palette, transfer, contrastRatio, readable, exportPalette, toHex } from "palette-thief";

// rgb: Float64Array of [r, g, b, r, g, b, ...] in 0..1 (e.g. from canvas ImageData / 255)
const { colours, shares } = palette(sourceRgb, "auto");          // as many colours as a person would tell apart
const repainted = transfer(targetRgb, height, width, colours, { shares });   // optimal-transport colour transfer
console.log(colours.map(toHex), exportPalette(colours, shares, "tokens", "brand"));

contrastRatio([0, 0, 0], [1, 1, 1]);                              // 21
readable([0.95, 0.6, 0.2], [1, 1, 1], 4.5);                      // the nearest orange that passes WCAG AA on white
```

Types are included. See the [main README](https://github.com/marrkann08-max/palette-thief#readme) for how the methods work and how they compare.

MIT licence.
