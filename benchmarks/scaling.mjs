// How the JavaScript library (js/src/palette.js) scales to 1080p and 4K, with its WebAssembly kernels and in plain
// JavaScript: time and peak memory, in Node.
//
//   node benchmarks/scaling.mjs                      # 1080p and 4K, every case, 3 rounds
//   node benchmarks/scaling.mjs --sizes 1080p --runs 5 --repeat 2
//   node benchmarks/scaling.mjs --json benchmarks/scaling-js.json --markdown benchmarks/scaling-js.md
//
// Each measurement runs in a fresh Node process (with --expose-gc), so its peak resident memory belongs to that one
// call: the "RSS" column is process.resourceUsage().maxRSS after the first (cold) call minus the resident memory just
// before it. "Allocated" is how much the heap and the ArrayBuffers grew over that call before any garbage collection:
// roughly everything the call allocated, since typed arrays this size are rarely collected mid-call. The time is the
// median of the warm calls of every round (fastest–slowest beside it); paths and cases take turns round after round.
//
// The picture is the one benchmarks/scaling.py draws (read from its cache, so both sides repaint the same pixels) when
// it exists; otherwise a seeded picture like js/bench.mjs's. The last column compares the two paths' results.
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir, cpus, totalmem, freemem, platform, release } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as P from "../js/src/palette.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const SIZES = { "1080p": [1080, 1920], "4k": [2160, 3840] };
const CACHE = process.env.PT_SCALING_CACHE || join(tmpdir(), "palette-thief-scaling");
const CASES = {
  "palette k=6": (img, h, w, c) => P.palette(img, 6),
  "palette k=auto": (img) => P.palette(img, "auto"),
  "palette k=24": (img) => P.palette(img, 24),
  "transfer": (img, h, w, c) => P.transfer(img, h, w, c.colours, { shares: c.shares }),
  "transfer smooth: false": (img, h, w, c) => P.transfer(img, h, w, c.colours, { shares: c.shares, smooth: false }),
  "transfer k=24": (img, h, w, c) => P.transfer(img, h, w, c.colours24, { shares: c.shares24 }),
  "posterise k=6": (img, h, w, c) => P.posterise(img, c.colours),
};

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? process.argv[i + 1] : fallback;
}

/** A float64 .npy file (as numpy.save writes it) as a Float64Array, or null. */
function readNpy(path) {
  if (!existsSync(path)) return null;
  const buf = readFileSync(path);
  const headerLen = buf.readUInt16LE(8), header = buf.toString("latin1", 10, 10 + headerLen);
  if (!header.includes("'<f8'") || header.includes("True")) return null;
  const start = 10 + headerLen;
  return new Float64Array(buf.buffer.slice(buf.byteOffset + start, buf.byteOffset + buf.length));
}

