// Contrast and harmony (as design.py).
import { clip01, gam, lin, mapIntoGamut, okToLinear, rgbToOk } from "./colour.js";
import { to255 } from "./export.js";

export const AA = 4.5;
export const AA_LARGE = 3;
export const AAA = 7;
export const luminance = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
export function contrastRatio(a, b) {
  const la = luminance(a), lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}
export const bestTextColour = (bg) => (contrastRatio([0, 0, 0], bg) >= contrastRatio([1, 1, 1], bg) ? [0, 0, 0] : [1, 1, 1]);

function fromOklch(L, C, h) {
  let c = okToLinear([L, C * Math.cos(h), C * Math.sin(h)]);
  if (c.some((v) => v < -1e-7 || v > 1 + 1e-7)) c = mapIntoGamut(c);
  return c.map((v) => gam(clip01(v)));
}

/** Each channel as it is exported: rounded to 8 bits (what toHex writes), back in [0, 1]. */
export function round8(c) {
  return c.map((v) => to255(v) / 255);
}

/** The most contrast any colour can have on bg: black's or white's, whichever is higher. */
export function bestContrast(bg) {
  return Math.max(contrastRatio([0, 0, 0], bg), contrastRatio([1, 1, 1], bg));
}

/**
 * The colour nearest to colour, changed only in OKLCh lightness, that reaches ratio on background once it is
 * rounded to 8 bits (as exported, e.g. as hex). A colour that already passes is returned as it is; a found one is
 * returned rounded, so its contrast is exactly what was checked. When no colour can reach ratio on bg, black or white
 * (whichever reads better) is returned, or with { strict: true } an Error is thrown.
 */
export function readable(colour, bg, ratio = AA, { strict = false } = {}) {
  if (!(ratio >= 1 && ratio <= 21)) throw new Error("ratio must be between 1 and 21");
  const passes = (x) => contrastRatio(round8(x), bg) >= ratio;
  if (passes(colour)) return colour.slice();
  const [L, a, b] = rgbToOk(colour), C = Math.hypot(a, b), h = Math.atan2(b, a);
  let best = null;
  for (const end of [0, 1]) {
    if (!passes(fromOklch(end, C, h))) continue;
    let lo = end === 0 ? end : L, hi = end === 0 ? L : end;
    for (let s = 0; s < 30; s++) {
      const mid = (lo + hi) / 2, ok = passes(fromOklch(mid, C, h));
      if (end === 0) { if (ok) lo = mid; else hi = mid; } else if (ok) hi = mid; else lo = mid;
    }
    const found = end === 0 ? lo : hi;
    if (best === null || Math.abs(found - L) < Math.abs(best - L)) best = found;
  }
  if (best !== null) return round8(fromOklch(best, C, h));
  if (strict) {
    throw new Error(`no colour reaches ${ratio}:1 on this background; the most any can is ${bestContrast(bg).toFixed(2)}:1`);
  }
  return bestTextColour(bg);
}

export const HARMONIES = { complementary: [180], analogous: [-30, 30], triadic: [120, 240], "split-complementary": [150, 210], tetradic: [90, 180, 270] };
/** Partners turned around the OKLCh hue circle at the same lightness and chroma (as design.harmonies). */
export function harmonies(colour) {
  const [L, a, b] = rgbToOk(colour), C = Math.hypot(a, b), h = Math.atan2(b, a);
  return Object.fromEntries(Object.entries(HARMONIES).map(([name, turns]) =>
    [name, [colour.slice(), ...turns.map((t) => fromOklch(L, C, h + (t * Math.PI) / 180))]]));
}
