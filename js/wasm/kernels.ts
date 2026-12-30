// WebAssembly kernels for docs/palette.js (AssemblyScript; build with `npm run build:wasm` in js/).
//
// What takes the time on a large picture, by profiling (node --cpu-prof): CIELAB -> sRGB with gamut mapping for every
// pixel, the nearest-centre search in k-means, sRGB -> CIELAB for every pixel, and spreading the smoothed colour shift
// over the full picture at the end of transfer(). Each is a line-for-line port of the JavaScript in palette.js, which
// stays the reference and the fallback. SIMD is used where the work is plain arithmetic on many independent points
// (the k-means distances, two points per f64x2); the colour conversions are dominated by pow and cbrt, which have no
// vector instructions.
//
// Numbers are f64 throughout, as in the JavaScript. f32 would be faster and is plenty for 8-bit pictures, but the
// shared fixtures check rgbToLab and labToRgb to 1e-9 and an f32 L* near 100 is only good to about 1e-5. The arithmetic
// is written in the same order as the JavaScript so that the two paths give the same bits, except in the last bit of
// a power: Math.pow here is musl's, which agrees with V8's for the exponents used in rgbToLab and gam in all but a
// handful of millions of inputs (and V8's own result depends on the platform's C library), and finv cubes by
// multiplying, f * f * f, which is within a rounding of the JavaScript f ** 3 and a third of the cost. In particular the k-means distances are the same
// sums of the same products, so ties go to the lowest centre index on both paths and the labels are identical.
//
// Memory is managed by the caller: it writes the colour matrices at constants() and lays out its arrays from
// heapBase() upwards, growing the memory as needed. Nothing here allocates.

// Matrices from palette.js, written by the caller, in this order (9 numbers each unless noted):
// M, WHITE (3), M_INV, OK_M1, OK_M2, OK_M1_INV, OK_M2_INV.
const CONST: usize = memory.data(57 * 8, 16);
const M_: usize = 0, WHITE_: usize = 72, M_INV_: usize = 96, OK1: usize = 168, OK2: usize = 240, OK1_INV: usize = 312,
  OK2_INV: usize = 384;

export function constants(): usize { return CONST; }
export function heapBase(): usize { return __heap_base; }

const EPS: f64 = 216.0 / 24389.0, KAPPA: f64 = 24389.0 / 27.0;
const GAMUT_JND2: f64 = 0.02 * 0.02;
const GAMUT_STEPS = 14;

// @ts-ignore: decorator
@inline function K(at: usize): f64 { return load<f64>(CONST + at); }
// @ts-ignore: decorator
@inline function clip01(v: f64): f64 { return v < 0 ? 0 : v > 1 ? 1 : v; }

// ---------- colour spaces ----------

// @ts-ignore: decorator
@inline function lin(v: f64): f64 { return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }
// @ts-ignore: decorator
@inline function fLab(t: f64): f64 { return t > EPS ? Math.cbrt(t) : (KAPPA * t + 16) / 116; }
// @ts-ignore: decorator
@inline function finv(f: f64): f64 { const f3 = f * f * f; return f3 > EPS ? f3 : (116 * f - 16) / KAPPA; }
// @ts-ignore: decorator
@inline function gam(c: f64): f64 { return c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(Math.max(c, 0), 1 / 2.4) - 0.055; }

/** n RGB triples at src -> CIELAB at dst (as rgbToLab). Only as fast as the JavaScript (the time is pow and cbrt), so
 * palette.js uses it only inside transfer's single pass, where it saves copying the picture in and out. */
export function rgbToLab(src: usize, dst: usize, n: i32): void {
  const m0 = K(M_), m1 = K(M_ + 8), m2 = K(M_ + 16), m3 = K(M_ + 24), m4 = K(M_ + 32), m5 = K(M_ + 40);
  const m6 = K(M_ + 48), m7 = K(M_ + 56), m8 = K(M_ + 64);
  const w0 = K(WHITE_), w1 = K(WHITE_ + 8), w2 = K(WHITE_ + 16);
  for (let i = 0; i < n; i++) {
    const p = src + <usize>i * 24, q = dst + <usize>i * 24;
    const r = lin(load<f64>(p)), g = lin(load<f64>(p, 8)), b = lin(load<f64>(p, 16));
    const fx = fLab((m0 * r + m1 * g + m2 * b) / w0);
    const fy = fLab((m3 * r + m4 * g + m5 * b) / w1);
    const fz = fLab((m6 * r + m7 * g + m8 * b) / w2);
    store<f64>(q, 116 * fy - 16);
    store<f64>(q, 500 * (fx - fy), 8);
    store<f64>(q, 200 * (fy - fz), 16);
  }
}

