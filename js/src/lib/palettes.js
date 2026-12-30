// Palettes: the dominant colours of a picture, how many a person would tell apart, colour masks and posterising.
import { labToRgb, okDist2, rgbToLab, rgbToOk, roundEven } from "./colour.js";
import { kmeans, nearest, rng, samplePixels } from "./kmeans.js";
import { checkAlpha, checkColour, checkColours, checkPixels } from "./validate.js";

// ---------- palettes ----------

/** Distinct 8-bit colours among sampled pixels: their mean colours (flat) and counts. */
export function distinct(px) {
  const groups = new Map();
  for (let i = 0; i < px.length; i += 3) {
    const key = roundEven(px[i] * 255) * 65536 + roundEven(px[i + 1] * 255) * 256 + roundEven(px[i + 2] * 255);
    let g = groups.get(key);
    if (!g) groups.set(key, (g = [0, 0, 0, 0]));
    g[0] += px[i]; g[1] += px[i + 1]; g[2] += px[i + 2]; g[3]++;
  }
  // Ordered by 8-bit colour value, as NumPy's unique() orders them, so ties break the same way.
  return [...groups.entries()].sort((a, b) => a[0] - b[0]).map((e) => e[1]);
}

const VIVID_CHROMA = 30, VIVID_POWER = 4;

/** Dominant colours (same steps as palette): {colours: [[r,g,b], ...], shares: [...]}, most common first. A picture
 *  with k or fewer distinct colours gets exactly those, so there can be fewer than k. vivid (0 to 1) favours
 *  colourful pixels; shares stay unweighted. */
export function palette(rgb, k = 6, seed = 0, alpha = null, vivid = 0, locked = []) {
  if (!(vivid >= 0 && vivid <= 1)) throw new Error("vivid must be between 0 and 1");
  checkPixels(rgb); checkAlpha(alpha, rgb.length / 3);
  if (locked.length) checkColours(locked, "locked colours");
  if (k === "auto") k = chooseK(rgb, seed, alpha);
  if (locked.length) return paletteAround(rgb, Math.max(k, locked.length), seed, alpha, locked);
  const px = samplePixels(rgb, vivid === 0 ? 6000 : 60000, seed, alpha);
  const groups = distinct(px);
  let colours, count;
  if (groups.length <= k) {
    colours = groups.map((g) => [g[0] / g[3], g[1] / g[3], g[2] / g[3]]);
    count = groups.map((g) => g[3]);
  } else {
    const lab = rgbToLab(px), n = px.length / 3;
    let centres, labels;
    if (vivid === 0) {
      ({ centres, labels } = kmeans(lab, k, { seed, restarts: "auto" }));
    } else {
      // Weighted sample without replacement (Efraimidis and Spirakis): keep the m largest u^(1/w).
      const rand = rng(seed + 2), keys = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        const w = (1 + Math.hypot(lab[3 * i + 1], lab[3 * i + 2]) / VIVID_CHROMA) ** (VIVID_POWER * vivid);
        keys[i] = Math.log(rand() || Number.MIN_VALUE) / w;
      }
      const m = Math.min(6000, n);
      const pick = [...keys.keys()].sort((a, b) => keys[b] - keys[a]).slice(0, m);
      const chosen = new Float64Array(3 * m);
      pick.forEach((i, j) => chosen.set(lab.subarray(3 * i, 3 * i + 3), 3 * j));
      ({ centres } = kmeans(chosen, k, { seed, restarts: "auto" }));
      labels = new Int32Array(n);
      for (let i = 0; i < n; i++) labels[i] = nearest(lab, 3 * i, centres, k)[0];
    }
    const flat = labToRgb(centres);
    colours = [...Array(k).keys()].map((j) => [flat[3 * j], flat[3 * j + 1], flat[3 * j + 2]]);
    count = new Array(k).fill(0);
    for (const l of labels) count[l]++;
  }
  const total = count.reduce((a, b) => a + b, 0);
  const order = [...colours.keys()].sort((a, b) => count[b] - count[a] || a - b);
  return { colours: order.map((j) => colours[j]), shares: order.map((j) => count[j] / total) };
}

