// Colour spaces: sRGB D65 <-> CIELAB, and OKLab for bringing colours a screen can't show back into range.
import { EPS, KAPPA, M, M_INV, OK_M1, OK_M1_INV, OK_M2, OK_M2_INV, WHITE } from "./constants.js";
import { kernels } from "./wasm.js";

export const lin = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
export const fLab = (t) => (t > EPS ? Math.cbrt(t) : (KAPPA * t + 16) / 116);

// No WebAssembly here: its time goes on Math.pow and Math.cbrt, which are no faster in WebAssembly, so copying the
// pixels in and out made it slower (js/README.md). transfer() uses the kernel inside its single pass over the picture.
export function rgbToLab(rgb) {
  const out = new Float64Array(rgb.length);
  for (let i = 0; i < rgb.length; i += 3) {
    const r = lin(rgb[i]), g = lin(rgb[i + 1]), b = lin(rgb[i + 2]);
    const fx = fLab((M[0] * r + M[1] * g + M[2] * b) / WHITE[0]);
    const fy = fLab((M[3] * r + M[4] * g + M[5] * b) / WHITE[1]);
    const fz = fLab((M[6] * r + M[7] * g + M[8] * b) / WHITE[2]);
    out[i] = 116 * fy - 16; out[i + 1] = 500 * (fx - fy); out[i + 2] = 200 * (fy - fz);
  }
  return out;
}

const finv = (f) => (f ** 3 > EPS ? f ** 3 : (116 * f - 16) / KAPPA);
export const gam = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.max(c, 0) ** (1 / 2.4) - 0.055);
export const clip01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
/** Round to the nearest whole number, halves to even, as Python's round and NumPy's np.round do (Math.round rounds
 * halves up): 76.5 -> 76, 77.5 -> 78. So 8-bit codes, distinct colours and rank picks agree with Python's. */
export const roundEven = (x) => {
  const r = Math.round(x);
  return r - x === 0.5 && r % 2 !== 0 ? r - 1 : r;
};

const GAMUT_JND = 0.02, GAMUT_STEPS = 14;

export const mul3 = (m, x, y, z, f = (v) => v) => [
  f(m[0] * x + m[1] * y + m[2] * z), f(m[3] * x + m[4] * y + m[5] * z), f(m[6] * x + m[7] * y + m[8] * z)];
export const linearToOk = ([r, g, b]) => mul3(OK_M2, ...mul3(OK_M1, r, g, b, Math.cbrt));
export const okToLinear = ([l, a, b]) => mul3(OK_M1_INV, ...mul3(OK_M2_INV, l, a, b, (v) => v * v * v));
const clip3 = (c) => c.map(clip01);
export const okDist2 = (p, q) => (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2;

/** Linear sRGB a screen can't show -> the nearest it can, keeping lightness and hue (CSS Color 4; see core/colourspace.py). */
export function mapIntoGamut(rgbLin) {
  const ok = linearToOk(rgbLin);
  if (ok[0] >= 1 - 1e-12) return [1, 1, 1];   // the round trip from L = 1 can land a few ulps below it
  if (ok[0] <= 1e-12) return [0, 0, 0];
  let out = clip3(okToLinear(ok));
  if (okDist2(linearToOk(out), ok) < GAMUT_JND ** 2) return out;
  let lo = 0, hi = 1;
  for (let step = 0; step < GAMUT_STEPS; step++) {
    const mid = (lo + hi) / 2, cand = [ok[0], ok[1] * mid, ok[2] * mid];
    const lin = okToLinear(cand), clipped = clip3(lin);
    const inside = lin.every((v, c) => v === clipped[c]);
    const near = okDist2(linearToOk(clipped), cand) < GAMUT_JND ** 2;
    if (inside || near) out = clipped;
    if (near && !inside) break;
    if (inside) lo = mid; else hi = mid;
  }
  return out;
}

/** CIELAB -> sRGB in [0, 1]. gamut "clip" clips each channel; "map" keeps hue and lightness (as core.lab_to_rgb). */
export function labToRgb(lab, gamut = "clip") {
  const fast = kernels();
  if (fast && lab.length % 3 === 0) return fast.convert(fast.e.labToRgb, lab, gamut === "map" ? 1 : 0);
  const out = new Float64Array(lab.length);
  for (let i = 0; i < lab.length; i += 3) {
    const fy = (lab[i] + 16) / 116;
    const x = finv(fy + lab[i + 1] / 500) * WHITE[0], y = finv(fy) * WHITE[1], z = finv(fy - lab[i + 2] / 200) * WHITE[2];
    let c = mul3(M_INV, x, y, z);
    if (gamut === "map" && c.some((v) => v < -1e-7 || v > 1 + 1e-7)) c = mapIntoGamut(c);
    out[i] = clip01(gam(c[0])); out[i + 1] = clip01(gam(c[1])); out[i + 2] = clip01(gam(c[2]));
  }
  return out;
}

export const rgbToOk = (c) => linearToOk([lin(c[0]), lin(c[1]), lin(c[2])]);
