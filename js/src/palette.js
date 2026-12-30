// Palette Thief in the browser: a port of src/palette_thief/core.py and export.py.
// Images are Float64Array RGB triples in [0, 1], row by row. Nothing leaves the page.

import { WASM } from "./palette-wasm.js";

// ---------- colour spaces (sRGB D65 <-> CIELAB) ----------

const M = [0.4124564, 0.3575761, 0.1804375, 0.2126729, 0.7151522, 0.072175, 0.0193339, 0.119192, 0.9503041];
const WHITE = [0, 3, 6].map((r) => M[r] + M[r + 1] + M[r + 2]);   // so white is exactly L=100, a=b=0
const M_INV = invert3(M);
const EPS = 216 / 24389, KAPPA = 24389 / 27;

function invert3(m) {
  const [a, b, c, d, e, f, g, h, i] = m;
  const A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g;
  const det = a * A + b * B + c * C;
  return [A, -(b * i - c * h), b * f - c * e, B, a * i - c * g, -(a * f - c * d), C, -(a * h - b * g), a * e - b * d]
    .map((v) => v / det);
}

const lin = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
const fLab = (t) => (t > EPS ? Math.cbrt(t) : (KAPPA * t + 16) / 116);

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
const gam = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.max(c, 0) ** (1 / 2.4) - 0.055);
const clip01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

// OKLab (Ottosson, 2020), used only to bring colours a screen can't show back into range.
const OK_M1 = [0.4122214708, 0.5363325363, 0.0514459929, 0.2119034982, 0.6806995451, 0.1073969566,
  0.0883024619, 0.2817188376, 0.6299787005];
const OK_M2 = [0.2104542553, 0.7936177850, -0.0040720468, 1.9779984951, -2.4285922050, 0.4505937099,
  0.0259040371, 0.7827717662, -0.8086757660];
const OK_M1_INV = invert3(OK_M1), OK_M2_INV = invert3(OK_M2);
const GAMUT_JND = 0.02, GAMUT_STEPS = 14;

const mul3 = (m, x, y, z, f = (v) => v) => [
  f(m[0] * x + m[1] * y + m[2] * z), f(m[3] * x + m[4] * y + m[5] * z), f(m[6] * x + m[7] * y + m[8] * z)];
