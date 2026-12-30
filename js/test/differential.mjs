// Randomised differential testing, the JavaScript side: reads the cases tools/diff_test.py made (random inputs and the
// Python package's answers), computes them with palette.js on the plain JavaScript path and on the WebAssembly path,
// and writes a report of every disagreement beyond the tolerances documented in tools/diff_test.py.
//   node js/test/differential.mjs cases.json report.json      (after node js/copy.mjs; tools/diff_test.py does both)
// Exits 1 if anything disagrees (beyond the known, documented differences), 0 otherwise.
import { readFileSync, writeFileSync } from "node:fs";
import * as P from "../palette.js";   // copied from docs/ by copy.mjs

const [casesPath, reportPath] = process.argv.slice(2);
const { cases } = JSON.parse(readFileSync(casesPath, "utf8"));
const TOL = { exact: 1e-9, plan: 1e-9, sinkhorn: 1e-6, shares: 1e-12, sharp: 1e-6, smooth: 1e-4, paths: 1e-9, deltaE: 1.0 };

const failures = [], known = [];
let checks = 0;
const flat = (a) => Float64Array.from(a.flat(Infinity));
const worstDiff = (got, want) => {
  const g = Array.from(got).flat(Infinity), w = want.flat(Infinity);
  if (g.length !== w.length) return Infinity;
  let worst = 0;
  for (let i = 0; i < w.length; i++) { const d = Math.abs(g[i] - w[i]); if (!(d <= worst)) worst = d; }
  return worst;
};
// Record a comparison: within tol, or a failure (or a known difference, if classify names one).
function check(c, path, what, worst, tol, classify = () => null) {
  checks++;
  if (worst <= tol) return;
  const entry = { id: c.id, kind: c.kind, path, what, worst, tol };
  const cls = classify();
  if (cls) known.push({ ...entry, class: cls }); else failures.push(entry);
}

function ciede2000(l1, l2) {
  const rad = Math.PI / 180, deg = 180 / Math.PI;
  const [L1, a1, b1] = l1, [L2, a2, b2] = l2;
  const C1 = Math.hypot(a1, b1), C2 = Math.hypot(a2, b2), Cb = (C1 + C2) / 2;
  const G = 0.5 * (1 - Math.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)));
  const a1p = (1 + G) * a1, a2p = (1 + G) * a2;
  const C1p = Math.hypot(a1p, b1), C2p = Math.hypot(a2p, b2);
  const h = (a, b) => (a === 0 && b === 0 ? 0 : (Math.atan2(b, a) * deg + 360) % 360);
  const h1 = h(a1p, b1), h2 = h(a2p, b2);
  const dL = L2 - L1, dC = C2p - C1p;
  let dh = C1p * C2p === 0 ? 0 : h2 - h1;
  if (dh > 180) dh -= 360; else if (dh < -180) dh += 360;
  const dH = 2 * Math.sqrt(C1p * C2p) * Math.sin((dh / 2) * rad);
  const Lb = (L1 + L2) / 2, Cbp = (C1p + C2p) / 2;
  let hb = h1 + h2;
  if (C1p * C2p !== 0) hb = Math.abs(h1 - h2) <= 180 ? hb / 2 : hb < 360 ? (hb + 360) / 2 : (hb - 360) / 2;
  const T = 1 - 0.17 * Math.cos((hb - 30) * rad) + 0.24 * Math.cos(2 * hb * rad) + 0.32 * Math.cos((3 * hb + 6) * rad) - 0.2 * Math.cos((4 * hb - 63) * rad);
  const SL = 1 + (0.015 * (Lb - 50) ** 2) / Math.sqrt(20 + (Lb - 50) ** 2), SC = 1 + 0.045 * Cbp, SH = 1 + 0.015 * Cbp * T;
  const RT = -2 * Math.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7)) * Math.sin(60 * Math.exp(-(((hb - 275) / 25) ** 2)) * rad);
  return Math.sqrt((dL / SL) ** 2 + (dC / SC) ** 2 + (dH / SH) ** 2 + RT * (dC / SC) * (dH / SH));
}
const labs = (rgb) => {
  const l = P.rgbToLab(Float64Array.from(Array.from(rgb).flat(Infinity)));
  return Array.from({ length: l.length / 3 }, (_, i) => [l[3 * i], l[3 * i + 1], l[3 * i + 2]]);
};
const picture = (img) => {
  const px = img.flat(1);
  const rgba = px[0].length === 4;
  return { rgb: Float64Array.from(px.flatMap((p) => p.slice(0, 3))), alpha: rgba ? Float64Array.from(px.map((p) => p[3])) : null,
    h: img.length, w: img[0].length };
};
const step8 = 1 / 255 + 1e-12;
const near8 = (a, b) => a.every((v, i) => Math.abs(v - b[i]) <= step8);
const nearWhite = (c) => P.rgbToLab(Float64Array.from(c))[0] > 95;

