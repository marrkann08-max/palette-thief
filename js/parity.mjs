// Checks the library (src/palette.js, as packaged) against tests/fixtures/parity.json: the Python package's answers to the same inputs
// (written by tools/make_fixtures.py). Run from a source checkout: node js/parity.mjs (also part of `npm test`).
// With --js (or PALETTE_THIEF_WASM=0) it checks the plain JavaScript path instead of the WebAssembly kernels.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import * as P from "./palette.js";   // copied from src/ by copy.mjs (Node 18 needs the package's "type": "module")

if (process.argv.includes("--js") || process.env.PALETTE_THIEF_WASM === "0") P.setAcceleration(false);
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const fix = JSON.parse(readFileSync(here("../tests/fixtures/parity.json"), "utf8"));
const { exact: E, perceptual: Q } = fix;
const flat = (a) => Float64Array.from(a.flat(Infinity));
let failures = 0, checks = 0;

function close(name, got, want, tol) {
  const g = Array.from(got).flat(Infinity), w = want.flat(Infinity);
  checks++;
  if (g.length !== w.length) { failures++; console.error(`${name}: ${g.length} values, expected ${w.length}`); return; }
  let worst = 0, at = -1;
  for (let i = 0; i < w.length; i++) { const d = Math.abs(g[i] - w[i]); if (!(d <= worst)) { worst = d; at = i; } }
  if (!(worst <= tol)) { failures++; console.error(`${name}: off by ${worst} at ${at} (tolerance ${tol})`); }
}
function same(name, got, want) {
  checks++;
  if (JSON.stringify(got) !== JSON.stringify(want)) { failures++; console.error(`${name}: differs\n  got  ${String(got).slice(0, 200)}\n  want ${String(want).slice(0, 200)}`); }
}
const rgba = (img) => {
  const px = img.flat(1);
  return { rgb: Float64Array.from(px.flatMap((p) => p.slice(0, 3))), alpha: Float64Array.from(px.map((p) => p[3])), h: img.length, w: img[0].length };
};

close("rgbToLab", P.rgbToLab(flat(E.rgbToLab.rgb)), E.rgbToLab.lab, E.rgbToLab.tol);
close("labToRgb clip", P.labToRgb(flat(E.labToRgb.lab), "clip"), E.labToRgb.clip, E.labToRgb.tol);
close("labToRgb map", P.labToRgb(flat(E.labToRgb.lab), "map"), E.labToRgb.map, E.labToRgb.tol);
E.contrast.pairs.forEach(([a, b], i) => {
  close(`contrastRatio ${i}`, [P.contrastRatio(a, b)], [E.contrast.ratio[i]], E.contrast.tol);
  close(`readable ${i}`, P.readable(a, b, 4.5), E.contrast.readableAA[i], E.contrast.tol);
});
E.harmonies.colours.forEach((c, i) => {
  const got = P.harmonies(c), want = E.harmonies.out[i];
  same(`harmonies ${i} names`, Object.keys(got).sort(), Object.keys(want).sort());
  for (const k of Object.keys(want)) close(`harmonies ${i} ${k}`, got[k].flat(), want[k], E.harmonies.tol);
});
E.transportPlan.cases.forEach(({ a, b, cost, plan }, i) => close(`transportPlan ${i}`, P.transportPlan(a, b, flat(cost)), plan, E.transportPlan.tol));
E.sinkhorn.cases.forEach(({ a, b, cost, reg, plan }, i) =>
  close(`sinkhorn ${i}`, P.transportPlan(a, b, flat(cost), { method: "sinkhorn", reg }), plan, E.sinkhorn.tol));
{
  const a = E.boxMean.a;
  close("boxMean", P.boxMean(flat(a), a.length, a[0].length, 3, E.boxMean.r), E.boxMean.out, E.boxMean.tol);
}
{
  const p = E.posterise, img = flat(p.image8).map((v) => v / 255);
  close("posterise", P.posterise(img, p.colours), p.index.flat().map((j) => p.colours[j]), p.tol);
}
{
  const f = rgba(E.fewPalette.rgba);
  const got = P.palette(f.rgb, E.fewPalette.k, 0, f.alpha);
  close("fewPalette colours", got.colours, E.fewPalette.colours, E.fewPalette.tol);
  close("fewPalette shares", got.shares, E.fewPalette.shares, E.fewPalette.tol);
}
{
  const t = E.fewTransfer, f = rgba(t.rgba);
  for (const c of t.cases) {
    const got = P.transfer(f.rgb, f.h, f.w, t.colours, { alpha: f.alpha, shares: t.shares, match: c.match, lightness: c.lightness, smooth: false });
    close(`fewTransfer ${c.match} ${c.lightness}`, got, c.out, t.tol);
  }
  const m = E.maskedTransfer, g = rgba(m.rgba);
  close("maskedTransfer", P.transfer(g.rgb, g.h, g.w, m.colours, { alpha: g.alpha, shares: m.shares, smooth: false, mask: flat(m.mask) }), m.out, m.tol);
}
{
  const c = E.colourMask;
  close("colourMask", P.colourMask(flat(c.rgb), c.colour, c.tolerance, c.softness), c.out, c.tol);
}
for (const [fmt, text] of Object.entries(E.exports.out)) {
  const got = P.exportPalette(E.exports.colours, E.exports.shares, fmt, E.exports.name);
  same(`export ${fmt}`, fmt === "tokens" ? JSON.parse(got) : got, fmt === "tokens" ? JSON.parse(text) : text);
}
same("toAse", Buffer.from(P.toAse(E.ase.colours, E.ase.name)).toString("hex"), E.ase.hex);

