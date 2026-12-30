const $ = (id) => document.getElementById(id);
const METRICS = [
  { key: "distance", label: "Colour distance to the source", help: "Sliced Wasserstein distance between the result's Lab colours and the source photo's. Lower is closer.", better: "lower", fmt: (v) => v.toFixed(1) },
  { key: "ssim", label: "Structure kept (SSIM)", help: "Structural similarity of the result's lightness to the original's, 7 × 7 windows. Higher keeps more shading and detail.", better: "higher", fmt: (v) => v.toFixed(3) },
  { key: "edges", label: "Edges kept", help: "Correlation between the gradient magnitudes of the result's lightness and the original's. Higher keeps edges where they were.", better: "higher", fmt: (v) => v.toFixed(3) },
  { key: "grain", label: "Grain", help: "Fine detail in the result's lightness as a multiple of the original's. 1.0 means unchanged; above 1, noise was amplified.", better: "closer to 1", fmt: (v) => v.toFixed(2) + "×" },
  { key: "seconds", label: "Time per photo", help: "Median seconds to repaint one photo at up to 512 pixels across, on the benchmark laptop.", better: "lower", fmt: (v) => v.toFixed(2) + " s" },
];
const data = await (await fetch("results.json")).json();
$("env").textContent = data.environment || "";

const average = (v) => v.reduce((a, b) => a + b, 0) / v.length;
const median = (v) => { const s = [...v].sort((a, b) => a - b), h = s.length >> 1; return s.length % 2 ? s[h] : (s[h - 1] + s[h]) / 2; };

function bootstrap(values, stat = average, reps = 2000) {
  // Same resampling idea as the Python script: resample photo pairs, take the statistic.
  let seed = 1;
  const rand = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  const n = values.length, means = new Float64Array(reps), pick = new Array(n);
  for (let r = 0; r < reps; r++) { for (let i = 0; i < n; i++) pick[i] = values[Math.floor(rand() * n)]; means[r] = stat(pick); }
  means.sort();
  return [means[Math.floor(0.025 * reps)], means[Math.floor(0.975 * reps)]];
}

const rows = Object.entries(data.methods).map(([name, scores]) => {
  const stats = {};
  for (const m of METRICS) {
    // Times use the median: one photo timed while the computer slept or was busy would swamp a mean.
    const stat = m.key === "seconds" ? median : average, v = scores[m.key];
    stats[m.key] = { mean: stat(v), ci: bootstrap(v, stat) };
  }
  return { name, ours: name.startsWith("Palette Thief"), main: name === data.default, stats };
});

let metric = METRICS[0];
$("metrics").innerHTML = METRICS.map((m, i) => `<button data-m="${i}" aria-pressed="${i === 0}">${m.label}</button>`).join("");
$("metrics").addEventListener("click", (e) => {
  const b = e.target.closest("[data-m]");
  if (!b) return;
  metric = METRICS[+b.dataset.m];
  $("metrics").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b));
  render();
});
$("toggle-table").addEventListener("click", () => {
  const show = $("table").hidden;
  $("table").hidden = !show;
  $("toggle-table").setAttribute("aria-pressed", show);
  $("toggle-table").textContent = show ? "Hide the table" : "Show as a table";
});

function render() {
  const key = metric.key;
  const order = [...rows].sort((a, b) => {
    const va = a.stats[key].mean, vb = b.stats[key].mean;
    if (metric.better === "higher") return vb - va;
    if (metric.better === "closer to 1") return Math.abs(va - 1) - Math.abs(vb - 1);
    return va - vb;
  });
  $("chart-title").textContent = `${metric.label} (${metric.better} is better)`;
  $("chart-help").textContent = metric.help;
  const lo = Math.min(...order.map((r) => r.stats[key].ci[0])), hi = Math.max(...order.map((r) => r.stats[key].ci[1]));
  const pad = (hi - lo) * 0.08 || 1, x0 = key === "seconds" ? 0 : lo - pad, x1 = hi + pad;
  const W = 960, rowH = 26, left = 330, right = 30, top = 24, H = top + order.length * rowH + 30;
  const X = (v) => left + ((v - x0) / (x1 - x0)) * (W - left - right);
  const ticks = [];
  const step = niceStep((x1 - x0) / 6);
  for (let v = Math.ceil(x0 / step) * step; v <= x1 + 1e-9; v += step) ticks.push(v);
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${metric.label} for each method, with 95% intervals">`;
  for (const v of ticks) {
    svg += `<line x1="${X(v)}" x2="${X(v)}" y1="${top - 6}" y2="${H - 26}" stroke="var(--grid)"/>`;
    svg += `<text x="${X(v)}" y="${H - 8}" text-anchor="middle" fill="var(--text-secondary)">${metric.fmt(v).replace(/×| s/, "")}</text>`;
  }
  if (key === "grain") svg += `<line x1="${X(1)}" x2="${X(1)}" y1="${top - 6}" y2="${H - 26}" stroke="var(--text-secondary)" stroke-dasharray="3 3"/>`;
  order.forEach((r, i) => {
    const y = top + i * rowH + rowH / 2, s = r.stats[key], colour = r.ours ? "var(--series-1)" : "var(--other)";
    svg += `<text x="${left - 12}" y="${y + 4}" text-anchor="end" fill="${r.ours ? "var(--text-primary)" : "var(--text-secondary)"}"${r.main ? ' font-weight="700"' : ""}>${esc(r.name)}</text>`;
    svg += `<line x1="${X(s.ci[0])}" x2="${X(s.ci[1])}" y1="${y}" y2="${y}" stroke="${colour}" stroke-width="2" stroke-linecap="round"/>`;
    svg += `<circle cx="${X(s.mean)}" cy="${y}" r="${r.main ? 6 : 5}" fill="${colour}" stroke="var(--surface-1)" stroke-width="2"/>`;
    svg += `<rect class="hit" data-i="${rows.indexOf(r)}" x="0" y="${y - rowH / 2}" width="${W}" height="${rowH}"/>`;
  });
  svg += "</svg>";
  $("chart").innerHTML = svg;
  $("table").innerHTML = `<table><thead><tr><th scope="col">Method</th>${METRICS.map((m) => `<th scope="col">${m.label}</th>`).join("")}</tr></thead><tbody>${
    order.map((r) => `<tr class="${r.ours ? "ours" : ""}"><td>${esc(r.name)}</td>${METRICS.map((m) => `<td>${m.fmt(r.stats[m.key].mean)}</td>`).join("")}</tr>`).join("")
  }</tbody></table>`;
}

function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}
const esc = (t) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const tip = $("tip");
$("chart").addEventListener("pointermove", (e) => {
  const hit = e.target.closest(".hit");
  if (!hit) { tip.hidden = true; return; }
  const r = rows[+hit.dataset.i], s = r.stats[metric.key];
  tip.innerHTML = `<b>${esc(r.name)}</b>${metric.label}: ${metric.fmt(s.mean)}<br><span>95% interval ${metric.fmt(s.ci[0])} to ${metric.fmt(s.ci[1])}</span>`;
  tip.hidden = false;
  const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
  tip.style.left = `${x}px`; tip.style.top = `${e.clientY + 14}px`;
});
$("chart").addEventListener("pointerleave", () => { tip.hidden = true; });
render();