// Results of the small helpers below (three numbers each), to avoid allocating.
let t0: f64 = 0, t1: f64 = 0, t2: f64 = 0;
let o0: f64 = 0, o1: f64 = 0, o2: f64 = 0;

function mul3(m: usize, x: f64, y: f64, z: f64): void {
  t0 = K(m) * x + K(m + 8) * y + K(m + 16) * z;
  t1 = K(m + 24) * x + K(m + 32) * y + K(m + 40) * z;
  t2 = K(m + 48) * x + K(m + 56) * y + K(m + 64) * z;
}

function linearToOk(r: f64, g: f64, b: f64): void {
  mul3(OK1, r, g, b);
  mul3(OK2, Math.cbrt(t0), Math.cbrt(t1), Math.cbrt(t2));
}

function okToLinear(l: f64, a: f64, b: f64): void {
  mul3(OK2_INV, l, a, b);
  const x = t0, y = t1, z = t2;
  mul3(OK1_INV, x * x * x, y * y * y, z * z * z);
}

// @ts-ignore: decorator
@inline function dist2(a0: f64, a1: f64, a2: f64, b0: f64, b1: f64, b2: f64): f64 {
  const d0 = a0 - b0, d1 = a1 - b1, d2 = a2 - b2;
  return d0 * d0 + d1 * d1 + d2 * d2;
}

/** Linear sRGB a screen can't show -> the nearest it can, keeping lightness and hue, into o0..o2 (as mapIntoGamut). */
function mapIntoGamut(r: f64, g: f64, b: f64): void {
  linearToOk(r, g, b);
  const L = t0, A = t1, B = t2;
  if (L >= 1 - 1e-12) { o0 = o1 = o2 = 1; return; }
  if (L <= 1e-12) { o0 = o1 = o2 = 0; return; }
  okToLinear(L, A, B);
  let x0 = clip01(t0), x1 = clip01(t1), x2 = clip01(t2);
  linearToOk(x0, x1, x2);
  if (dist2(t0, t1, t2, L, A, B) < GAMUT_JND2) { o0 = x0; o1 = x1; o2 = x2; return; }
  let lo: f64 = 0, hi: f64 = 1;
  for (let step = 0; step < GAMUT_STEPS; step++) {
    const mid = (lo + hi) / 2, ca = A * mid, cb = B * mid;
    okToLinear(L, ca, cb);
    const l0 = t0, l1 = t1, l2 = t2, c0 = clip01(l0), c1 = clip01(l1), c2 = clip01(l2);
    const inside = l0 == c0 && l1 == c1 && l2 == c2;
    linearToOk(c0, c1, c2);
    const near = dist2(t0, t1, t2, L, ca, cb) < GAMUT_JND2;
    if (inside || near) { x0 = c0; x1 = c1; x2 = c2; }
    if (near && !inside) break;
    if (inside) lo = mid; else hi = mid;
  }
  o0 = x0; o1 = x1; o2 = x2;
}

/** n CIELAB triples at src -> sRGB in [0, 1] at dst (as labToRgb); map != 0 for gamut "map". */
export function labToRgb(src: usize, dst: usize, n: i32, map: i32): void {
  const w0 = K(WHITE_), w1 = K(WHITE_ + 8), w2 = K(WHITE_ + 16);
  for (let i = 0; i < n; i++) {
    const p = src + <usize>i * 24, q = dst + <usize>i * 24;
    const fy = (load<f64>(p) + 16) / 116;
    const x = finv(fy + load<f64>(p, 8) / 500) * w0, y = finv(fy) * w1, z = finv(fy - load<f64>(p, 16) / 200) * w2;
    mul3(M_INV_, x, y, z);
    let c0 = t0, c1 = t1, c2 = t2;
    if (map && (c0 < -1e-7 || c0 > 1 + 1e-7 || c1 < -1e-7 || c1 > 1 + 1e-7 || c2 < -1e-7 || c2 > 1 + 1e-7)) {
      mapIntoGamut(c0, c1, c2);
      c0 = o0; c1 = o1; c2 = o2;
    }
    store<f64>(q, clip01(gam(c0)));
    store<f64>(q, clip01(gam(c1)), 8);
    store<f64>(q, clip01(gam(c2)), 16);
  }
}

// ---------- k-means ----------
//
// Points are stored by coordinate (n x values at X, then n y values at Y, n z values at Z) so that two neighbouring
// points fill one f64x2 vector. Centres are stored as in palette.js, flat triples. Each lane does exactly what the
// scalar code does, in the same order, and the running sums are added up one point at a time in point order.

