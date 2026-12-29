// Palette Thief in the browser: a port of src/palette_thief/core.py and export.py.
// Images are Float64Array RGB triples in [0, 1], row by row. Nothing leaves the page.

// ---------- colour spaces (sRGB D65 <-> CIELAB) ----------

const M = [0.4124564, 0.3575761, 0.1804375, 0.2126729, 0.7151522, 0.072175, 0.0193339, 0.119192, 0.9503041];
const WHITE = [0.95047, 1.0, 1.08883];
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

export function labToRgb(lab) {
  const out = new Float64Array(lab.length);
  for (let i = 0; i < lab.length; i += 3) {
    const fy = (lab[i] + 16) / 116;
    const x = finv(fy + lab[i + 1] / 500) * WHITE[0], y = finv(fy) * WHITE[1], z = finv(fy - lab[i + 2] / 200) * WHITE[2];
    out[i] = clip01(gam(M_INV[0] * x + M_INV[1] * y + M_INV[2] * z));
    out[i + 1] = clip01(gam(M_INV[3] * x + M_INV[4] * y + M_INV[5] * z));
    out[i + 2] = clip01(gam(M_INV[6] * x + M_INV[7] * y + M_INV[8] * z));
  }
  return out;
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

/** k-means++ then Lloyd iterations on n points in 3-D. Returns {centres, labels, inertia}. */
export function kmeans(x, k, { iters = 30, seed = 0 } = {}) {
  const n = x.length / 3;
  if (k < 1) throw new Error("k must be at least 1");
  if (k > n) throw new Error(`k=${k} is more than the ${n} points to cluster`);
  const rand = rng(seed);
  const centres = new Float64Array(3 * k);
  let first = Math.floor(rand() * n);
  centres.set(x.subarray(3 * first, 3 * first + 3), 0);
  const d2 = new Float64Array(n);
  for (let i = 0; i < n; i++) d2[i] = sqDist(x, 3 * i, centres, 0);
  for (let j = 1; j < k; j++) {
    let total = 0;
    for (let i = 0; i < n; i++) total += d2[i];
    let idx = Math.floor(rand() * n);
    if (total > 0) {
      let r = rand() * total;
      for (idx = 0; idx < n - 1; idx++) { r -= d2[idx]; if (r <= 0) break; }
    }
    centres.set(x.subarray(3 * idx, 3 * idx + 3), 3 * j);
    for (let i = 0; i < n; i++) d2[i] = Math.min(d2[i], sqDist(x, 3 * i, centres, 3 * j));
  }
  const labels = new Int32Array(n);
  for (let it = 0; it < iters; it++) {
    const sum = new Float64Array(3 * k), count = new Float64Array(k);
    for (let i = 0; i < n; i++) {
      const j = nearest(x, 3 * i, centres, k)[0];
      labels[i] = j; count[j]++;
      sum[3 * j] += x[3 * i]; sum[3 * j + 1] += x[3 * i + 1]; sum[3 * j + 2] += x[3 * i + 2];
    }
    let moved = false;
    for (let j = 0; j < k; j++) {
      if (!count[j]) continue;
      for (let c = 0; c < 3; c++) {
        const v = sum[3 * j + c] / count[j];
        if (Math.abs(v - centres[3 * j + c]) > 1e-4) moved = true;
        centres[3 * j + c] = v;
      }
    }
    if (!moved) break;
  }
  let inertia = 0;
  for (let i = 0; i < n; i++) {
    const [j, d] = nearest(x, 3 * i, centres, k);
    labels[i] = j; inertia += d;
  }
  return { centres, labels, inertia };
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
export function palette(rgb, k = 6, seed = 0, alpha = null) {
  const px = samplePixels(rgb, 6000, seed, alpha);
  const groups = distinct(px);
  let colours, count;
  if (groups.length <= k) {
    colours = groups.map((g) => [g[0] / g[3], g[1] / g[3], g[2] / g[3]]);
    count = groups.map((g) => g[3]);
  } else {
    const { centres, labels } = kmeans(rgbToLab(px), k, { seed });
    const flat = labToRgb(centres);
    colours = [...Array(k).keys()].map((j) => [flat[3 * j], flat[3 * j + 1], flat[3 * j + 2]]);
    count = new Array(k).fill(0);
    for (const l of labels) count[l]++;
  }
  const total = count.reduce((a, b) => a + b, 0);
  const order = [...colours.keys()].sort((a, b) => count[b] - count[a] || a - b);
  return { colours: order.map((j) => colours[j]), shares: order.map((j) => count[j] / total) };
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
export function transportPlan(a, b, cost) {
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
const MATCHES = ["transport", "spread", "lightness"];

/** A function (lab, i, out, o) that writes pixel i's shift (before strength and smoothing). */
function shiftFunction(sampleLab, centres, labels, src, shares, match) {
  const kt = centres.length / 3, k = src.length / 3;
  const byL = (arr, n) => [...Array(n).keys()].sort((x, y) => arr[3 * x] - arr[3 * y]);
  const fixed = (shift) => (lab, i, out, o) => blendedShift(lab, i, centres, shift, kt, out, o);
  if (kt === 1 && match !== "spread") {
    let top = 0;
    shares.forEach((v, j) => { if (v > shares[top]) top = j; });
    return fixed(Float64Array.from([0, 1, 2], (c) => src[3 * top + c] - centres[c]));
  }
  if (match === "lightness") {
    const tOrder = byL(centres, kt), sOrder = byL(src, k), shift = new Float64Array(3 * kt);
    tOrder.forEach((tj, n) => {
      const sj = sOrder[Math.round(n * (k - 1) / (kt - 1))];
      for (let c = 0; c < 3; c++) shift[3 * tj + c] = src[3 * sj + c] - centres[3 * tj + c];
    });
    return fixed(shift);
  }
  const wt = [LIGHTNESS_WEIGHT, 1, 1], cost = new Float64Array(kt * k);
  for (let i = 0; i < kt; i++) for (let j = 0; j < k; j++) {
    let d = 0;
    for (let c = 0; c < 3; c++) d += wt[c] * (centres[3 * i + c] - src[3 * j + c]) ** 2;
    cost[i * k + j] = d;
  }
  const count = new Array(kt).fill(0);
  for (const l of labels) count[l]++;
  const plan = transportPlan(count.map((v) => v / labels.length), shares, cost);
  const rowSum = (i) => { let t = 0; for (let j = 0; j < k; j++) t += plan[i * k + j]; return t; };
  if (match === "transport") {
    const shift = new Float64Array(3 * kt);
    for (let i = 0; i < kt; i++) {
      const r = rowSum(i);
      for (let c = 0; c < 3; c++) {
        let t = 0;
        for (let j = 0; j < k; j++) t += plan[i * k + j] * src[3 * j + c];
        shift[3 * i + c] = t / r - centres[3 * i + c];
      }
    }
    return fixed(shift);
  }
  // "spread": each cluster shared out among its colours by lightness rank, along a smooth curve
  const sOrder = byL(src, k), curves = [];
  for (let i = 0; i < kt; i++) {
    const light = [];
    labels.forEach((l, n) => { if (l === i) light.push(sampleLab[3 * n]); });
    light.sort((x, y) => x - y);
    const r = rowSum(i), at = [], cols = [];
    let edge = 0;
    for (const j of sOrder) {
      const share = plan[i * k + j] / r;
      if (share > 1e-4) { at.push(edge + share / 2); cols.push([src[3 * j], src[3 * j + 1], src[3 * j + 2]]); }
      edge += share;
    }
    curves.push({ light, at, cols });
  }
  const d = new Float64Array(kt);
  return (lab, i, out, o) => {
    let dmin = Infinity, wsum = 0;
    for (let j = 0; j < kt; j++) { d[j] = sqDist(lab, i, centres, 3 * j); if (d[j] < dmin) dmin = d[j]; }
    out[o] = out[o + 1] = out[o + 2] = 0;
    for (let j = 0; j < kt; j++) {
      const wj = Math.exp(-(d[j] - dmin) / 60);
      wsum += wj;
      const { light, at, cols } = curves[j];
      let colour = cols[0];
      if (at.length > 1 && light.length > 0) {
        let lo = 0, hi = light.length;   // searchsorted, left side
        while (lo < hi) { const mid = (lo + hi) >> 1; if (light[mid] < lab[i]) lo = mid + 1; else hi = mid; }
        const q = lo / light.length;
        if (q <= at[0]) colour = cols[0];
        else if (q >= at[at.length - 1]) colour = cols[cols.length - 1];
        else {
          let s2 = 0;
          while (at[s2 + 1] < q) s2++;
          const f = (q - at[s2]) / (at[s2 + 1] - at[s2]);
          colour = [0, 1, 2].map((c) => cols[s2][c] + f * (cols[s2 + 1][c] - cols[s2][c]));
        }
      }
      for (let c = 0; c < 3; c++) out[o + c] += wj * (colour[c] - centres[3 * j + c]);
    }
    out[o] /= wsum; out[o + 1] /= wsum; out[o + 2] /= wsum;
  };
}

/** Repaint an (h, w) image with another picture's colours, keeping its shading (same steps as transfer). */
export function transfer(rgb, h, w, colours, { smooth = true, seed = 0, alpha = null, strength = 1, shares = null, match = "transport" } = {}) {
  if (!(strength >= 0 && strength <= 1)) throw new Error("strength must be between 0 and 1");
  if (!MATCHES.includes(match)) throw new Error(`match must be one of ${MATCHES.join(", ")}`);
  const k = colours.length, sample = samplePixels(rgb, 6000, seed, alpha);
  const sh = shares ? shares.slice() : new Array(k).fill(1 / k);
  const total = sh.reduce((x, y) => x + y, 0);
  for (let j = 0; j < k; j++) sh[j] /= total;
  const kt = Math.min(k, distinct(sample).length);
  const sampleLab = rgbToLab(sample);
  const { centres, labels } = kmeans(sampleLab, kt, { seed });
  const src = rgbToLab(Float64Array.from(colours.flat()));
  const base = shiftFunction(sampleLab, centres, labels, src, sh, match);
  const shiftAt = (lab, i, out, o) => {
    base(lab, i, out, o);
    out[o] *= strength; out[o + 1] *= strength; out[o + 2] *= strength;
  };
  const lab = rgbToLab(rgb), off = new Float64Array(rgb.length);

  if (!smooth || Math.min(h, w) < 8) {
    for (let i = 0; i < rgb.length; i += 3) shiftAt(lab, i, off, i);
  } else {
    const s = Math.max(1, Math.ceil(Math.max(h, w) / GUIDE_SIDE));
    const [smallRgb, hs, ws] = shrink(rgb, h, w, s);
    const small = rgbToLab(smallRgb), n = hs * ws, offSmall = new Float64Array(3 * n), guide = new Float64Array(n);
    for (let i = 0; i < n; i++) { shiftAt(small, 3 * i, offSmall, 3 * i); guide[i] = small[3 * i] / 100; }
    const [a, b] = guidedCoeffs(guide, offSmall, hs, ws, Math.max(2, Math.round(Math.min(hs, ws) / 100)), GUIDE_EPS);
    const [ylo, yhi, fy] = axis(h, hs), [xlo, xhi, fx] = axis(w, ws);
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
  for (let i = 0; i < lab.length; i++) lab[i] += off[i];
  return labToRgb(lab);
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
  gpl: (cs, sh, name) => ["GIMP Palette", `Name: ${name}`, "Columns: 0", "#",
    ...cs.map((c) => c.map((v) => String(to255(v)).padStart(3)).join(" ") + "\t" + toHex(c))].join("\n") + "\n",
};

export function exportPalette(colours, shares, fmt = "hex", name = "palette") {
  if (!FORMATS[fmt]) throw new Error(`unknown format ${fmt}`);
  return FORMATS[fmt](colours, shares, name);
}
