// Seeded random numbers, k-means (greedy k-means++ and Lloyd, in JavaScript or WebAssembly) and pixel sampling.
import { kernels } from "./wasm.js";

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

export function sqDist(x, i, c, j) {
  const a = x[i] - c[j], b = x[i + 1] - c[j + 1], d = x[i + 2] - c[j + 2];
  return a * a + b * b + d * d;
}

export function nearest(x, i, centres, k) {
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