// What one case gives on the current path.
function compute(c) {
  switch (c.kind) {
    case "convert": return { lab: P.rgbToLab(flat(c.rgb)), clip: P.labToRgb(flat(c.lab), "clip"), map: P.labToRgb(flat(c.lab), "map") };
    case "contrast": return { ratio: P.contrastRatio(c.a, c.b), readable: P.readable(c.a, c.b, c.ratio) };
    case "harmonies": return P.harmonies(c.colour);
    case "transport": return { exact: P.transportPlan(c.a, c.b, flat(c.cost)), sinkhorn: P.transportPlan(c.a, c.b, flat(c.cost), { method: "sinkhorn", reg: c.reg }) };
    case "posterise": { const f = picture(c.image); return { out: P.posterise(f.rgb, c.colours) }; }
    case "palette": { const f = picture(c.image); return P.palette(f.rgb, c.k, c.seed, f.alpha, c.vivid); }
    case "transfer": {
      const f = picture(c.image), o = c.options;
      return { out: P.transfer(f.rgb, f.h, f.w, c.colours, { alpha: f.alpha, shares: c.shares, mask: c.mask ? flat(c.mask) : null,
        match: o.match, strength: o.strength, lightness: o.lightness, smooth: o.smooth, gamut: o.gamut, seed: o.seed }) };
    }
    case "export": return { ...Object.fromEntries(Object.keys(c.py).filter((f) => f !== "ase").map((f) => [f, P.exportPalette(c.colours, c.shares, f, c.name)])),
      ase: Buffer.from(P.toAse(c.colours, c.name)).toString("hex") };
    default: throw new Error(`unknown kind ${c.kind}`);
  }
}

