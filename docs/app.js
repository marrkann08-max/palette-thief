import { AA, AA_LARGE, AAA, contrastRatio, exportPalette, harmonies, readable, toAse, toHex } from "./palette.js";

const SOURCE_SIDE = 512;    // the palette samples 6,000 pixels, so a small copy is plenty
const TARGET_SIDE = 1600;   // repaint size in the browser
const LARGE_SIDE = 3200;    // "Download large"
const PREVIEW_SIDE = 1200;  // the source picture is only shown, so this is plenty
const FORMATS = [["css", "CSS"], ["tailwind", "Tailwind"], ["tokens", "Design tokens"], ["scss", "SCSS"], ["json", "JSON"],
  ["hex", "Hex"], ["gpl", "GIMP"], ["ase", "Adobe ASE"]];
const EXT = { css: "css", tailwind: "json", tokens: "tokens.json", scss: "scss", json: "json", hex: "txt", gpl: "gpl", ase: "ase" };

const $ = (id) => document.getElementById(id);
const state = {
  source: null, target: null, targetBlob: null, pal: null, locked: [], mode: "transfer", fmt: "css", sourceName: "palette",
  pick: null, fixCell: null,
};

// ---------- worker ----------
const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
let nextId = 0;
const pending = new Map();
worker.onmessage = ({ data }) => {
  const p = pending.get(data.id);
  pending.delete(data.id);
  if (data.error) p.reject(new Error(data.error)); else p.resolve(data.result);
};
function run(job, rgba = null) {
  const id = ++nextId, copy = rgba && rgba.slice();
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, job, rgba: copy && copy.buffer }, copy ? [copy.buffer] : []);
  });
}

// Workers that can draw (OffscreenCanvas) decode and shrink uploads themselves; others fall back to the page.
const workerCanDecode = typeof OffscreenCanvas !== "undefined" && "transferToImageBitmap" in OffscreenCanvas.prototype;

// ---------- images ----------
/** The picture's RGBA bytes, at most maxSide pixels across. */
function toPixels(img, maxSide) {
  const s = Math.min(1, maxSide / Math.max(img.width, img.height));
  const w = Math.max(1, Math.round(img.width * s)), h = Math.max(1, Math.round(img.height * s));
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, 0, 0, w, h);
  return { rgba: ctx.getImageData(0, 0, w, h).data, w, h };
}

function draw(canvas, rgba, w, h) {
  canvas.width = w; canvas.height = h;
  canvas.getContext("2d").putImageData(new ImageData(rgba, w, h), 0, 0);
}

/** Decode a picture off the main thread and shrink it to at most maxSide pixels across. */
async function decode(blob, maxSide) {
  let bmp;
  try {
    bmp = await createImageBitmap(blob);
  } catch {
    throw new Error("That file couldn't be read as a picture.");
  }
  const s = maxSide / Math.max(bmp.width, bmp.height);
  if (s < 1) {
    const small = await createImageBitmap(bmp, {
      resizeWidth: Math.max(1, Math.round(bmp.width * s)), resizeHeight: Math.max(1, Math.round(bmp.height * s)), resizeQuality: "high",
    });
    bmp.close();
    bmp = small;
  }
  return bmp;
}

/** {rgba, w, h} at most maxSide across, plus a preview bitmap at most previewSide across. */
async function loadPicture(blob, maxSide, previewSide) {
  if (workerCanDecode) {
    const r = await run({ kind: "load", blob, maxSide, previewSide });
    return { rgba: new Uint8ClampedArray(r.rgba), w: r.w, h: r.h, preview: r.preview };
  }
  const img = await decode(blob, Math.max(maxSide, previewSide));
  return { ...toPixels(img, maxSide), preview: img };
}

async function setImage(which, blob, name, scene = null) {
  const side = which === "source" ? SOURCE_SIDE : TARGET_SIDE;
  const pic = await loadPicture(blob, side, which === "source" ? PREVIEW_SIDE : TARGET_SIDE);
  const img = pic.preview;
  document.querySelectorAll(`[data-for="${which}"]`).forEach((b) => b.setAttribute("aria-pressed", b.dataset.scene === scene));
  const drop = $(`drop-${which}`);
  drop.querySelector("canvas")?.remove();
  const shown = document.createElement("canvas");
  shown.width = img.width; shown.height = img.height;
  shown.getContext("2d").drawImage(img, 0, 0);
  shown.setAttribute("role", "img");
  shown.setAttribute("aria-label", which === "source" ? "Picture the colours come from" : "Picture to repaint");
  drop.prepend(shown);
  drop.classList.add("has-image");
  img.close();
  const { rgba, w, h } = pic;
  if (which === "source") {
    state.source = { rgba, w, h };
    state.sourceName = slug(name);
    state.locked = [];
    await updatePalette();
  } else {
    state.target = { rgba, w, h };
    state.targetBlob = blob;
    state.pick = null;
    renderPick();
    draw($("before"), state.target.rgba, state.target.w, state.target.h);
    await repaint();
  }
}

