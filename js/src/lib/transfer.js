// Colour transfer: each cluster of the picture moves towards the palette colours transport gives it, smoothed
// edge-aware by a guided filter, at low resolution and then upsampled (as core.transfer).
import { labToRgb, rgbToLab, roundEven } from "./colour.js";
import { kmeans, samplePixels, sqDist } from "./kmeans.js";
import { distinct } from "./palettes.js";
import { transportPlan } from "./transport.js";
import { checkAlpha, checkColours, checkPixels, checkWeights } from "./validate.js";
import { kernels } from "./wasm.js";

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
      const sj = sOrder[roundEven(n * (k - 1) / (kt - 1))];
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
  checkPixels(rgb, h, w); checkAlpha(alpha, h * w); checkColours(colours);
  if (shares) checkWeights(shares, colours.length, "shares");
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