// @ts-ignore: decorator
@inline function sq(x: f64, y: f64, z: f64, c: usize): f64 {
  const a = x - load<f64>(c), b = y - load<f64>(c, 8), d = z - load<f64>(c, 16);
  return a * a + b * b + d * d;
}

// @ts-ignore: decorator
@inline function sqv(px: v128, py: v128, pz: v128, c: usize): v128 {
  const a = f64x2.sub(px, v128.load64_splat(c)), b = f64x2.sub(py, v128.load64_splat(c, 8));
  const d = f64x2.sub(pz, v128.load64_splat(c, 16));
  return f64x2.add(f64x2.add(f64x2.mul(a, a), f64x2.mul(b, b)), f64x2.mul(d, d));
}

/** out[i] = squared distance from point i to the centre at c. */
export function dist(X: usize, Y: usize, Z: usize, n: i32, c: usize, out: usize): void {
  let i = 0;
  for (; i + 1 < n; i += 2) {
    const o = <usize>i << 3;
    v128.store(out + o, sqv(v128.load(X + o), v128.load(Y + o), v128.load(Z + o), c));
  }
  for (; i < n; i++) {
    const o = <usize>i << 3;
    store<f64>(out + o, sq(load<f64>(X + o), load<f64>(Y + o), load<f64>(Z + o), c));
  }
}

/** One greedy k-means++ candidate at c: dc[i] = min(d2[i], distance to c); returns the sum of dc in point order. */
export function trial(X: usize, Y: usize, Z: usize, n: i32, c: usize, d2: usize, dc: usize): f64 {
  let pot: f64 = 0, i = 0;
  for (; i + 1 < n; i += 2) {
    const o = <usize>i << 3;
    const v = f64x2.min(v128.load(d2 + o), sqv(v128.load(X + o), v128.load(Y + o), v128.load(Z + o), c));
    v128.store(dc + o, v);
    pot += f64x2.extract_lane(v, 0);
    pot += f64x2.extract_lane(v, 1);
  }
  for (; i < n; i++) {
    const o = <usize>i << 3;
    const v = Math.min(load<f64>(d2 + o), sq(load<f64>(X + o), load<f64>(Y + o), load<f64>(Z + o), c));
    store<f64>(dc + o, v);
    pot += v;
  }
  return pot;
}

// Nearest of k centres for points i and i + 1: labels into bestJ, squared distances into bestD (as nearest(): the
// first centre wins a tie, and a NaN distance never wins).
let bestJ: v128 = f64x2.splat(0), bestD: v128 = f64x2.splat(0);

// @ts-ignore: decorator
@inline function nearest2(X: usize, Y: usize, Z: usize, o: usize, C: usize, k: i32): void {
  const px = v128.load(X + o), py = v128.load(Y + o), pz = v128.load(Z + o);
  let bd = f64x2.splat(Infinity), bj = f64x2.splat(0);
  for (let j = 0; j < k; j++) {
    const d = sqv(px, py, pz, C + <usize>j * 24);
    const lt = f64x2.lt(d, bd);
    bd = v128.bitselect(d, bd, lt);
    bj = v128.bitselect(f64x2.splat(<f64>j), bj, lt);
  }
  bestJ = bj; bestD = bd;
}

// Scalar version for the last point when n is odd.
let lastJ: i32 = 0, lastD: f64 = 0;

// @ts-ignore: decorator
@inline function nearest1(X: usize, Y: usize, Z: usize, o: usize, C: usize, k: i32): void {
  const x = load<f64>(X + o), y = load<f64>(Y + o), z = load<f64>(Z + o);
  let bd: f64 = Infinity, bj = 0;
  for (let j = 0; j < k; j++) {
    const d = sq(x, y, z, C + <usize>j * 24);
    if (d < bd) { bd = d; bj = j; }
  }
  lastJ = bj; lastD = bd;
}

// @ts-ignore: decorator
@inline function add(i: i32, j: i32, X: usize, Y: usize, Z: usize, labels: usize, sum: usize, count: usize): void {
  const o = <usize>i << 3, s = sum + <usize>j * 24, c = count + (<usize>j << 3);
  store<i32>(labels + (<usize>i << 2), j);
  store<f64>(c, load<f64>(c) + 1);
  store<f64>(s, load<f64>(s) + load<f64>(X + o));
  store<f64>(s, load<f64>(s, 8) + load<f64>(Y + o), 8);
  store<f64>(s, load<f64>(s, 16) + load<f64>(Z + o), 16);
}

/** One Lloyd assignment step: the nearest of the k centres at C for every point, into labels (i32), and the per-centre
 * sums (3k) and counts (k), which start from zero. */