async function scene(name) {
  const res = await fetch(`scenes/${name}.jpg`);
  if (!res.ok) throw new Error(`Couldn't load the ${name} scene.`);
  return res.blob();
}

const slug = (name) => (name || "palette").replace(/\.[^.]+$/, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "palette";
const fromHex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);

// ---------- palette ----------
async function updatePalette() {
  if (!state.source) return;
  const auto = $("auto-k").checked;
  const locked = state.pal ? state.pal.colours.filter((_, i) => state.locked[i]) : [];
  const k = auto ? "auto" : +$("k").value;
  const pal = await run({ kind: "palette", k, vivid: +$("vivid").value / 100, locked }, state.source.rgba);
  const lockedHex = new Set(locked.map(toHex));
  state.pal = pal;
  state.locked = pal.colours.map((c) => lockedHex.has(toHex(c)));
  if (auto) { $("k").value = pal.colours.length; $("k-out").textContent = `${pal.colours.length}`; }
  const asked = +$("k").value, got = pal.colours.length;
  $("k-note").textContent = auto ? `Auto: ${got} colours a person would tell apart.`
    : got < asked ? `This picture has only ${got} distinct colour${got === 1 ? "" : "s"}.` : "";
  renderPalette();
  await repaint();
}

function renderPalette() {
  const { colours, shares } = state.pal;
  const hexes = colours.map(toHex);
  $("strip").innerHTML = hexes.map((h, i) => `<span style="background:${h};flex:${shares[i]}" title="${h}"></span>`).join("");
  $("swatches").innerHTML = hexes.map((h, i) => `
    <div class="swatch${state.locked[i] ? " locked" : ""}" data-i="${i}">
      <label class="pick" title="Edit ${h}"><i style="background:${h}"></i><input type="color" value="${h}" data-edit="${i}" aria-label="Edit colour ${i + 1}, ${h}"></label>
      <span class="meta"><button class="hexbtn" data-hex="${h}" aria-label="Copy ${h}"><b>${h}</b></button><small>${(shares[i] * 100).toFixed(1)}%</small></span>
      <button class="lock" data-lock="${i}" aria-pressed="${state.locked[i]}" aria-label="${state.locked[i] ? "Unlock" : "Lock"} ${h}" title="${state.locked[i] ? "Locked: kept when the palette changes" : "Lock: keep this colour when the palette changes"}">${state.locked[i] ? "🔒" : "🔓"}</button>
    </div>`).join("");
  $("unlock-all").hidden = !state.locked.some(Boolean);
  $("brand").innerHTML = hexes.slice(0, 4).map((h) => `<span style="background:${h}"></span>`).join("");
  renderCode();
  renderContrast();
  renderHarmonyBase();
}

function renderCode() {
  $("tabs").innerHTML = FORMATS.map(([f, label]) =>
    `<button role="tab" data-fmt="${f}" aria-selected="${f === state.fmt}" aria-pressed="${f === state.fmt}">${label}</button>`).join("");
  $("copy").disabled = state.fmt === "ase";
  if (!state.pal) { $("code").textContent = ""; return; }
  $("code").textContent = state.fmt === "ase"
    ? `Adobe Swatch Exchange is a binary file: use Download.\nIt opens in Photoshop, Illustrator, InDesign and Affinity apps\n(${state.pal.colours.length} swatches in a group named "${state.sourceName}").`
    : exportPalette(state.pal.colours, state.pal.shares, state.fmt, state.sourceName);
}

/** Replace palette colour i (a contrast fix) and lock it, then repaint. */
function setColour(i, rgb) {
  state.pal.colours[i] = rgb;
  state.locked[i] = true;
  renderPalette();
  scheduleRepaint();
}