const linearToOk = ([r, g, b]) => mul3(OK_M2, ...mul3(OK_M1, r, g, b, Math.cbrt));
const okToLinear = ([l, a, b]) => mul3(OK_M1_INV, ...mul3(OK_M2_INV, l, a, b, (v) => v * v * v));
const clip3 = (c) => c.map(clip01);
const okDist2 = (p, q) => (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2;

/** Linear sRGB a screen can't show -> the nearest it can, keeping lightness and hue (CSS Color 4; see core.py). */
function mapIntoGamut(rgbLin) {
  const ok = linearToOk(rgbLin);
  if (ok[0] >= 1) return [1, 1, 1];
  if (ok[0] <= 0) return [0, 0, 0];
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

// ---------- WebAssembly acceleration ----------
//
// The busiest loops (CIELAB -> sRGB, the k-means nearest-centre search, and the end of transfer) also exist as
// WebAssembly with SIMD (js/wasm/kernels.ts, built into palette-wasm.js as base64). They are compiled on first use,
// synchronously, so the functions here stay synchronous. Without WebAssembly SIMD, or where compiling is refused (a
// Content-Security-Policy without 'wasm-unsafe-eval', or a browser that won't compile synchronously on its main
// thread), the JavaScript below is used instead; it is the reference, and gives the same answers: the kernels do
// the same f64 arithmetic in the same order (f32 would not pass the fixtures), so k-means finds the same clusters and
// colours differ at most in the last bit of a power, which differs between JavaScript engines anyway.

// The smallest module using a SIMD instruction (i8x16.splat), as in the wasm-feature-detect library.
const SIMD_PROBE = [0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11];
const CHUNK = 3 * 16384;   // values converted per call: big enough to amortise the call, small enough to stay in cache
let wanted = true, fast = null, tried = false;

function kernels() {
  if (!wanted) return null;
  if (fast || tried) return fast;
  tried = true;
  let bytes;
  try {
    if (typeof WebAssembly !== "object" || !WebAssembly.validate(new Uint8Array(SIMD_PROBE))) return null;
    bytes = Uint8Array.from(atob(WASM), (ch) => ch.charCodeAt(0));
    fast = wrap(new WebAssembly.Module(bytes));
  } catch {
    // Synchronous compilation refused: compile in the background and use JavaScript until it is ready.
    try { WebAssembly.compile(bytes).then((m) => { fast = wrap(m); }, () => {}); } catch { /* no WebAssembly after all */ }
  }
  return fast;
}

/** An instance of the kernels and helpers to lay out arrays in its memory (from its heap base up, reused by each call). */
function wrap(module) {
  const e = new WebAssembly.Instance(module, {}).exports, mem = e.memory;
  new Float64Array(mem.buffer, e.constants(), 57).set([...M, ...WHITE, ...M_INV, ...OK_M1, ...OK_M2, ...OK_M1_INV, ...OK_M2_INV]);
  const base = (e.heapBase() + 15) & ~15;
  const reserve = (bytes) => {
    const need = base + bytes - mem.buffer.byteLength;
    if (need > 0) mem.grow(Math.ceil(need / 65536));
  };
  return {
    e, mem, base, reserve,
    /** out = fn(src) for a flat array of triples, a chunk at a time. */
    convert(fn, src, arg) {
      const out = new Float64Array(src.length);
      reserve(2 * 8 * CHUNK);
      const a = new Float64Array(mem.buffer, base, CHUNK), b = new Float64Array(mem.buffer, base + 8 * CHUNK, CHUNK);
      for (let s = 0; s < src.length; s += CHUNK) {
        const len = Math.min(CHUNK, src.length - s);
        a.set(src.subarray ? src.subarray(s, s + len) : src.slice(s, s + len));
        fn(a.byteOffset, b.byteOffset, len / 3, arg);
        out.set(len === CHUNK ? b : b.subarray(0, len), s);
      }
      return out;
    },
    /** The end of a smoothed transfer in one pass over the picture, a band of rows at a time: CIELAB, plus the shift
     * interpolated from the guided filter's coefficients a and b (and scaled by the mask), back to sRGB. */
    repaint(rgb, h, w, a, b, ws, axes, mask, gamut) {
      const rows = Math.max(1, Math.floor(CHUNK / (3 * w))), band = 3 * rows * w;
      // a, b, then ylo, yhi, fy (h each), xlo, xhi, fx (w each), then a band of pixels, its CIELAB and its mask.
      const sizes = [a.length * 8, b.length * 8, 4 * h, 4 * h, 8 * h, 4 * w, 4 * w, 8 * w, 8 * band, 8 * band, 8 * band / 3];
      const at = [];
      let end = base;
      for (const s of sizes) { at.push(end); end += (s + 15) & ~15; }
      reserve(end - base);
      const view = (T, i, len) => new T(mem.buffer, at[i], len);
      view(Float64Array, 0, a.length).set(a);
      view(Float64Array, 1, b.length).set(b);
      [Int32Array, Int32Array, Float64Array, Int32Array, Int32Array, Float64Array].forEach((T, i) => view(T, 2 + i, axes[i].length).set(axes[i]));
      const px = view(Float64Array, 8, band), lab = view(Float64Array, 9, band), m = view(Float64Array, 10, band / 3);
      const out = new Float64Array(rgb.length), map = gamut === "map" ? 1 : 0;
      for (let y = 0; y < h; y += rows) {
        const r = Math.min(rows, h - y), len = 3 * r * w;
        px.set(rgb.subarray ? rgb.subarray(3 * y * w, 3 * y * w + len) : rgb.slice(3 * y * w, 3 * y * w + len));
        if (mask) m.set(mask.subarray ? mask.subarray(y * w, (y + r) * w) : mask.slice(y * w, (y + r) * w));
        e.rgbToLab(px.byteOffset, lab.byteOffset, r * w);
        e.upsample(lab.byteOffset, y, r, w, ws, at[0], at[1], at[2], at[3], at[4], at[5], at[6], at[7], mask ? m.byteOffset : 0);
        e.labToRgb(lab.byteOffset, px.byteOffset, r * w, map);
        out.set(len === band ? px : px.subarray(0, len), 3 * y * w);
      }
      return out;
    },
  };
}

/** Which engine does the heavy lifting: "wasm-simd" (WebAssembly with SIMD) or "js" (plain JavaScript). */
export function acceleration() {
  return kernels() ? "wasm-simd" : "js";
}

/** Use WebAssembly where it is available (true, the default) or always plain JavaScript (false). Returns acceleration(). */
export function setAcceleration(enabled) {
  wanted = Boolean(enabled);
  return acceleration();
}

// ---------- random numbers (seeded, so a picture always gives the same palette) ----------

export function rng(seed = 0) {
  let a = (seed + 0x9e3779b9) >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------- k-means ----------

function sqDist(x, i, c, j) {
  const a = x[i] - c[j], b = x[i + 1] - c[j + 1], d = x[i + 2] - c[j + 2];
  return a * a + b * b + d * d;
}

function nearest(x, i, centres, k) {
  let best = 0, bd = Infinity;
  for (let j = 0; j < k; j++) {
    const d = sqDist(x, i, centres, 3 * j);
    if (d < bd) { bd = d; best = j; }
  }
  return [best, bd];
}

const RESTART_GAIN = 0.005, RESTART_MAX = 8;   // as core._RESTART_GAIN and core._RESTART_MAX

/** Greedy k-means++ then Lloyd iterations on n points in 3-D. Returns {centres, labels, inertia}.
 * restarts: how many runs from different starts to keep the best of, or "auto" (as core.kmeans: restart until two
 * restarts in a row improve the best by less than 0.5%, at most 8 runs). */
export function kmeans(x, k, { iters = 30, seed = 0, fixed = null, restarts = 1 } = {}) {
  // fixed: flat Lab centres that stay where they are (locked palette colours); the rest are found around them.
  const n = x.length / 3, nf = fixed ? fixed.length / 3 : 0;
  if (k < 1) throw new Error("k must be at least 1");
  if (k > n + nf) throw new Error(`k=${k} is more than the ${n} points to cluster`);
  let best = lloyd(x, k, iters, rng(seed), fixed);
  if (restarts === "auto") {
    for (let r = 1, quiet = 0; r < RESTART_MAX && quiet < 2 && best.inertia > 0; r++) {
      const run = lloyd(x, k, iters, rng(seed + 7919 * r), fixed);
      const gain = (best.inertia - run.inertia) / best.inertia;
      if (run.inertia < best.inertia) best = run;
      quiet = gain < RESTART_GAIN ? quiet + 1 : 0;
    }
  } else {
    for (let r = 1; r < restarts; r++) {
      const run = lloyd(x, k, iters, rng(seed + 7919 * r), fixed);
      if (run.inertia < best.inertia) best = run;
    }
  }
  return best;
}

function lloyd(x, k, iters, rand, fixed) {
  const n = x.length / 3, nf = fixed ? fixed.length / 3 : 0;
  const centres = new Float64Array(3 * k);
  const fast = kernels(), K = fast ? wasmKMeans(fast, x, n, k) : jsKMeans(x, n, k);
  const { d2, dc, bestD, labels, sum, count } = K;
  let start = 1;
  if (nf) {
    centres.set(fixed, 0);
    K.nearest(centres, nf, null, d2);
    start = nf;
  } else {
    const first = Math.floor(rand() * n);
    centres.set(x.subarray(3 * first, 3 * first + 3), 0);
    K.dist(centres, 0, d2);
  }
  // Greedy k-means++, as in core.kmeans_pp_init: 2 + ln k candidates per centre, keeping the one that leaves the
  // least total squared distance.
  const trials = 2 + Math.floor(Math.log(k));
  let bestIdx;
  for (let j = start; j < k; j++) {
    let total = 0;
    for (let i = 0; i < n; i++) total += d2[i];
    if (!(total > 0)) {
      const idx = Math.floor(rand() * n);
      centres.set(x.subarray(3 * idx, 3 * idx + 3), 3 * j);
      continue;
    }
    let bestPot = Infinity;
    for (let t = 0; t < trials; t++) {
      let r = rand() * total, idx = 0;
      for (; idx < n - 1; idx++) { r -= d2[idx]; if (r <= 0) break; }
      centres.set(x.subarray(3 * idx, 3 * idx + 3), 3 * j);
      const pot = K.trial(centres, j);
      if (pot < bestPot) { bestPot = pot; bestD.set(dc); bestIdx = idx; }
    }
    centres.set(x.subarray(3 * bestIdx, 3 * bestIdx + 3), 3 * j);
    d2.set(bestD);
  }
  for (let it = 0; it < iters; it++) {
    K.assign(centres, k);
    let moved = false;
    for (let j = nf; j < k; j++) {
      if (!count[j]) continue;
      for (let c = 0; c < 3; c++) {
        const v = sum[3 * j + c] / count[j];
        if (Math.abs(v - centres[3 * j + c]) > 1e-4) moved = true;
        centres[3 * j + c] = v;
      }
    }
    if (!moved) break;
  }
  const inertia = K.nearest(centres, k, labels, null);
  return { centres, labels: fast ? labels.slice() : labels, inertia };
}

/** The inner loops of lloyd() for the n points x, in JavaScript. */
function jsKMeans(x, n, k) {
  const K = {
    d2: new Float64Array(n), dc: new Float64Array(n), bestD: new Float64Array(n), labels: new Int32Array(n),
    sum: new Float64Array(3 * k), count: new Float64Array(k),
    /** out[i] = squared distance from point i to centre j. */
    dist(centres, j, out) {
      for (let i = 0; i < n; i++) out[i] = sqDist(x, 3 * i, centres, 3 * j);
    },
    /** dc = min(d2, distance to centre j), returning its total. */
    trial(centres, j) {
      const { d2, dc } = K;
      let pot = 0;
      for (let i = 0; i < n; i++) { dc[i] = Math.min(d2[i], sqDist(x, 3 * i, centres, 3 * j)); pot += dc[i]; }
      return pot;
    },
    /** labels, and the sum and count of the points nearest each of the k centres. */
    assign(centres, k) {
      const { labels, sum, count } = K;
      sum.fill(0); count.fill(0);
      for (let i = 0; i < n; i++) {
        const j = nearest(x, 3 * i, centres, k)[0];
        labels[i] = j; count[j]++;
        sum[3 * j] += x[3 * i]; sum[3 * j + 1] += x[3 * i + 1]; sum[3 * j + 2] += x[3 * i + 2];
      }
    },
    /** The nearest of the first k centres for every point (into labels and dists, either may be null); the total distance. */
    nearest(centres, k, labels, dists) {
      let total = 0;
      for (let i = 0; i < n; i++) {
        const [j, d] = nearest(x, 3 * i, centres, k);
        if (labels) labels[i] = j;
        if (dists) dists[i] = d;
        total += d;
      }
      return total;
    },
  };
  return K;
}

/** The same, with the WebAssembly kernels; the arrays live in its memory (until the next call that uses it). */
function wasmKMeans(fast, x, n, k) {
  const { e, mem, base, reserve } = fast;
  const m = n + (n & 1);   // keeps each array 16-byte aligned
  reserve(8 * (6 * m + 7 * k) + 4 * m);
  const f64 = (at, len) => new Float64Array(mem.buffer, base + 8 * at, len);
  const X = f64(0, n), Y = f64(m, n), Z = f64(2 * m, n);
  const K = {
    d2: f64(3 * m, n), dc: f64(4 * m, n), bestD: f64(5 * m, n), C: f64(6 * m, 3 * k), sum: f64(6 * m + 3 * k, 3 * k),
    count: f64(6 * m + 6 * k, k), labels: new Int32Array(mem.buffer, base + 8 * (6 * m + 7 * k), n),
    dist(centres, j, out) {
      K.C.set(centres.subarray(3 * j, 3 * j + 3));
      e.dist(X.byteOffset, Y.byteOffset, Z.byteOffset, n, K.C.byteOffset, out.byteOffset);
    },
    trial(centres, j) {
      K.C.set(centres.subarray(3 * j, 3 * j + 3));
      return e.trial(X.byteOffset, Y.byteOffset, Z.byteOffset, n, K.C.byteOffset, K.d2.byteOffset, K.dc.byteOffset);
    },
    assign(centres, k) {
      K.C.set(centres.subarray(0, 3 * k));
      e.assign(X.byteOffset, Y.byteOffset, Z.byteOffset, n, K.C.byteOffset, k, K.labels.byteOffset, K.sum.byteOffset, K.count.byteOffset);
    },
    nearest(centres, k, labels, dists) {
      K.C.set(centres.subarray(0, 3 * k));
      return e.nearest(X.byteOffset, Y.byteOffset, Z.byteOffset, n, K.C.byteOffset, k, labels ? labels.byteOffset : 0, dists ? dists.byteOffset : 0);
    },
  };
  for (let i = 0; i < n; i++) { X[i] = x[3 * i]; Y[i] = x[3 * i + 1]; Z[i] = x[3 * i + 2]; }
  return K;
}

/** Up to n random pixels of an RGB image, without repeats. With alpha, mostly transparent pixels (< 0.5) are skipped. */
export function samplePixels(rgb, n = 6000, seed = 0, alpha = null) {
  const all = rgb.length / 3, rand = rng(seed + 1);
  const keep = [];
  for (let i = 0; i < all; i++) if (!alpha || alpha[i] >= 0.5) keep.push(i);
  if (!keep.length) throw new Error("The picture has no opaque pixels to take colours from.");
  const idx = Int32Array.from(keep), total = idx.length, m = Math.min(n, total);
  const out = new Float64Array(3 * m);
  for (let i = 0; i < m; i++) {
    const j = i + Math.floor(rand() * (total - i));
    const t = idx[i]; idx[i] = idx[j]; idx[j] = t;
    out.set(rgb.subarray(3 * idx[i], 3 * idx[i] + 3), 3 * i);
  }
  return out;
}

// ---------- palettes ----------

/** Distinct 8-bit colours among sampled pixels: their mean colours (flat) and counts. */
function distinct(px) {
  const groups = new Map();
  for (let i = 0; i < px.length; i += 3) {
    const key = Math.round(px[i] * 255) * 65536 + Math.round(px[i + 1] * 255) * 256 + Math.round(px[i + 2] * 255);
    let g = groups.get(key);
    if (!g) groups.set(key, (g = [0, 0, 0, 0]));
    g[0] += px[i]; g[1] += px[i + 1]; g[2] += px[i + 2]; g[3]++;
  }
  // Ordered by 8-bit colour value, as NumPy's unique() orders them, so ties break the same way.
  return [...groups.entries()].sort((a, b) => a[0] - b[0]).map((e) => e[1]);
}

/** Dominant colours: {colours: [[r,g,b], ...], shares: [...]}, most common first.
 *  A picture with k or fewer distinct colours gets exactly those, so there can be fewer than k. */
const VIVID_CHROMA = 30, VIVID_POWER = 4;

/** Dominant colours (same steps as palette). vivid (0 to 1) favours colourful pixels; shares stay unweighted. */
export function palette(rgb, k = 6, seed = 0, alpha = null, vivid = 0, locked = []) {
  if (!(vivid >= 0 && vivid <= 1)) throw new Error("vivid must be between 0 and 1");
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
const rgbToOk = (c) => linearToOk([lin(c[0]), lin(c[1]), lin(c[2])]);

/** How many colours a picture has that a person would tell apart (same steps as choose_k). */
export function chooseK(rgb, seed = 0, alpha = null) {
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
  const lab = rgbToLab(rgb), t = rgbToLab(Float64Array.from(colour)), out = new Float64Array(rgb.length / 3);
  for (let i = 0, p = 0; i < lab.length; i += 3, p++) {
    const d = Math.sqrt((lab[i] - t[0]) ** 2 + (lab[i + 1] - t[1]) ** 2 + (lab[i + 2] - t[2]) ** 2);
    const x = Math.min(1, Math.max(0, (tolerance + softness - d) / Math.max(softness, 1e-6)));
    out[p] = x * x * (3 - 2 * x);
  }
  return out;
}

// ---------- contrast and harmony (as design.py) ----------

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

/** Repaint every pixel with its nearest palette colour (measured in Lab). */
export function posterise(rgb, colours) {
  const pal = rgbToLab(Float64Array.from(colours.flat()));
  const lab = rgbToLab(rgb), out = new Float64Array(rgb.length), k = colours.length;
  for (let i = 0; i < rgb.length; i += 3) {
    const c = colours[nearest(lab, i, pal, k)[0]];
    out[i] = c[0]; out[i + 1] = c[1]; out[i + 2] = c[2];
  }
  return out;
}

// ---------- edge-aware smoothing (guided filter) ----------

/** Mean over a (2r+1)^2 window of a (h, w, ch) array, from a summed-area table; borders average what they cover. */
export function boxMean(a, h, w, ch, r) {
  const W1 = w + 1, s = new Float64Array((h + 1) * W1 * ch), out = new Float64Array(h * w * ch);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      for (let c = 0; c < ch; c++) {
        s[((y + 1) * W1 + x + 1) * ch + c] = a[(y * w + x) * ch + c]
          + s[(y * W1 + x + 1) * ch + c] + s[((y + 1) * W1 + x) * ch + c] - s[(y * W1 + x) * ch + c];
      }
    }
  }
  for (let y = 0; y < h; y++) {
    const y0 = Math.max(0, y - r), y1 = Math.min(h, y + r + 1);
    for (let x = 0; x < w; x++) {
      const x0 = Math.max(0, x - r), x1 = Math.min(w, x + r + 1), n = (y1 - y0) * (x1 - x0);
      for (let c = 0; c < ch; c++) {
        out[(y * w + x) * ch + c] = (s[(y1 * W1 + x1) * ch + c] - s[(y0 * W1 + x1) * ch + c]
          - s[(y1 * W1 + x0) * ch + c] + s[(y0 * W1 + x0) * ch + c]) / n;
      }
    }
  }
  return out;
}

function guidedCoeffs(g, p, h, w, r, eps) {
  const n = h * w, gp = new Float64Array(3 * n), gg = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    gg[i] = g[i] * g[i];
    for (let c = 0; c < 3; c++) gp[3 * i + c] = g[i] * p[3 * i + c];
  }
  const mg = boxMean(g, h, w, 1, r), mp = boxMean(p, h, w, 3, r), mgg = boxMean(gg, h, w, 1, r), mgp = boxMean(gp, h, w, 3, r);
  const a = new Float64Array(3 * n), b = new Float64Array(3 * n);
  for (let i = 0; i < n; i++) {
    const v = mgg[i] - mg[i] * mg[i];
    for (let c = 0; c < 3; c++) {
      a[3 * i + c] = (mgp[3 * i + c] - mg[i] * mp[3 * i + c]) / (v + eps);
      b[3 * i + c] = mp[3 * i + c] - a[3 * i + c] * mg[i];
    }
  }
  return [boxMean(a, h, w, 3, r), boxMean(b, h, w, 3, r)];
}

function shrink(rgb, h, w, s) {
  const hs = Math.ceil(h / s), ws = Math.ceil(w / s), out = new Float64Array(3 * hs * ws), cnt = new Float64Array(hs * ws);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const o = Math.floor(y / s) * ws + Math.floor(x / s);
      cnt[o]++;
      for (let c = 0; c < 3; c++) out[3 * o + c] += rgb[3 * (y * w + x) + c];
    }
  }
  for (let o = 0; o < hs * ws; o++) for (let c = 0; c < 3; c++) out[3 * o + c] /= cnt[o];
  return [out, hs, ws];
}

