// Input checks shared by the public functions, matching the Python library's (core/validation.py and
// export._check): a bad picture or palette is refused with a clear message instead of giving NaN colours
// or a confusing error deep inside an algorithm.

const isNumber = (v) => typeof v === "number" && Number.isFinite(v);

/** A flat RGB picture: a non-empty array of numbers in [0, 1], three per pixel, and (when given) exactly
 *  h * w pixels. */
export function checkPixels(rgb, h = null, w = null, name = "the picture") {
  if (rgb == null || typeof rgb.length !== "number") throw new TypeError(`${name} must be an array of RGB values`);
  if (!rgb.length) throw new Error(`${name} is empty`);
  if (rgb.length % 3) throw new Error(`${name} must hold three values (R, G, B) per pixel; got ${rgb.length} values`);
  if (h !== null || w !== null) {
    if (!Number.isInteger(h) || !Number.isInteger(w) || h < 1 || w < 1)
      throw new Error(`height and width must be whole numbers of at least 1, got ${h} and ${w}`);
    if (rgb.length !== h * w * 3)
      throw new Error(`${name} holds ${rgb.length / 3} pixels, not the ${h} × ${w} = ${h * w} its height and width say`);
  }
  for (let i = 0; i < rgb.length; i++) {
    const v = rgb[i];
    if (!isNumber(v)) throw new Error(`${name} contains NaN or infinite values`);
    if (v < 0 || v > 1) throw new Error(`${name}'s values must be in [0, 1]`);
  }
}

/** Optional alpha: one value in [0, 1] per pixel. */
export function checkAlpha(alpha, pixels) {
  if (alpha == null) return;
  if (typeof alpha.length !== "number" || alpha.length !== pixels)
    throw new Error(`alpha must have one value per pixel (${pixels}), got ${alpha?.length}`);
  for (let i = 0; i < alpha.length; i++)
    if (!isNumber(alpha[i]) || alpha[i] < 0 || alpha[i] > 1) throw new Error("alpha values must be finite and in [0, 1]");
}

/** Palette colours: a non-empty list of [r, g, b], each a number in [0, 1]. */
export function checkColours(colours, name = "palette colours") {
  if (!Array.isArray(colours) || !colours.length) throw new Error(`${name} must be a non-empty list of [r, g, b]`);
  for (const c of colours) checkColour(c, name);
}

/** One colour: [r, g, b], each a number in [0, 1]. */
export function checkColour(c, name = "a colour") {
  if (!c || typeof c.length !== "number" || c.length !== 3) throw new Error(`${name} must be [r, g, b], got ${JSON.stringify(c)}`);
  for (let i = 0; i < 3; i++) {
    if (!isNumber(c[i])) throw new Error(`${name} must be finite numbers, got ${JSON.stringify(Array.from(c))}`);
    if (c[i] < 0 || c[i] > 1) throw new Error(`${name} must be RGB values in [0, 1], got ${JSON.stringify(Array.from(c))}`);
  }
}

/** Shares or masses: one finite number per item. By default none may be negative and they may not all be zero;
 *  { negative: true } lets negative ones through (transport counts them as zero, as Python's does), and
 *  { zero: true } allows all zeros (an export's shares). */
export function checkWeights(w, n, name = "shares", { negative = false, zero = false } = {}) {
  if (!w || typeof w.length !== "number" || w.length !== n) throw new Error(`${name} must be one number per item: expected ${n}, got ${w?.length}`);
  let total = 0;
  for (let i = 0; i < w.length; i++) {
    if (!isNumber(w[i])) throw new Error(`${name} must be finite numbers (found NaN or infinity)`);
    if (w[i] < 0 && !negative) throw new Error(`${name} must be finite and not negative`);
    total += Math.max(w[i], 0);
  }
  if (!zero && !(total > 0)) throw new Error(`${name} must not all be zero (or negative): there is nothing to move`);
}
