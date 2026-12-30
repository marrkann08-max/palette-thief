// Palette Thief in the browser: a port of src/palette_thief/core.py and export.py.
// Images are Float64Array RGB triples in [0, 1], row by row. Nothing leaves the page.
//
// This file is the public API (the package's "." export): it re-exports the names below, and only these, from the
// modules in lib/. Anything else lib/ exports is internal and may change.
//
//   lib/constants.js   colour-space matrices, shared with the WebAssembly kernels
//   lib/colour.js      sRGB <-> CIELAB, OKLab, gamut mapping
//   lib/wasm.js        loading the WebAssembly SIMD kernels (palette-wasm.js), with plain JavaScript as the fallback
//   lib/kmeans.js      seeded random numbers, k-means, pixel sampling
//   lib/palettes.js    palettes, how many colours, colour masks, posterising
//   lib/transport.js   optimal transport (exact and Sinkhorn)
//   lib/transfer.js    colour transfer and its guided filter
//   lib/design.js      contrast, readable colours, harmonies
//   lib/export.js      hex, CSS, design tokens, ASE and the other export formats

export { labToRgb, rgbToLab } from "./lib/colour.js";
export { acceleration, setAcceleration } from "./lib/wasm.js";
export { kmeans, rng, samplePixels } from "./lib/kmeans.js";
export { chooseK, colourMask, palette, posterise } from "./lib/palettes.js";
export { transportPlan } from "./lib/transport.js";
export { boxMean, transfer } from "./lib/transfer.js";
export { AA, AA_LARGE, AAA, bestContrast, bestTextColour, contrastRatio, harmonies, HARMONIES, luminance, readable, round8 } from "./lib/design.js";
export { exportPalette, FORMATS, toAse, toHex } from "./lib/export.js";