function axis(nOut, nIn) {
  const lo = new Int32Array(nOut), hi = new Int32Array(nOut), f = new Float64Array(nOut);
  for (let i = 0; i < nOut; i++) {
    const pos = Math.min(Math.max((i + 0.5) * nIn / nOut - 0.5, 0), nIn - 1);
    lo[i] = Math.floor(pos); hi[i] = Math.min(lo[i] + 1, nIn - 1); f[i] = pos - lo[i];
  }
  return [lo, hi, f];
}

// ---------- transfer ----------

const GUIDE_EPS = 3e-3, GUIDE_SIDE = 512;

function blendedShift(lab, i, centres, shift, k, out, o) {
  let dmin = Infinity;
  const d = new Float64Array(k);
  for (let j = 0; j < k; j++) { d[j] = sqDist(lab, i, centres, 3 * j); if (d[j] < dmin) dmin = d[j]; }
  let wsum = 0;
  out[o] = out[o + 1] = out[o + 2] = 0;
  for (let j = 0; j < k; j++) {
    const wj = Math.exp(-(d[j] - dmin) / 60);
    wsum += wj;
    out[o] += wj * shift[3 * j]; out[o + 1] += wj * shift[3 * j + 1]; out[o + 2] += wj * shift[3 * j + 2];
  }
  out[o] /= wsum; out[o + 1] /= wsum; out[o + 2] /= wsum;
}