function generated(h, w, seed) {   // js/bench.mjs's picture: gradients, bands, a flat disc and noise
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

function picture(h, w, seed = 0) {
  const npy = readNpy(join(CACHE, `synthetic-${h}x${w}-${seed}.npy`));
  return npy ? { img: npy, source: "scaling.py synthetic (npy cache)" } : { img: generated(h, w, seed + 1), source: "bench.mjs generator" };
}

function context() {
  const src = picture(360, 640, 7).img, flipped = new Float64Array(src.length);
  for (let i = 0; i < src.length; i += 3) flipped.set(src.subarray(i, i + 3), src.length - 3 - i);   // as scaling.py
  const p6 = P.palette(flipped, 6), p24 = P.palette(flipped, 24);
  return { colours: p6.colours, shares: p6.shares, colours24: p24.colours, shares24: p24.shares };
}

const mib = (b) => b / 2 ** 20;

function worker() {
  const [caseName, size, path, repeat] = process.argv.slice(3);
  const [h, w] = SIZES[size];
  const { img, source } = picture(h, w);
  P.setAcceleration(path === "wasm");
  const engine = P.acceleration();
  const ctx = context();
  const fn = CASES[caseName];
  globalThis.gc();
  const before = process.memoryUsage();
  let t = performance.now();
  fn(img, h, w, ctx);
  const cold = performance.now() - t;
  const after = process.memoryUsage(), peak = process.resourceUsage().maxRSS * 1024;
  const times = [];
  for (let r = 0; r < Number(repeat); r++) {
    globalThis.gc();
    t = performance.now();
    fn(img, h, w, ctx);
    times.push(performance.now() - t);
  }
  const allocated = after.heapUsed + after.arrayBuffers - before.heapUsed - before.arrayBuffers;
  console.log(JSON.stringify({ cold, times, rss_mib: mib(peak - before.rss), allocated_mib: mib(allocated),
    input_mib: mib(img.byteLength), engine, source }));
}

function accuracy() {
  const size = process.argv[3], [h, w] = SIZES[size], { img } = picture(h, w), ctx = context();
  const out = {};
  for (const name of ["transfer", "transfer smooth: false", "posterise k=6"]) {
    P.setAcceleration(true);
    const a = CASES[name](img, h, w, ctx);
    P.setAcceleration(false);
    const b = CASES[name](img, h, w, ctx);
    let diff = 0;
    for (let i = 0; i < a.length; i++) diff = Math.max(diff, Math.abs(a[i] - b[i]));
    out[name] = diff;
  }
  console.log(JSON.stringify(out));
}

function spawn(args) {
  const r = spawnSync(process.execPath, ["--expose-gc", "--max-old-space-size=8192", fileURLToPath(import.meta.url), ...args],
    { encoding: "utf8", maxBuffer: 1 << 24 });
  if (r.status !== 0) return { error: (r.stderr || "").trim().split("\n").pop() };
  return JSON.parse(r.stdout.trim().split("\n").pop());
}

const median = (v) => { const s = [...v].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const fmt = (ms) => (ms < 1000 ? `${ms.toFixed(0)} ms` : `${(ms / 1000).toFixed(2)} s`);

function main() {
  const sizes = arg("sizes", "1080p,4k").split(","), runs = Number(arg("runs", 3)), repeat = arg("repeat", "2");
  const cases = arg("cases", Object.keys(CASES).join(",")).split(",").filter((c) => c in CASES);
  const keys = [];
  for (const c of cases) for (const s of sizes) for (const p of ["wasm", "js"]) keys.push([c, s, p]);
  const raw = Object.fromEntries(keys.map((k) => [k.join(" @ "), []]));
  for (let r = 0; r < runs; r++) {
    const order = keys.slice(r % keys.length).concat(keys.slice(0, r % keys.length));
    for (const k of order) {
      const res = spawn(["--worker", ...k, repeat]);
      raw[k.join(" @ ")].push(res);
      console.error(`round ${r + 1}/${runs} ${k.join(" @ ")}: ${res.error || `${fmt(res.cold)} cold, rss ${res.rss_mib.toFixed(0)} MiB`}`);
    }
  }
  const acc = {};
  for (const s of sizes) acc[s] = spawn(["--accuracy", s]);
  const summary = {};
  for (const [key, list] of Object.entries(raw)) {
    const ok = list.filter((x) => !x.error);
    if (!ok.length) { summary[key] = { error: list[0]?.error }; continue; }
    const warm = ok.flatMap((x) => x.times.length ? x.times : [x.cold]);
    summary[key] = { median_ms: median(warm), min_ms: Math.min(...warm), max_ms: Math.max(...warm), n: warm.length,
      rss_mib: median(ok.map((x) => x.rss_mib)), allocated_mib: median(ok.map((x) => x.allocated_mib)),
      input_mib: ok[0].input_mib, engine: ok[0].engine, source: ok[0].source };
  }
  const head = ["| Workload | Size | WebAssembly time (min–max) | WebAssembly RSS / allocated | JavaScript time (min–max) "
    + "| JavaScript RSS / allocated | JavaScript ÷ WebAssembly |", "| --- | --- | --- | --- | --- | --- | --- |"];
  const rows = [];
  for (const c of cases) {
    for (const s of sizes) {
      const a = summary[`${c} @ ${s} @ wasm`], b = summary[`${c} @ ${s} @ js`];
      const cell = (x) => (x.error ? ["error", x.error] : [`${fmt(x.median_ms)} (${fmt(x.min_ms)}–${fmt(x.max_ms)})`,
        `${x.rss_mib.toFixed(0)} / ${x.allocated_mib.toFixed(0)} MiB (${(x.rss_mib / x.input_mib).toFixed(2)}× input)`]);
      const ratio = a.error || b.error ? "" : `${(b.median_ms / a.median_ms).toFixed(2)}×`;
      rows.push(`| ${c} | ${s} | ${[...cell(a), ...cell(b)].join(" | ")} | ${ratio} |`);
    }
  }
  const first = Object.values(summary).find((x) => !x.error) || {};
  const accLines = Object.entries(acc).map(([s, v]) => `${s}: ` + (v.error ? v.error
    : Object.entries(v).map(([k, d]) => `${k} ${d.toExponential(1)}`).join(", ")));
  const text = [`Node ${process.version} on ${cpus()[0].model.trim()} (${cpus().length} logical CPUs, ${(totalmem() / 2 ** 30).toFixed(1)} GiB, `
    + `${(freemem() / 2 ** 30).toFixed(1)} GiB free at the end), ${platform()} ${release()}. Picture: ${first.source}. `
    + `Median of ${runs} processes × ${repeat} warm runs. RSS: peak resident memory above the process's before the call; `
    + "allocated: heap and ArrayBuffer growth over the call. Ratios are to the input Float64Array.", "", ...head, ...rows, "",
  `Largest difference between the WebAssembly and JavaScript results: ${accLines.join("; ")}.`, ""].join("\n");
  console.log(text);
  writeFileSync(arg("json", join(HERE, "scaling-js.json")), JSON.stringify({ summary, raw, accuracy: acc }, null, 1));
  writeFileSync(arg("markdown", join(HERE, "scaling-js.md")), "# Scaling, browser module\n\nWritten by `benchmarks/scaling.mjs`.\n\n" + text);
}

if (process.argv[2] === "--worker") worker();
else if (process.argv[2] === "--accuracy") accuracy();
else main();