export function assign(X: usize, Y: usize, Z: usize, n: i32, C: usize, k: i32, labels: usize, sum: usize, count: usize): void {
  memory.fill(sum, 0, <usize>k * 24);
  memory.fill(count, 0, <usize>k << 3);
  let i = 0;
  for (; i + 1 < n; i += 2) {
    nearest2(X, Y, Z, <usize>i << 3, C, k);
    add(i, <i32>f64x2.extract_lane(bestJ, 0), X, Y, Z, labels, sum, count);
    add(i + 1, <i32>f64x2.extract_lane(bestJ, 1), X, Y, Z, labels, sum, count);
  }
  if (i < n) {
    nearest1(X, Y, Z, <usize>i << 3, C, k);
    add(i, lastJ, X, Y, Z, labels, sum, count);
  }
}

/** The nearest of the k centres at C for every point: labels (i32) and squared distances into the arrays given (0 to
 * skip one). Returns the total squared distance, added in point order. */
export function nearest(X: usize, Y: usize, Z: usize, n: i32, C: usize, k: i32, labels: usize, dists: usize): f64 {
  let total: f64 = 0, i = 0;
  for (; i + 1 < n; i += 2) {
    nearest2(X, Y, Z, <usize>i << 3, C, k);
    const d0 = f64x2.extract_lane(bestD, 0), d1 = f64x2.extract_lane(bestD, 1);
    if (labels) {
      store<i32>(labels + (<usize>i << 2), <i32>f64x2.extract_lane(bestJ, 0));
      store<i32>(labels + (<usize>i << 2), <i32>f64x2.extract_lane(bestJ, 1), 4);
    }
    if (dists) { store<f64>(dists + (<usize>i << 3), d0); store<f64>(dists + (<usize>i << 3), d1, 8); }
    total += d0;
    total += d1;
  }
  if (i < n) {
    nearest1(X, Y, Z, <usize>i << 3, C, k);
    if (labels) store<i32>(labels + (<usize>i << 2), lastJ);
    if (dists) store<f64>(dists + (<usize>i << 3), lastD);
    total += lastD;
  }
  return total;
}

// ---------- transfer: spreading the smoothed shifts over the full picture ----------

/** Adds the guided-filter shift to `rows` rows of a (w wide) CIELAB picture at lab, starting at row y0 (as the loop at
 * the end of transfer): the coefficients a and b (3 per pixel of the ws-wide small picture) are interpolated
 * bilinearly, with rows and columns from ylo/yhi/fy and xlo/xhi/fx (i32, i32, f64; one per row or column of the full
 * picture), and applied to the lightness. With a mask (one value per pixel of these rows, 0 for none) each shift is
 * scaled by it. Same operations in the same order as the JavaScript, so the same bits. */
export function upsample(lab: usize, y0: i32, rows: i32, w: i32, ws: i32, a: usize, b: usize, ylo: usize, yhi: usize,
  fy: usize, xlo: usize, xhi: usize, fx: usize, mask: usize): void {
  for (let r = 0; r < rows; r++) {
    const y = y0 + r, oy = <usize>y;
    const rlo = <usize>load<i32>(ylo + (oy << 2)) * <usize>ws, rhi = <usize>load<i32>(yhi + (oy << 2)) * <usize>ws;
    const v = load<f64>(fy + (oy << 3)), v1 = 1 - v;
    for (let x = 0; x < w; x++) {
      const ox = <usize>x, p = <usize>(r * w + x), i = lab + p * 24;
      const u = load<f64>(fx + (ox << 3)), u1 = 1 - u;
      const cl = <usize>load<i32>(xlo + (ox << 2)), ch = <usize>load<i32>(xhi + (ox << 2));
      const p00 = (rlo + cl) * 24, p01 = (rlo + ch) * 24, p10 = (rhi + cl) * 24, p11 = (rhi + ch) * 24;
      const w00 = v1 * u1, w01 = v1 * u, w10 = v * u1, w11 = v * u;
      const g = load<f64>(i) / 100;
      const m = mask ? load<f64>(mask + (p << 3)) : 1;
      for (let c: usize = 0; c < 24; c += 8) {
        const A = w00 * load<f64>(a + p00 + c) + w01 * load<f64>(a + p01 + c) + w10 * load<f64>(a + p10 + c) + w11 * load<f64>(a + p11 + c);
        const B = w00 * load<f64>(b + p00 + c) + w01 * load<f64>(b + p01 + c) + w10 * load<f64>(b + p10 + c) + w11 * load<f64>(b + p11 + c);
        let off = A * g + B;
        if (mask) off *= m;
        store<f64>(i + c, load<f64>(i + c) + off);
      }
    }
  }
}