/** Optimal transport between masses a (n) and b (m) at cost[i * m + j]: the plan (n * m) with the
 *  smallest total cost, solved exactly by successive shortest paths (same method as transport_plan). */
function logSumExp(vals) {
  let top = -Infinity;
  for (const v of vals) if (v > top) top = v;
  if (!Number.isFinite(top)) return top;
  let sum = 0;
  for (const v of vals) sum += Math.exp(v - top);
  return Math.log(sum) + top;
}

/** Entropy-regularised transport, as core._sinkhorn: log domain, epsilon halved towards reg * mean(cost), then
 * rounded so the rows and columns sum exactly to a and b (Altschuler, Weed and Rigollet 2017). */
function sinkhorn(a, b, cost, reg, tol = 1e-7, maxIter = 5000) {
  const n = a.length, m = b.length;
  let scale = 0;
  for (const c of cost) scale += c;
  scale = scale / cost.length || 1;
  const epsFinal = Math.max(reg * scale, 1e-9 * scale);
  const la = a.map(Math.log), lb = b.map(Math.log);
  let u = new Float64Array(n), v = new Float64Array(m), eps = Math.max(scale, epsFinal);
  const row = new Float64Array(n), tmpM = new Float64Array(m), tmpN = new Float64Array(n);
  for (;;) {
    const stageTol = eps <= epsFinal ? tol : Math.max(tol, 1e-3);
    for (let it = 0; it < maxIter; it++) {
      let err = 0;
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < m; j++) tmpM[j] = -cost[i * m + j] / eps + v[j];
        row[i] = logSumExp(tmpM);
        err += Math.abs(Math.exp(u[i] + row[i]) - a[i]);
      }
      if (err < stageTol) break;
      for (let i = 0; i < n; i++) u[i] = la[i] - row[i];
      for (let j = 0; j < m; j++) {
        for (let i = 0; i < n; i++) tmpN[i] = -cost[i * m + j] / eps + u[i];
        v[j] = lb[j] - logSumExp(tmpN);
      }
    }
    if (eps <= epsFinal) break;
    const next = Math.max(eps / 2, epsFinal);
    u = u.map((x) => (x * eps) / next); v = v.map((x) => (x * eps) / next); eps = next;
  }
  const plan = new Float64Array(n * m);
  for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) {
    const e = u[i] + v[j] - cost[i * m + j] / eps;
    plan[i * m + j] = Number.isNaN(e) ? 0 : Math.exp(e);
  }
  // Round to the exact marginals.
  for (let i = 0; i < n; i++) {
    let r = 0;
    for (let j = 0; j < m; j++) r += plan[i * m + j];
    const f = r > 0 ? Math.min(1, a[i] / r) : 1;
    for (let j = 0; j < m; j++) plan[i * m + j] *= f;
  }
  for (let j = 0; j < m; j++) {
    let c = 0;
    for (let i = 0; i < n; i++) c += plan[i * m + j];
    const f = c > 0 ? Math.min(1, b[j] / c) : 1;
    for (let i = 0; i < n; i++) plan[i * m + j] *= f;
  }
  const er = a.map((x, i) => { let r = 0; for (let j = 0; j < m; j++) r += plan[i * m + j]; return x - r; });
  const ec = b.map((x, j) => { let c = 0; for (let i = 0; i < n; i++) c += plan[i * m + j]; return x - c; });
  const total = er.reduce((x, y) => x + y, 0);
  if (total > 0) for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) plan[i * m + j] = Math.max(0, plan[i * m + j] + (er[i] * ec[j]) / total);
  return plan;
}