/** A palette that keeps the locked colours exactly and finds the rest around them (the demo's editor). */
function paletteAround(rgb, k, seed, alpha, locked) {
  const px = samplePixels(rgb, 6000, seed, alpha), lab = rgbToLab(px), n = px.length / 3;
  const fixed = rgbToLab(Float64Array.from(locked.flat()));
  const kk = Math.min(k, n + locked.length);
  const { centres, labels } = kmeans(lab, kk, { seed, fixed, restarts: "auto" });
  const flat = labToRgb(centres);
  const colours = [...Array(kk).keys()].map((j) => (j < locked.length ? locked[j].slice() : [flat[3 * j], flat[3 * j + 1], flat[3 * j + 2]]));
  const count = new Array(kk).fill(0);
  for (const l of labels) count[l]++;
  const order = [...colours.keys()].sort((a, b) => count[b] - count[a] || a - b);
  return { colours: order.map((j) => colours[j]), shares: order.map((j) => count[j] / n) };
}

// ---------- how many colours (as core.choose_k) ----------

const AUTO_K_MAX = 12, AUTO_DISTINCT = 0.06, AUTO_MIN_SHARE = 0.01;

/** How many colours a picture has that a person would tell apart (same steps as choose_k). */
export function chooseK(rgb, seed = 0, alpha = null) {
  checkPixels(rgb); checkAlpha(alpha, rgb.length / 3);
  const px = samplePixels(rgb, 6000, seed, alpha), groups = distinct(px);
  let cols, share;
  if (groups.length <= AUTO_K_MAX) {
    cols = groups.map((g) => rgbToOk([g[0] / g[3], g[1] / g[3], g[2] / g[3]]));
    const total = groups.reduce((t, g) => t + g[3], 0);
    share = groups.map((g) => g[3] / total);
  } else {
    const { centres, labels } = kmeans(rgbToLab(px), AUTO_K_MAX, { seed, restarts: "auto" });
    const flat = labToRgb(centres);
    cols = [...Array(AUTO_K_MAX).keys()].map((j) => rgbToOk([flat[3 * j], flat[3 * j + 1], flat[3 * j + 2]]));
    share = new Array(AUTO_K_MAX).fill(0);
    for (const l of labels) share[l] += 1 / labels.length;
  }
  while (cols.length > 1) {
    let bi = 0, bj = 1, bd = Infinity;
    for (let i = 0; i < cols.length; i++) {
      for (let j = 0; j < cols.length; j++) {
        if (i === j) continue;
        const d = Math.sqrt(okDist2(cols[i], cols[j]));
        if (d < bd) { bd = d; bi = i; bj = j; }
      }
    }
    let small = 0;
    for (let i = 1; i < share.length; i++) if (share[i] < share[small]) small = i;
    if (bd < AUTO_DISTINCT) {
      const t = share[bi] + share[bj];
      cols[bi] = cols[bi].map((v, c) => (v * share[bi] + cols[bj][c] * share[bj]) / t);
      share[bi] = t;
      cols.splice(bj, 1); share.splice(bj, 1);
    } else if (share[small] < AUTO_MIN_SHARE) {
      cols.splice(small, 1); share.splice(small, 1);
    } else break;
  }
  return cols.length;
}

// ---------- selecting part of a picture (as core.colour_mask) ----------

/** 1 near colour, 0 more than tolerance + softness away (CIELAB distance), smooth between. */
export function colourMask(rgb, colour, tolerance = 15, softness = 10) {
  checkPixels(rgb); checkColour(colour);
  const lab = rgbToLab(rgb), t = rgbToLab(Float64Array.from(colour)), out = new Float64Array(rgb.length / 3);
  for (let i = 0, p = 0; i < lab.length; i += 3, p++) {
    const d = Math.sqrt((lab[i] - t[0]) ** 2 + (lab[i + 1] - t[1]) ** 2 + (lab[i + 2] - t[2]) ** 2);
    const x = Math.min(1, Math.max(0, (tolerance + softness - d) / Math.max(softness, 1e-6)));
    out[p] = x * x * (3 - 2 * x);
  }
  return out;
}

// ---------- posterising ----------

/** Repaint every pixel with its nearest palette colour (measured in Lab). */
export function posterise(rgb, colours) {
  checkPixels(rgb); checkColours(colours);
  const pal = rgbToLab(Float64Array.from(colours.flat()));
  const lab = rgbToLab(rgb), out = new Float64Array(rgb.length), k = colours.length;
  for (let i = 0; i < rgb.length; i += 3) {
    const c = colours[nearest(lab, i, pal, k)[0]];
    out[i] = c[0]; out[i + 1] = c[1]; out[i + 2] = c[2];
  }
  return out;
}
