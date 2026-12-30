// WebAssembly acceleration: compiling the kernels (js/wasm/kernels.ts) and laying out arrays in their memory.
import { WASM } from "../palette-wasm.js";
import { M, M_INV, OK_M1, OK_M1_INV, OK_M2, OK_M2_INV, WHITE } from "./constants.js";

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

export function kernels() {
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