/** Optimal transport between two small weighted sets, as core.transport_plan: method "exact" (the default) or
 * "sinkhorn" (entropy-regularised, reg times the mean cost). */
export function transportPlan(a, b, cost, { method = "exact", reg = 0.01 } = {}) {
  if (method !== "exact" && method !== "sinkhorn") throw new Error("method must be one of exact, sinkhorn");
  if (!(reg > 0)) throw new Error("reg must be greater than 0");
  if (method === "sinkhorn") {
    const sa0 = a.reduce((x, y) => x + Math.max(y, 0), 0), sb0 = b.reduce((x, y) => x + Math.max(y, 0), 0);
    return sinkhorn(a.map((v) => Math.max(v, 0) / sa0), b.map((v) => Math.max(v, 0) / sb0), Float64Array.from(cost), reg);
  }
  const n = a.length, m = b.length;
  const sa = a.reduce((x, y) => x + Math.max(y, 0), 0), sb = b.reduce((x, y) => x + Math.max(y, 0), 0);
  const supply = a.map((v) => Math.max(v, 0) / sa), room = b.map((v) => Math.max(v, 0) / sb);
  const flow = new Float64Array(n * m), tol = 1e-12;
  let cmax = 0;
  for (const c of cost) cmax = Math.max(cmax, Math.abs(c));
  const step = 1e-12 * (cmax + 1);
  for (let round = 0; round < 4 * (n + m) ** 2; round++) {
    if (Math.max(...supply) <= tol || Math.max(...room) <= tol) break;
    const di = supply.map((v) => (v > tol ? 0 : Infinity)), dj = new Array(m).fill(Infinity);
    const viaI = new Array(m).fill(-1), viaJ = new Array(n).fill(-1);
    for (let it = 0; it <= n + m; it++) {
      // one Jacobi sweep, as the NumPy version does: new distances come from the previous ones
      const ndj = dj.slice(), nvi = viaI.slice();
      let changed = false;
      for (let jj = 0; jj < m; jj++) {
        let best = Infinity, bi = -1;
        for (let ii = 0; ii < n; ii++) { const v = di[ii] + cost[ii * m + jj]; if (v < best) { best = v; bi = ii; } }
        if (best < dj[jj] - step) { ndj[jj] = best; nvi[jj] = bi; changed = true; }
      }
      const ndi = di.slice(), nvj = viaJ.slice();
      for (let ii = 0; ii < n; ii++) {
        let best = Infinity, bj = -1;
        for (let jj = 0; jj < m; jj++) {
          if (flow[ii * m + jj] <= tol) continue;
          const v = ndj[jj] - cost[ii * m + jj];
          if (v < best) { best = v; bj = jj; }
        }
        if (best < di[ii] - step) { ndi[ii] = best; nvj[ii] = bj; changed = true; }
      }
      for (let jj = 0; jj < m; jj++) { dj[jj] = ndj[jj]; viaI[jj] = nvi[jj]; }
      for (let ii = 0; ii < n; ii++) { di[ii] = ndi[ii]; viaJ[ii] = nvj[ii]; }
      if (!changed) break;
    }
    let j = -1, best = Infinity;
    for (let jj = 0; jj < m; jj++) if (room[jj] > tol && dj[jj] < best) { best = dj[jj]; j = jj; }
    const path = [], sink = j;
    let push = room[j], i = -1, reached = false;
    for (let s2 = 0; s2 < n + m; s2++) {
      i = viaI[j];
      path.push([i, j, 1]);
      if (viaJ[i] < 0) { reached = true; break; }
      j = viaJ[i];
      path.push([i, j, -1]);
      push = Math.min(push, flow[i * m + j]);
    }
    if (!reached) throw new Error("transportPlan: shortest-path search did not reach a source");
    push = Math.min(push, supply[i]);
    for (const [pi, pj, sign] of path) flow[pi * m + pj] += sign * push;
    supply[i] -= push;
    room[sink] -= push;
  }
  return flow.map((v) => Math.max(v, 0));
}

