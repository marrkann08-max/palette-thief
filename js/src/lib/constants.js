// The colour-space constants both the JavaScript and the WebAssembly kernels use (wrap() in wasm.js copies them
// into the kernels' memory), as in src/palette_thief/core.py.

// sRGB D65 -> XYZ, and the white point.
export const M = [0.4124564, 0.3575761, 0.1804375, 0.2126729, 0.7151522, 0.072175, 0.0193339, 0.119192, 0.9503041];
export const WHITE = [0, 3, 6].map((r) => M[r] + M[r + 1] + M[r + 2]);   // so white is exactly L=100, a=b=0
export const M_INV = invert3(M);
export const EPS = 216 / 24389, KAPPA = 24389 / 27;

export function invert3(m) {
  const [a, b, c, d, e, f, g, h, i] = m;
  const A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g;
  const det = a * A + b * B + c * C;
  return [A, -(b * i - c * h), b * f - c * e, B, a * i - c * g, -(a * f - c * d), C, -(a * h - b * g), a * e - b * d]
    .map((v) => v / det);
}

// OKLab (Ottosson, 2020), used only to bring colours a screen can't show back into range.
export const OK_M1 = [0.4122214708, 0.5363325363, 0.0514459929, 0.2119034982, 0.6806995451, 0.1073969566,
  0.0883024619, 0.2817188376, 0.6299787005];
export const OK_M2 = [0.2104542553, 0.7936177850, -0.0040720468, 1.9779984951, -2.4285922050, 0.4505937099,
  0.0259040371, 0.7827717662, -0.8086757660];
export const OK_M1_INV = invert3(OK_M1), OK_M2_INV = invert3(OK_M2);