// Perceptual cases: the two sides cluster with different random numbers, so they must agree to within a CIEDE2000 tolerance.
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
const labs = (rgb) => { const l = P.rgbToLab(Float64Array.from(rgb.flat(Infinity))); return Array.from({ length: l.length / 3 }, (_, i) => [l[3 * i], l[3 * i + 1], l[3 * i + 2]]); };
{
  const p = Q.palette, img = flat(p.image8).map((v) => v / 255);
  const got = labs(P.palette(img, p.k).colours), want = labs(p.colours);
  const worst = Math.max(...got.map((g) => Math.min(...want.map((w) => ciede2000(g, w)))));
  checks++;
  if (!(worst < p.maxDeltaE)) { failures++; console.error(`palette: a colour is ${worst.toFixed(2)} from Python's (tolerance ${p.maxDeltaE})`); }
}
{
  const t = Q.transfer, img = flat(t.image8).map((v) => v / 255), h = t.image8.length, w = t.image8[0].length;
  for (const c of t.cases) {
    const got = labs(Array.from(P.transfer(img, h, w, t.colours, c.options))), want = labs(c.out8.flat(Infinity).map((v) => v / 255));
    const mean = got.reduce((s, g, i) => s + ciede2000(g, want[i]), 0) / got.length;
    checks++;
    if (!(mean < t.maxDeltaE)) { failures++; console.error(`transfer ${JSON.stringify(c.options)}: mean CIEDE2000 ${mean.toFixed(2)} (tolerance ${t.maxDeltaE})`); }
  }
}
// The WebAssembly kernels against the plain JavaScript, on pictures with more going on than the fixtures (odd sizes, a
// row wider than one band of the kernels, masks, both gamut modes, locked and vivid palettes): k-means must find the
// same clusters, and colours may differ only by rounding.
if (P.acceleration() !== "js") {
  const picture = (w, h, seed) => {
    const rand = P.rng(seed), rgb = new Float64Array(3 * w * h);
    for (let p = 0; p < w * h; p++) {
      const x = (p % w) / w, y = Math.floor(p / w) / h, band = Math.floor(5 * x + 3 * y) % 4;
      for (let c = 0; c < 3; c++) rgb[3 * p + c] = Math.min(1, Math.max(0, [[0.9, 0.2, 0.1], [0.1, 0.5, 0.9], [0.2, 0.8, 0.3], [0.95, 0.9, 0.85]][band][c] * (0.6 + 0.4 * y) + 0.08 * (rand() - 0.5)));
    }
    return rgb;
  };
  const both = (f) => { P.setAcceleration(false); const js = f(); P.setAcceleration(true); return [js, f()]; };
  const cols = [[0.95, 0.85, 0.3], [0.2, 0.1, 0.3], [0.1, 0.6, 0.6], [0.8, 0.3, 0.5]];
  for (const [w, h] of [[97, 61], [17000, 9], [300, 200]]) {
    const rgb = picture(w, h, w), mask = P.colourMask(rgb, [0.9, 0.2, 0.1], 25);
    for (const k of [5, "auto"]) {
      const [a, b] = both(() => P.palette(rgb, k));
      same(`paths: palette ${w}x${h} k=${k}`, b.shares, a.shares);
      close(`paths: palette ${w}x${h} k=${k}`, b.colours.flat(), a.colours.flat(), 1e-12);
    }
    {
      const [a, b] = both(() => P.palette(rgb, 6, 3, null, 0.7, [[0.5, 0.5, 0.5]]));
      same(`paths: locked palette ${w}x${h}`, b.shares, a.shares);
      close(`paths: locked palette ${w}x${h}`, b.colours.flat(), a.colours.flat(), 1e-12);
    }
    {
      const [a, b] = both(() => P.palette(rgb, 6, 1, null, 0.8));
      same(`paths: vivid palette ${w}x${h}`, b.shares, a.shares);
    }
    {
      const lab = P.rgbToLab(rgb).map((v, i) => (i % 3 ? 1.6 * v : v));
      for (const gamut of ["clip", "map"]) {
        const [a, b] = both(() => P.labToRgb(lab, gamut));
        close(`paths: labToRgb ${gamut} ${w}x${h}`, b, Array.from(a), 1e-12);
      }
    }
    for (const options of [{}, { gamut: "clip" }, { mask }, { smooth: false, mask }, { match: "rank", strength: 0.7 }, { match: "sinkhorn" }]) {
      const [a, b] = both(() => P.transfer(rgb, h, w, cols, options));
      close(`paths: transfer ${w}x${h} ${JSON.stringify(Object.keys(options))}`, b, Array.from(a), 1e-9);
    }
  }
  const x = P.rgbToLab(picture(301, 1, 4));
  for (const fixed of [null, P.rgbToLab(Float64Array.from([0.5, 0.5, 0.5, 0.1, 0.1, 0.1]))]) {
    const [a, b] = both(() => P.kmeans(x, 7, { seed: 2, fixed, restarts: 3 }));
    same(`paths: kmeans labels fixed=${!!fixed}`, Array.from(b.labels), Array.from(a.labels));
    same(`paths: kmeans centres fixed=${!!fixed}`, Array.from(b.centres), Array.from(a.centres));
    same(`paths: kmeans inertia fixed=${!!fixed}`, b.inertia, a.inertia);
  }
}
if (failures) { console.error(`${failures} of ${checks} parity checks failed`); process.exit(1); }
console.log(`ok: ${checks} parity checks against the Python package's answers (${P.acceleration()})`);