const LIGHTNESS_WEIGHT = 3;
const MATCHES = ["transport", "sinkhorn", "rank"];
const MATCH_REG = 0.05;   // as core._MATCH_REG

/** How far each target cluster moves in Lab (3 * kt), before strength and lightness scaling. */
function clusterShifts(centres, labels, src, shares, match) {
  const kt = centres.length / 3, k = src.length / 3, shift = new Float64Array(3 * kt);
  if (kt === 1) {
    let top = 0;
    shares.forEach((v, j) => { if (v > shares[top]) top = j; });
    for (let c = 0; c < 3; c++) shift[c] = src[3 * top + c] - centres[c];   // the palette's most common colour
    return shift;
  }
  if (match === "rank") {
    const byL = (arr, n) => [...Array(n).keys()].sort((x, y) => arr[3 * x] - arr[3 * y]);
    const tOrder = byL(centres, kt), sOrder = byL(src, k);
    tOrder.forEach((tj, n) => {
      const sj = sOrder[Math.round(n * (k - 1) / (kt - 1))];
      for (let c = 0; c < 3; c++) shift[3 * tj + c] = src[3 * sj + c] - centres[3 * tj + c];
    });
    return shift;
  }
  const wt = [LIGHTNESS_WEIGHT, 1, 1], cost = new Float64Array(kt * k);
  for (let i = 0; i < kt; i++) for (let j = 0; j < k; j++) {
    let d = 0;
    for (let c = 0; c < 3; c++) d += wt[c] * (centres[3 * i + c] - src[3 * j + c]) ** 2;
    cost[i * k + j] = d;
  }
  const count = new Array(kt).fill(0);
  for (const l of labels) count[l]++;
  const plan = transportPlan(count.map((v) => v / labels.length), shares, cost,
    { method: match === "sinkhorn" ? "sinkhorn" : "exact", reg: MATCH_REG });
  for (let i = 0; i < kt; i++) {   // each cluster moves to the mean of the colours it receives
    let r = 0;
    for (let j = 0; j < k; j++) r += plan[i * k + j];
    for (let c = 0; c < 3; c++) {
      let t = 0;
      for (let j = 0; j < k; j++) t += plan[i * k + j] * src[3 * j + c];
      shift[3 * i + c] = t / r - centres[3 * i + c];
    }
  }
  return shift;
}