// ---------- contrast ----------
function grade(r) {
  return r >= AAA ? "AAA" : r >= AA ? "AA" : r >= AA_LARGE ? "AA large" : "fails";
}

function renderContrast() {
  const cs = state.pal.colours, hexes = cs.map(toHex);
  const head = `<tr><th></th>${hexes.map((h) => `<th scope="col"><i style="background:${h}"></i>${h}</th>`).join("")}</tr>`;
  const rows = cs.map((fg, i) => `<tr><th scope="row"><i style="background:${hexes[i]}"></i>${hexes[i]}</th>${cs.map((bg, j) => {
    if (i === j) return `<td class="self"><button disabled style="background:${hexes[j]};color:${hexes[i]}" aria-label="Same colour">Aa</button></td>`;
    const r = contrastRatio(fg, bg), g = grade(r);
    return `<td><button data-fg="${i}" data-bg="${j}" style="background:${hexes[j]};color:${hexes[i]}" aria-label="${hexes[i]} on ${hexes[j]}: ${r.toFixed(1)} to 1, ${g}">Aa<small>${r.toFixed(1)} ${g === "fails" ? "✕" : g}</small></button></td>`;
  }).join("")}</tr>`).join("");
  $("contrast").innerHTML = `<table>${head}${rows}</table>`;
  renderFix();
}

function renderFix() {
  const cell = state.fixCell, cs = state.pal.colours;
  if (!cell || cell[0] >= cs.length || cell[1] >= cs.length) { $("fix").textContent = ""; return; }
  const [i, j] = cell, fg = cs[i], bg = cs[j], r = contrastRatio(fg, bg);
  const parts = [`<span class="sample" style="background:${toHex(bg)};color:${toHex(fg)}">${toHex(fg)} on ${toHex(bg)}</span> ${r.toFixed(2)}:1, ${grade(r)}.`];
  for (const [label, target] of [["AA", AA], ["AAA", AAA]]) {
    if (r >= target) continue;
    const fixed = readable(fg, bg, target);
    parts.push(`<button data-fix="${i}" data-rgb="${fixed.join(",")}">Use ${toHex(fixed)} for ${label} (${contrastRatio(fixed, bg).toFixed(1)}:1)</button>`);
  }
  if (parts.length === 1) parts.push("Readable as it is.");
  $("fix").innerHTML = parts.join(" ");
}

// ---------- harmonies ----------
function renderHarmonyBase() {
  const sel = $("harmony-base"), keep = Math.min(+sel.value || 0, state.pal.colours.length - 1);
  sel.innerHTML = state.pal.colours.map((c, i) => `<option value="${i}">${toHex(c)}</option>`).join("");
  sel.value = String(keep);
  renderHarmony();
}

function renderHarmony() {
  const base = state.pal.colours[+$("harmony-base").value || 0];
  const sets = harmonies(base);
  $("harmony").innerHTML = Object.entries(sets).map(([name, cols]) =>
    `<div class="line"><span>${name[0].toUpperCase() + name.slice(1)}</span><span class="chips">${cols.map((c) => `<span style="background:${toHex(c)}" title="${toHex(c)}"></span>`).join("")}</span>`
    + `<button data-harmony="${name}" aria-label="Use the ${name} colours as the palette">Use</button></div>`).join("");
}

// ---------- repaint ----------
let repaintToken = 0, repaintTimer;
function scheduleRepaint() {
  clearTimeout(repaintTimer);
  repaintTimer = setTimeout(() => repaint().catch(report), 120);
}

function repaintJob(w, h) {
  return {
    kind: state.mode, h, w, colours: state.pal.colours, shares: state.pal.shares, smooth: $("smooth").checked,
    strength: +$("strength").value / 100, lightness: +$("lightness").value / 100, match: $("match").value,
    pick: $("region").value === "pick" ? state.pick : null, tolerance: +$("tolerance").value,
  };
}

async function repaint() {
  if (!state.pal || !state.target) return;
  if ($("region").value === "pick" && !state.pick) {
    draw($("after"), state.target.rgba.slice(), state.target.w, state.target.h);
    $("compare").classList.add("ready");
    $("status").textContent = "Click the picture to pick a colour.";
    return;
  }
  const token = ++repaintToken, t0 = performance.now();
  const { rgba, w, h } = state.target;
  $("status").textContent = "Repainting…";
  const out = new Uint8ClampedArray(await run(repaintJob(w, h), rgba));
  if (token !== repaintToken) return;   // a newer request has started
  draw($("after"), out, w, h);
  $("compare").classList.add("ready");
  $("download-image").disabled = false;
  $("download-large").disabled = !state.targetBlob;
  $("status").textContent = `${w} × ${h} px in ${((performance.now() - t0) / 1000).toFixed(1)} s`;
}

