// Times palette() and transfer() on a synthetic picture with the WebAssembly kernels and with plain JavaScript, and
// checks the two give the same answers. Run from a source checkout: node js/bench.mjs [megapixels (1.5)] [runs (7)]
import * as P from "../docs/palette.js";

const mp = Number(process.argv[2]) || 1.5, RUNS = Number(process.argv[3]) || 7;
const w = Math.round(Math.sqrt(mp * 1e6 * 4 / 3)), h = Math.round(w * 3 / 4);

// A seeded picture with gradients, bands, a few flat areas and noise, so that k-means has real work to do.
function picture(w, h, seed) {
  const rand = P.rng(seed), rgb = new Float64Array(3 * w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = 3 * (y * w + x), u = x / w, v = y / h, n = () => 0.06 * (rand() - 0.5);
      let r = 0.15 + 0.7 * u, g = 0.25 + 0.5 * Math.sin(6 * v + 3 * u) ** 2, b = 0.85 - 0.6 * v;
      if ((x >> 6) % 5 === 0) { r = 0.95; g = 0.8; b = 0.15; }
      if (Math.hypot(u - 0.6, v - 0.4) < 0.15) { r = 0.1; g = 0.6; b = 0.3; }
      rgb[i] = Math.min(1, Math.max(0, r + n())); rgb[i + 1] = Math.min(1, Math.max(0, g + n())); rgb[i + 2] = Math.min(1, Math.max(0, b + n()));
    }
  }
  return rgb;
}

const target = picture(w, h, 1), source = picture(w, h, 2).reverse();
const outOfGamut = P.rgbToLab(target).map((v, i) => (i % 3 ? v * 1.4 : v));   // more chroma than a screen shows
const cases = {
  "palette(k = 6)": () => P.palette(source, 6),
  "palette(\"auto\")": () => P.palette(source, "auto"),
  "transfer (smooth)": (cols) => P.transfer(target, h, w, cols),
  "transfer (smooth: false)": (cols) => P.transfer(target, h, w, cols, { smooth: false }),
  "labToRgb (gamut clip)": () => P.labToRgb(outOfGamut, "clip"),
  "labToRgb (gamut map)": () => P.labToRgb(outOfGamut, "map"),
};

// The two paths take turns, and each keeps its fastest run: other programs on the machine only ever slow a run down.
function time(fn, arg, runs) {
  const best = [Infinity, Infinity];
  for (let r = 0; r < runs; r++) {
    for (const path of [0, 1]) {
      P.setAcceleration(path === 1);
      const t = performance.now();
      fn(arg);
      best[path] = Math.min(best[path], performance.now() - t);
    }
  }
  return best;
}

const flatten = (out) => (out.colours ? Float64Array.from([...out.colours.flat(), ...out.shares]) : out);
const rows = [];
P.setAcceleration(true);
const cols = P.palette(source, 6).colours;
const engine = P.acceleration();
for (const [name, fn] of Object.entries(cases)) {
  const [js, fast] = time(fn, cols, RUNS);
  P.setAcceleration(false);
  const a = flatten(fn(cols));
  P.setAcceleration(true);
  const b = flatten(fn(cols));
  let diff = a.length === b.length ? 0 : Infinity;
  for (let i = 0; i < a.length && diff < Infinity; i++) diff = Math.max(diff, Math.abs(a[i] - b[i]));
  rows.push([name, js.toFixed(0), fast.toFixed(0), (js / fast).toFixed(2) + "x", diff.toExponential(1)]);
}

console.log(`${w} x ${h} (${(w * h / 1e6).toFixed(2)} megapixels), Node ${process.version}, ${engine}; fastest of ${RUNS} runs, in ms\n`);
const head = ["", "JavaScript", "WebAssembly", "speed-up", "largest difference"];
const width = head.map((t, c) => Math.max(t.length, ...rows.map((r) => r[c].length)));
const line = (r) => r.map((t, c) => (c ? t.padStart(width[c]) : t.padEnd(width[c]))).join("  ");
console.log(line(head));
for (const r of rows) console.log(line(r));