/** Repaint an (h, w) image with another picture's colours, keeping its shading (same steps as transfer). */
export function transfer(rgb, h, w, colours,
  { smooth = true, seed = 0, alpha = null, strength = 1, shares = null, match = "transport", lightness = 0.5, gamut = "map", mask = null } = {}) {
  if (!["clip", "map"].includes(gamut)) throw new Error("gamut must be 'clip' or 'map'");
  if (!(strength >= 0 && strength <= 1)) throw new Error("strength must be between 0 and 1");
  if (!(lightness >= 0 && lightness <= 1)) throw new Error("lightness must be between 0 and 1");
  if (!MATCHES.includes(match)) throw new Error(`match must be one of ${MATCHES.join(", ")}`);
  const k = colours.length, sample = samplePixels(rgb, 6000, seed, alpha);
  const sh = shares ? shares.slice() : new Array(k).fill(1 / k);
  const total = sh.reduce((x, y) => x + y, 0);
  for (let j = 0; j < k; j++) sh[j] /= total;
  const kt = Math.min(k, distinct(sample).length);
  const { centres, labels } = kmeans(rgbToLab(sample), kt, { seed, restarts: "auto" });
  const shift = clusterShifts(centres, labels, rgbToLab(Float64Array.from(colours.flat())), sh, match);
  for (let i = 0; i < shift.length; i++) shift[i] *= strength * (i % 3 === 0 ? lightness : 1);
  const shiftAt = (lab, i, out, o) => blendedShift(lab, i, centres, shift, kt, out, o);
  let lab, off;

  if (!smooth || Math.min(h, w) < 8) {
    lab = rgbToLab(rgb); off = new Float64Array(rgb.length);
    for (let i = 0; i < rgb.length; i += 3) shiftAt(lab, i, off, i);
  } else {
    const s = Math.max(1, Math.ceil(Math.max(h, w) / GUIDE_SIDE));
    const [smallRgb, hs, ws] = shrink(rgb, h, w, s);
    const small = rgbToLab(smallRgb), n = hs * ws, offSmall = new Float64Array(3 * n), guide = new Float64Array(n);
    for (let i = 0; i < n; i++) { shiftAt(small, 3 * i, offSmall, 3 * i); guide[i] = small[3 * i] / 100; }
    const [a, b] = guidedCoeffs(guide, offSmall, hs, ws, Math.max(2, Math.round(Math.min(hs, ws) / 100)), GUIDE_EPS);
    const [ylo, yhi, fy] = axis(h, hs), [xlo, xhi, fx] = axis(w, ws);
    const fast = kernels();
    if (fast && rgb.length % 3 === 0) return fast.repaint(rgb, h, w, a, b, ws, [ylo, yhi, fy, xlo, xhi, fx], mask, gamut);
    lab = rgbToLab(rgb); off = new Float64Array(rgb.length);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = 3 * (y * w + x), g = lab[i] / 100;
        const p00 = 3 * (ylo[y] * ws + xlo[x]), p01 = 3 * (ylo[y] * ws + xhi[x]);
        const p10 = 3 * (yhi[y] * ws + xlo[x]), p11 = 3 * (yhi[y] * ws + xhi[x]);
        const w00 = (1 - fy[y]) * (1 - fx[x]), w01 = (1 - fy[y]) * fx[x], w10 = fy[y] * (1 - fx[x]), w11 = fy[y] * fx[x];
        for (let c = 0; c < 3; c++) {
          const A = w00 * a[p00 + c] + w01 * a[p01 + c] + w10 * a[p10 + c] + w11 * a[p11 + c];
          const B = w00 * b[p00 + c] + w01 * b[p01 + c] + w10 * b[p10 + c] + w11 * b[p11 + c];
          off[i + c] = A * g + B;
        }
      }
    }
  }
  if (mask) for (let i = 0; i < lab.length; i++) off[i] *= mask[(i / 3) | 0];
  for (let i = 0; i < lab.length; i++) lab[i] += off[i];
  return labToRgb(lab, gamut);
}

