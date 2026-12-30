// Optimal transport between two small weighted sets (as core.transport_plan): exact, by successive shortest paths,
// or entropy-regularised (Sinkhorn). transfer() uses it to match a picture's clusters to a palette's colours.
import { checkWeights } from "./validate.js";

function logSumExp(vals) {
  let top = -Infinity;
  for (const v of vals) if (v > top) top = v;
  if (!Number.isFinite(top)) return top;
  let sum = 0;
  for (const v of vals) sum += Math.exp(v - top);
  return Math.log(sum) + top;
}

/** Entropy-regularised transport, as core._sinkhorn: log domain, epsilon halved towards reg * mean(cost), then
 * rounded so the rows and columns sum exactly to a and b (Altschuler, Weed and Rigollet 2017). */
function sinkhorn(a, b, cost, reg, tol = 1e-7, maxIter = 5000) {
  const n = a.length, m = b.length;
  // Negative costs are shifted by their minimum, as in core._sinkhorn: a constant shift changes no plan's ranking
  // and keeps eps (measured in the mean cost) positive; a negative eps would maximise the cost instead.
  let low = 0;
  for (const c of cost) if (c < low) low = c;
  if (low < 0) cost = cost.map((c) => c - low);
  let scale = 0;
  for (const c of cost) scale += c;
  scale = scale / cost.length || 1;
  const epsFinal = Math.max(reg * scale, 1e-9 * scale);
  const la = a.map(Math.log), lb = b.map(Math.log);
  let u = new Float64Array(n), v = new Float64Array(m), eps = Math.max(scale, epsFinal);
  const row = new Float64Array(n), tmpM = new Float64Array(m), tmpN = new Float64Array(n);
  for (;;) {
    const stageTol = eps <= epsFinal ? tol : Math.max(tol, 1e-3);
    for (let it = 0; it < maxIter; it++) {
      let err = 0;
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < m; j++) tmpM[j] = -cost[i * m + j] / eps + v[j];
        row[i] = logSumExp(tmpM);
        err += Math.abs(Math.exp(u[i] + row[i]) - a[i]);
      }
      if (err < stageTol) break;
      for (let i = 0; i < n; i++) u[i] = la[i] - row[i];
      for (let j = 0; j < m; j++) {
        for (let i = 0; i < n; i++) tmpN[i] = -cost[i * m + j] / eps + u[i];
        v[j] = lb[j] - logSumExp(tmpN);
      }
    }
    if (eps <= epsFinal) break;
    const next = Math.max(eps / 2, epsFinal);
    u = u.map((x) => (x * eps) / next); v = v.map((x) => (x * eps) / next); eps = next;
  }
  const plan = new Float64Array(n * m);
  for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) {
    const e = u[i] + v[j] - cost[i * m + j] / eps;
    plan[i * m + j] = Number.isNaN(e) ? 0 : Math.exp(e);
  }
  // Round to the exact marginals.
  for (let i = 0; i < n; i++) {
    let r = 0;
    for (let j = 0; j < m; j++) r += plan[i * m + j];
    const f = r > 0 ? Math.min(1, a[i] / r) : 1;
    for (let j = 0; j < m; j++) plan[i * m + j] *= f;
  }
  for (let j = 0; j < m; j++) {
    let c = 0;
    for (let i = 0; i < n; i++) c += plan[i * m + j];
    const f = c > 0 ? Math.min(1, b[j] / c) : 1;
    for (let i = 0; i < n; i++) plan[i * m + j] *= f;
  }
  const er = a.map((x, i) => { let r = 0; for (let j = 0; j < m; j++) r += plan[i * m + j]; return x - r; });
  const ec = b.map((x, j) => { let c = 0; for (let i = 0; i < n; i++) c += plan[i * m + j]; return x - c; });
  const total = er.reduce((x, y) => x + y, 0);
  if (total > 0) for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) plan[i * m + j] = Math.max(0, plan[i * m + j] + (er[i] * ec[j]) / total);
  return plan;
}

/** Optimal transport between two small weighted sets, as core.transport_plan: method "exact" (the default) or
 * "sinkhorn" (entropy-regularised, reg times the mean cost). */
export function transportPlan(a, b, cost, { method = "exact", reg = 0.01 } = {}) {
  if (method !== "exact" && method !== "sinkhorn") throw new Error("method must be one of exact, sinkhorn");
  if (!(reg > 0)) throw new Error("reg must be greater than 0");
  checkWeights(a, a?.length ?? 0, "transportPlan's first masses", { negative: true });
  checkWeights(b, b?.length ?? 0, "transportPlan's second masses", { negative: true });
  if (!cost || cost.length !== a.length * b.length) throw new Error(`transportPlan needs a cost for each pair: ${a.length * b.length} numbers, got ${cost?.length}`);
  for (const c of cost) if (!Number.isFinite(c)) throw new Error("transportPlan needs finite costs (found NaN or infinity)");
  if (method === "sinkhorn") {
    const sa0 = a.reduce((x, y) => x + Math.max(y, 0), 0), sb0 = b.reduce((x, y) => x + Math.max(y, 0), 0);
    return sinkhorn(a.map((v) => Math.max(v, 0) / sa0), b.map((v) => Math.max(v, 0) / sb0), Float64Array.from(cost), reg);
  }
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