async function downloadLarge() {
  if (!state.targetBlob || !state.pal) return;
  $("download-large").disabled = true;
  $("status").textContent = "Repainting at full size…";
  try {
    const t0 = performance.now();
    const pic = await loadPicture(state.targetBlob, LARGE_SIDE, 16);
    pic.preview.close?.();
    const out = new Uint8ClampedArray(await run(repaintJob(pic.w, pic.h), pic.rgba));
    const c = document.createElement("canvas");
    draw(c, out, pic.w, pic.h);
    c.toBlob((b) => download(b, `${state.mode === "transfer" ? "repainted" : "posterised"}-${pic.w}x${pic.h}.png`), "image/png");
    $("status").textContent = `Saved ${pic.w} × ${pic.h} px in ${((performance.now() - t0) / 1000).toFixed(1)} s`;
  } finally {
    $("download-large").disabled = false;
  }
}

// ---------- picking a colour to recolour ----------
function renderPick() {
  const picking = $("region").value === "pick";
  $("tolerance-row").hidden = !picking;
  $("pick-note").hidden = !picking;
  $("compare").classList.toggle("picking", picking);
  $("pick-note").innerHTML = state.pick
    ? `Recolouring parts near <span class="picked" style="background:${toHex(state.pick)}"></span> ${toHex(state.pick)}. Click the picture to choose another colour.`
    : "Click the picture to choose the colour to recolour.";
}

function pickAt(event) {
  if ($("region").value !== "pick" || !state.target) return;
  const canvas = $("before"), box = canvas.getBoundingClientRect();
  // The canvas is drawn with object-fit: contain, so find the picture's box inside it.
  const scale = Math.min(box.width / canvas.width, box.height / canvas.height);
  const dw = canvas.width * scale, dh = canvas.height * scale;
  const x = Math.floor((event.clientX - box.left - (box.width - dw) / 2) / scale);
  const y = Math.floor((event.clientY - box.top - (box.height - dh) / 2) / scale);
  if (x < 0 || y < 0 || x >= canvas.width || y >= canvas.height) return;
  const i = 4 * (y * state.target.w + x), px = state.target.rgba;
  state.pick = [px[i] / 255, px[i + 1] / 255, px[i + 2] / 255];
  renderPick();
  repaint().catch(report);
}

// ---------- wiring ----------
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.remove("show"), 1400);
}

async function copy(text, what) {
  try { await navigator.clipboard.writeText(text); toast(`Copied ${what}`); } catch { toast("Copy failed: select the text instead"); }
}

function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function report(err) {
  $("status").textContent = err.message;
  toast(err.message);
}

for (const which of ["source", "target"]) {
  const drop = $(`drop-${which}`), input = $(`file-${which}`);
  const take = (file) => { if (file) setImage(which, file, file.name).catch(report); };
  input.addEventListener("change", () => take(input.files[0]));
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); take(e.dataTransfer.files[0]); });
}

// Paste a picture from the clipboard: it becomes the picture to repaint (or the source, if there is none yet).
window.addEventListener("paste", (e) => {
  const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
  if (!file) return;
  e.preventDefault();
  setImage(state.source ? "target" : "source", file, file.name || "pasted").catch(report);
});

document.querySelectorAll("[data-scene]").forEach((b) =>
  b.addEventListener("click", () => scene(b.dataset.scene).then((blob) => setImage(b.dataset.for, blob, b.dataset.scene, b.dataset.scene)).catch(report)));

let kTimer;
for (const [id, unit] of [["k", ""], ["vivid", "%"]]) $(id).addEventListener("input", () => {
  $(`${id}-out`).textContent = $(id).value + unit;
  if (id === "k") $("auto-k").checked = false;
  clearTimeout(kTimer);
  kTimer = setTimeout(() => updatePalette().catch(report), 120);
});
$("auto-k").addEventListener("change", () => updatePalette().catch(report));