// ---------- export (same text as export.py) ----------

const to255 = (v) => Math.round(clip01(v) * 255);
export const toHex = (c) => "#" + c.map((v) => to255(v).toString(16).padStart(2, "0")).join("");

export const FORMATS = {
  hex: (cs) => cs.map(toHex).join("\n") + "\n",
  css: (cs, sh, name) => ":root {\n" + cs.map((c, i) => `  --${name}-${i + 1}: ${toHex(c)};`).join("\n") + "\n}\n",
  scss: (cs, sh, name) => cs.map((c, i) => `$${name}-${i + 1}: ${toHex(c)};\n`).join(""),
  tailwind: (cs, sh, name) => JSON.stringify({ [name]: Object.fromEntries(cs.map((c, i) => [String(i + 1), toHex(c)])) }, null, 2) + "\n",
  json: (cs, sh, name) => JSON.stringify({
    name, colours: cs.map((c, i) => ({ hex: toHex(c), rgb: c.map(to255), share: Math.round(sh[i] * 1e4) / 1e4 })),
  }, null, 2) + "\n",
  tokens: (cs, sh, name) => JSON.stringify({
    [name]: {
      $type: "color", $description: `Palette Thief palette: ${name}`,
      ...Object.fromEntries(cs.map((c, i) => [String(i + 1), {
        $value: { colorSpace: "srgb", components: c.map((v) => Math.round(clip01(v) * 1e4) / 1e4), hex: toHex(c) },
        $description: `${(sh[i] * 100).toFixed(1)}% of the picture`,
      }])),
    },
  }, null, 2) + "\n",
  gpl: (cs, sh, name) => ["GIMP Palette", `Name: ${name}`, "Columns: 0", "#",
    ...cs.map((c) => c.map((v) => String(to255(v)).padStart(3)).join(" ") + "\t" + toHex(c))].join("\n") + "\n",  svg: (cs, sh, name, width = 600, height = 120) => {
    let x = 0;
    const rects = cs.map((c, i) => {
      const w = width * sh[i];
      const r = `  <rect x="${x.toFixed(2)}" y="0" width="${w.toFixed(2)}" height="${height}" fill="${toHex(c)}"/>`;
      x += w;
      return r;
    });
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">\n`
      + `  <title>${escapeXml(name)}</title>\n` + rects.join("\n") + "\n</svg>\n";
  },
};

// As Python's html.escape: the five characters that can break out of XML text or attributes.
const escapeXml = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");

export function exportPalette(colours, shares, fmt = "hex", name = "palette") {
  if (!FORMATS[fmt]) throw new Error(`unknown format ${fmt}`);
  return FORMATS[fmt](colours, shares ?? colours.map(() => 1 / colours.length), name);   // equal shares when not given, as in Python
}

/** Adobe Swatch Exchange bytes, as export.to_ase. */
export function toAse(colours, name = "palette") {
  const text = (t) => {
    const u = [...(t + "\0")].map((ch) => ch.charCodeAt(0));
    const b = new Uint8Array(2 + 2 * u.length), v = new DataView(b.buffer);
    v.setUint16(0, u.length);
    u.forEach((c, i) => v.setUint16(2 + 2 * i, c));
    return b;
  };
  const block = (type, body) => {
    const b = new Uint8Array(6 + body.length), v = new DataView(b.buffer);
    v.setUint16(0, type); v.setUint32(2, body.length); b.set(body, 6);
    return b;
  };
  const blocks = [block(0xc001, text(name))];
  for (const c of colours) {
    const nm = text(toHex(c)), body = new Uint8Array(nm.length + 4 + 12 + 2), v = new DataView(body.buffer);
    body.set(nm, 0); body.set([82, 71, 66, 32], nm.length);   // "RGB "
    c.forEach((x, i) => v.setFloat32(nm.length + 4 + 4 * i, clip01(x)));
    v.setUint16(nm.length + 16, 2);
    blocks.push(block(1, body));
  }
  blocks.push(block(0xc002, new Uint8Array(0)));
  const head = new Uint8Array(12), hv = new DataView(head.buffer);
  head.set([65, 83, 69, 70]); hv.setUint16(4, 1); hv.setUint16(6, 0); hv.setUint32(8, blocks.length);
  const out = new Uint8Array(12 + blocks.reduce((t, b) => t + b.length, 0));
  out.set(head);
  let pos = 12;
  for (const b of blocks) { out.set(b, pos); pos += b.length; }
  return out;
}