// Compare one path's answers with Python's.
function compare(c, got, path) {
  const py = c.py;
  switch (c.kind) {
    case "convert":
      for (const k of ["lab", "clip", "map"]) check(c, path, k, worstDiff(got[k], py[k]), TOL.exact);
      break;
    case "contrast": {
      check(c, path, "contrastRatio", Math.abs(got.ratio - py.ratio), TOL.exact);
      // readable: both answers must pass on the 8-bit colour; near white the OKLCh search is ill-conditioned (known).
      const passes = (x) => P.contrastRatio(P.round8(x), c.b) >= c.ratio;
      // At OKLCh L=1 the JavaScript maps every chroma to white, the Python to a tinted near-white, so one side can
      // find a lighter answer the other cannot: known if both answers pass and one is near white.
      check(c, path, "readable", worstDiff(got.readable, py.readable), TOL.exact, () => {
        if (passes(got.readable) !== passes(py.readable)) return null;
        if (nearWhite(py.readable) || nearWhite(got.readable)) return "oklch-white";
        return near8(got.readable, py.readable) ? "round-half" : null;
      });
      break;
    }
    case "harmonies":
      check(c, path, "names", JSON.stringify(Object.keys(got).sort()) === JSON.stringify(Object.keys(py).sort()) ? 0 : Infinity, 0);
      for (const k of Object.keys(py)) {
        // Known: a partner that differs is near white and within one 8-bit step.
        const off = (x, i) => worstDiff(x, py[k][i]) > TOL.exact;
        check(c, path, `harmonies ${k}`, worstDiff(got[k] ? got[k].flat() : [], py[k]), TOL.exact, () =>
          got[k] && got[k].every((x, i) => !off(x, i) || (near8(x, py[k][i]) && (nearWhite(x) || nearWhite(py[k][i])))) ? "oklch-white" : null);
      }
      break;
    case "transport":
      check(c, path, "exact plan", worstDiff(got.exact, py.exact), TOL.plan);
      check(c, path, "sinkhorn plan", worstDiff(got.sinkhorn, py.sinkhorn), TOL.sinkhorn);
      break;
    case "export":
      for (const f of Object.keys(py)) {
        // The JSON formats must mean the same; their text differs for non-ASCII names, which Python writes as \u
        // escapes and JavaScript as they are (class "json-escaping", recorded as a bug in tests/test_differential.py).
        const json = ["json", "tailwind", "tokens"].includes(f);
        const sameMeaning = json && JSON.stringify(JSON.parse(got[f])) === JSON.stringify(JSON.parse(py[f]));
        const same = f === "tokens" ? sameMeaning : got[f] === py[f];
        check(c, path, `export ${f}`, same ? 0 : Infinity, 0, () => (sameMeaning ? "json-escaping" : null));
      }
      break;
    case "posterise":
      check(c, path, "posterise", worstDiff(got.out, py.out), TOL.exact);
      break;
    case "palette":
      check(c, path, "palette size", got.colours.length === py.colours.length ? 0 : Infinity, 0);
      if (got.colours.length !== py.colours.length) break;
      if (c.mode === "few") {
        // Colours with equal shares may come in either order (the order k-means found them in, which depends on the
        // random numbers): compare in a canonical order, by share and then by colour.
        const canon = (p) => p.colours.map((col, i) => [p.shares[i], ...col])
          .sort((x, y) => y[0] - x[0] || x[1] - y[1] || x[2] - y[2] || x[3] - y[3]);
        const g = canon(got), w = canon(py);
        check(c, path, "palette colours", worstDiff(g.map((r) => r.slice(1)).flat(), w.map((r) => r.slice(1))), TOL.exact);
        check(c, path, "palette shares", worstDiff(g.map((r) => r[0]), w.map((r) => r[0])), TOL.shares);
      } else {
        const g = labs(got.colours), w = labs(py.colours);
        check(c, path, "palette colours (CIEDE2000)", Math.max(...g.map((x) => Math.min(...w.map((y) => ciede2000(x, y))))), TOL.deltaE);
      }
      break;
    case "transfer": {
      const classify = () => (c.known.includes("round-half") ? "round-half" : null);
      if (c.mode === "few") {
        check(c, path, `transfer ${c.options.smooth ? "smooth" : "sharp"}`, worstDiff(got.out, py.out), c.options.smooth ? TOL.smooth : TOL.sharp, classify);
      } else {
        const g = labs(got.out), w = labs(py.out.flat(1));
        const mean = g.reduce((s, x, i) => s + ciede2000(x, w[i]), 0) / g.length;
        check(c, path, "transfer (mean CIEDE2000)", mean, TOL.deltaE, classify);
      }
      break;
    }
  }
}

const results = {};
const paths = [["js", false]];
if (P.setAcceleration(true) !== "js") paths.push(["wasm", true]);
for (const [path, on] of paths) {
  P.setAcceleration(on);
  for (const c of cases) {
    let got;
    try { got = compute(c); } catch (e) { checks++; failures.push({ id: c.id, kind: c.kind, path, what: `threw: ${e.message}` }); continue; }
    (results[c.id] ||= {})[path] = got;
    compare(c, got, path);
  }
}
// The two JavaScript paths against each other.
if (paths.length === 2) {
  for (const c of cases) {
    const r = results[c.id];
    if (!r || !r.js || !r.wasm) continue;
    const a = JSON.parse(JSON.stringify(r.js, (k, v) => (ArrayBuffer.isView(v) ? Array.from(v) : v)));
    const b = JSON.parse(JSON.stringify(r.wasm, (k, v) => (ArrayBuffer.isView(v) ? Array.from(v) : v)));
    const fa = JSON.stringify(a, (k, v) => v), fb = JSON.stringify(b, (k, v) => v);
    if (fa === fb) { checks++; continue; }
    const va = [], vb = [];
    const walk = (x, out) => (Array.isArray(x) ? x.forEach((y) => walk(y, out)) : x && typeof x === "object" ? Object.keys(x).sort().forEach((k) => walk(x[k], out)) : out.push(x));
    walk(a, va); walk(b, vb);
    check(c, "js-vs-wasm", "paths", worstDiff(vb, va), TOL.paths);
  }
}
writeFileSync(reportPath, JSON.stringify({ checks, paths: paths.map((p) => p[0]), failures, known }));
console.log(`${checks} checks on ${paths.map((p) => p[0]).join(" and ")}: ${failures.length} mismatches, ${known.length} known differences`);
process.exit(failures.length ? 1 : 0);