for (const mode of ["transfer", "posterise"]) {
  $(`mode-${mode}`).addEventListener("click", () => {
    state.mode = mode;
    $("mode-transfer").setAttribute("aria-pressed", mode === "transfer");
    $("mode-posterise").setAttribute("aria-pressed", mode === "posterise");
    $("transfer-options").hidden = mode !== "transfer";
    if (mode === "posterise") { $("region").value = "all"; renderPick(); }
    repaint().catch(report);
  });
}
$("smooth").addEventListener("change", () => repaint().catch(report));
$("match").addEventListener("change", () => repaint().catch(report));
$("region").addEventListener("change", () => { renderPick(); repaint().catch(report); });
for (const [id, unit] of [["strength", "%"], ["lightness", "%"], ["tolerance", ""]]) $(id).addEventListener("input", () => {
  $(`${id}-out`).textContent = `${$(id).value}${unit}`;
  scheduleRepaint();
});
$("compare").addEventListener("click", pickAt);

$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fmt]");
  if (b) { state.fmt = b.dataset.fmt; renderCode(); }
});
$("swatches").addEventListener("click", (e) => {
  const hex = e.target.closest("[data-hex]");
  if (hex) { copy(hex.dataset.hex, hex.dataset.hex); return; }
  const lock = e.target.closest("[data-lock]");
  if (lock) {
    const i = +lock.dataset.lock;
    state.locked[i] = !state.locked[i];
    renderPalette();
  }
});
$("swatches").addEventListener("input", (e) => {
  const edit = e.target.closest("[data-edit]");
  if (!edit) return;
  const i = +edit.dataset.edit;
  state.pal.colours[i] = fromHex(edit.value);
  state.locked[i] = true;
  // Update this swatch in place while the picker is open; the full re-render happens on "change".
  edit.previousElementSibling.style.background = edit.value;
  scheduleRepaint();
});
$("swatches").addEventListener("change", (e) => { if (e.target.closest("[data-edit]")) renderPalette(); });
$("unlock-all").addEventListener("click", () => { state.locked = []; updatePalette().catch(report); });

$("contrast").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fg]");
  if (b) { state.fixCell = [+b.dataset.fg, +b.dataset.bg]; renderFix(); }
});
$("fix").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fix]");
  if (b) { setColour(+b.dataset.fix, b.dataset.rgb.split(",").map(Number)); toast(`Replaced with ${toHex(state.pal.colours[+b.dataset.fix])}`); }
});
$("harmony-base").addEventListener("change", renderHarmony);
$("harmony").addEventListener("click", (e) => {
  const b = e.target.closest("[data-harmony]");
  if (!b) return;
  const cols = harmonies(state.pal.colours[+$("harmony-base").value || 0])[b.dataset.harmony];
  state.pal = { colours: cols, shares: cols.map(() => 1 / cols.length) };
  state.locked = cols.map(() => true);
  $("auto-k").checked = false;
  $("k").value = cols.length; $("k-out").textContent = `${cols.length}`;
  $("k-note").textContent = `Using the ${b.dataset.harmony} harmony. Unlock all to go back to the picture's colours.`;
  renderPalette();
  repaint().catch(report);
});

$("copy").addEventListener("click", () => state.pal && state.fmt !== "ase" && copy($("code").textContent, FORMATS.find((f) => f[0] === state.fmt)[1]));
$("download-code").addEventListener("click", () => {
  if (!state.pal) return;
  const blob = state.fmt === "ase"
    ? new Blob([toAse(state.pal.colours, state.sourceName)], { type: "application/octet-stream" })
    : new Blob([$("code").textContent], { type: "text/plain" });
  download(blob, `${state.sourceName}.${EXT[state.fmt]}`);
});
$("download-image").addEventListener("click", () =>
  $("after").toBlob((b) => download(b, `${state.mode === "transfer" ? "repainted" : "posterised"}.png`), "image/png"));
$("download-large").addEventListener("click", () => downloadLarge().catch(report));
$("cut").addEventListener("input", () => $("compare").style.setProperty("--cut", `${$("cut").value}%`));

// Offline: a service worker keeps the page, its code and the demo scenes.
if ("serviceWorker" in navigator && location.protocol !== "file:") {
  navigator.serviceWorker.register("sw.js").then(() => { $("offline").textContent = "Ready to work offline."; }).catch(() => {});
}

// Start with something to look at.
renderCode();
Promise.all([
  scene("sunset").then((b) => setImage("source", b, "sunset", "sunset")),
  scene("forest").then((b) => setImage("target", b, "forest", "forest")),
]).catch(report);
