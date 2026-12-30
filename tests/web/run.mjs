// Reads a JSON job from stdin, runs js/src/palette.js (the library the browser app copies) on it, prints JSON. Used by tests/test_web.py.
import { readFileSync } from "node:fs";
import * as P from "../../js/src/palette.js";

const job = JSON.parse(readFileSync(0, "utf8"));
const arr = (a) => Float64Array.from(a.flat(Infinity));
const out = {};
out.lab = Array.from(P.rgbToLab(arr(job.rgb)));
out.back = Array.from(P.labToRgb(P.rgbToLab(arr(job.rgb))));
out.mapped = Array.from(P.labToRgb(arr(job.wild), "map"));
out.clipped = Array.from(P.labToRgb(arr(job.wild), "clip"));
out.autoK = job.autoK.map((im) => P.chooseK(arr(im)));
out.mask = Array.from(P.colourMask(arr(job.rgb), job.colours[0], 12, 8));
out.contrast = job.pairs.map(([a, b]) => P.contrastRatio(a, b));
out.readable = job.pairs.map(([a, b]) => P.readable(a, b, 4.5));
out.readableAAA = job.pairs.map(([a, b]) => P.readable(a, b, 7));
out.harmonies = job.colours.map((c) => P.harmonies(c));
out.tokens = P.exportPalette(job.colours, job.shares, "tokens", "test");
out.ase = Array.from(P.toAse(job.colours, "test"));
out.box = Array.from(P.boxMean(arr(job.box.a), job.box.h, job.box.w, job.box.ch, job.box.r));
out.exports = Object.fromEntries(Object.keys(P.FORMATS).map((f) => [f, P.exportPalette(job.colours, job.shares, f, "test")]));
const { h, w } = job.image;
const img = arr(job.image.rgb);
out.posterise = Array.from(P.posterise(img, job.colours));
out.palette = P.palette(img, job.k);
out.vividFlower = P.palette(arr(job.flower.rgb), 4, 0, null, 1);
out.vividZero = P.palette(img, job.k, 0, null, 0);
out.transfer = Array.from(P.transfer(img, h, w, job.colours));
out.transferRaw = Array.from(P.transfer(img, h, w, job.colours, { smooth: false }));
out.transferHalf = Array.from(P.transfer(img, h, w, job.colours, { strength: 0.5 }));
const few = job.few;
out.fewPalette = P.palette(arr(few.rgb), 6, 0, few.alpha ? Float64Array.from(few.alpha.flat()) : null);
out.fewTransfer = Array.from(P.transfer(arr(few.rgb), few.h, few.w, job.colours,
  { alpha: few.alpha ? Float64Array.from(few.alpha.flat()) : null }));
const fewAlpha = few.alpha ? Float64Array.from(few.alpha.flat()) : null;
out.fewMatches = Object.fromEntries(["transport", "rank"].flatMap((match) => [0, 0.5, 1].map((lightness) => [`${match}-${lightness}`,
  Array.from(P.transfer(arr(few.rgb), few.h, few.w, job.colours, { alpha: fewAlpha, shares: job.shares, match, lightness, smooth: false }))])));
out.plans = job.plans.map(({ a, b, cost }) => Array.from(P.transportPlan(a, b, Float64Array.from(cost.flat()))));
out.fewMasked = Array.from(P.transfer(arr(few.rgb), few.h, few.w, job.colours,
  { alpha: fewAlpha, shares: job.shares, smooth: false, mask: Float64Array.from(job.fewMask) }));
{
  const locked = [job.colours[0], job.colours[2]];
  out.locked = P.palette(img, 5, 0, null, 0, locked);
}
out.rankFull = Array.from(P.transfer(img, h, w, job.colours, { shares: job.shares, match: "rank", lightness: 1 }));
try { P.palette(arr(few.rgb), 3, 0, new Float64Array(few.h * few.w)); out.allTransparent = "no error"; }
catch (e) { out.allTransparent = e.message; }
process.stdout.write(JSON.stringify(out));
