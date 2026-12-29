import { exportPalette, toHex } from "./palette.js";

const SOURCE_SIDE = 512;    // the palette samples 6,000 pixels, so a small copy is plenty
const TARGET_SIDE = 1600;   // repaint size in the browser
const FORMATS = [["css", "CSS"], ["tailwind", "Tailwind"], ["scss", "SCSS"], ["json", "JSON"], ["hex", "Hex"], ["gpl", "GIMP"]];
const EXT = { css: "css", tailwind: "json", scss: "scss", json: "json", hex: "txt", gpl: "gpl" };

const $ = (id) => document.getElementById(id);
const state = { source: null, target: null, pal: null, mode: "transfer", fmt: "css", sourceName: "palette" };

// ---------- worker ----------
const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
let nextId = 0;
const pending = new Map();
worker.onmessage = ({ data }) => {
  const p = pending.get(data.id);
  pending.delete(data.id);
  if (data.error) p.reject(new Error(data.error)); else p.resolve(data.result);
};
function run(job, rgb) {
  const id = ++nextId, copy = rgb.slice();
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, job, rgb: copy.buffer }, [copy.buffer]);
  });
}

// ---------- images ----------
function toPixels(img, maxSide) {
  const s = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
  const w = Math.max(1, Math.round(img.naturalWidth * s)), h = Math.max(1, Math.round(img.naturalHeight * s));
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, 0, 0, w, h);
  const data = ctx.getImageData(0, 0, w, h).data, rgb = new Float64Array(w * h * 3), alpha = new Float64Array(w * h);
  let transparent = false;
  for (let i = 0, j = 0, p = 0; i < data.length; i += 4, j += 3, p++) {
    rgb[j] = data[i] / 255; rgb[j + 1] = data[i + 1] / 255; rgb[j + 2] = data[i + 2] / 255;
    alpha[p] = data[i + 3] / 255;
    if (data[i + 3] < 255) transparent = true;
  }
  return { rgb, w, h, alpha: transparent ? alpha : null };
}

function draw(canvas, rgb, w, h, alpha = null) {
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d"), im = ctx.createImageData(w, h);
  for (let i = 0, j = 0, p = 0; j < rgb.length; i += 4, j += 3, p++) {
    im.data[i] = Math.round(rgb[j] * 255); im.data[i + 1] = Math.round(rgb[j + 1] * 255);
    im.data[i + 2] = Math.round(rgb[j + 2] * 255); im.data[i + 3] = alpha ? Math.round(alpha[p] * 255) : 255;
  }
  ctx.putImageData(im, 0, 0);
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("That file couldn't be read as a picture."));
    img.src = url;
  });
}

async function setImage(which, url, name, scene = null) {
  let img;
  try { img = await loadImage(url); } finally { if (url.startsWith("blob:")) URL.revokeObjectURL(url); }
  document.querySelectorAll(`[data-for="${which}"]`).forEach((b) => b.setAttribute("aria-pressed", b.dataset.scene === scene));
  const drop = $(`drop-${which}`);
  drop.querySelector("canvas")?.remove();
  const shown = document.createElement("canvas");
  shown.width = img.naturalWidth; shown.height = img.naturalHeight;
  shown.getContext("2d").drawImage(img, 0, 0);
  shown.setAttribute("role", "img");
  shown.setAttribute("aria-label", which === "source" ? "Picture the colours come from" : "Picture to repaint");
  drop.prepend(shown);
  drop.classList.add("has-image");
  if (which === "source") {
    state.source = toPixels(img, SOURCE_SIDE);
    state.sourceName = slug(name);
    await updatePalette();
  } else {
    state.target = toPixels(img, TARGET_SIDE);
    draw($("before"), state.target.rgb, state.target.w, state.target.h, state.target.alpha);
    await repaint();
  }
}

const slug = (name) => (name || "palette").replace(/\.[^.]+$/, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "palette";

// ---------- palette ----------
async function updatePalette() {
  if (!state.source) return;
  state.pal = await run({ kind: "palette", k: +$("k").value, alpha: state.source.alpha }, state.source.rgb);
  const asked = +$("k").value, got = state.pal.colours.length;
  $("k-note").textContent = got < asked ? `This picture has only ${got} distinct colour${got === 1 ? "" : "s"}.` : "";
  renderPalette();
  await repaint();
}

function renderPalette() {
  const { colours, shares } = state.pal;
  const hexes = colours.map(toHex);
  $("strip").innerHTML = hexes.map((h, i) => `<span style="background:${h};flex:${shares[i]}" title="${h}"></span>`).join("");
  $("swatches").innerHTML = hexes.map((h, i) =>
    `<button class="swatch" data-hex="${h}" aria-label="Copy ${h}"><i style="background:${h}"></i><span><b>${h}</b><small>${(shares[i] * 100).toFixed(1)}%</small></span></button>`).join("");
  const brand = $("brand");
  brand.innerHTML = hexes.slice(0, 4).map((h) => `<span style="background:${h}"></span>`).join("");
  renderCode();
}

function renderCode() {
  $("tabs").innerHTML = FORMATS.map(([f, label]) =>
    `<button role="tab" data-fmt="${f}" aria-selected="${f === state.fmt}" aria-pressed="${f === state.fmt}">${label}</button>`).join("");
  $("code").textContent = state.pal ? exportPalette(state.pal.colours, state.pal.shares, state.fmt, state.sourceName) : "";
}

// ---------- repaint ----------
let repaintToken = 0;
async function repaint() {
  if (!state.pal || !state.target) return;
  const token = ++repaintToken, t0 = performance.now();
  const { rgb, w, h, alpha } = state.target;
  $("status").textContent = "Repainting…";
  const job = { kind: state.mode, h, w, colours: state.pal.colours, smooth: $("smooth").checked, alpha,
                strength: +$("strength").value / 100 };
  const out = new Float64Array(await run(job, rgb));
  if (token !== repaintToken) return;   // a newer request has started
  draw($("after"), out, w, h, alpha);
  $("compare").classList.add("ready");
  $("download-image").disabled = false;
  $("status").textContent = `${w} × ${h} px in ${((performance.now() - t0) / 1000).toFixed(1)} s`;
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
  const take = (file) => { if (file) setImage(which, URL.createObjectURL(file), file.name).catch(report); };
  input.addEventListener("change", () => take(input.files[0]));
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); take(e.dataTransfer.files[0]); });
}

document.querySelectorAll("[data-scene]").forEach((b) =>
  b.addEventListener("click", () => setImage(b.dataset.for, `scenes/${b.dataset.scene}.jpg`, b.dataset.scene, b.dataset.scene).catch(report)));

let kTimer;
$("k").addEventListener("input", () => {
  $("k-out").textContent = $("k").value;
  clearTimeout(kTimer);
  kTimer = setTimeout(() => updatePalette().catch(report), 120);
});

for (const mode of ["transfer", "posterise"]) {
  $(`mode-${mode}`).addEventListener("click", () => {
    state.mode = mode;
    $("mode-transfer").setAttribute("aria-pressed", mode === "transfer");
    $("mode-posterise").setAttribute("aria-pressed", mode === "posterise");
    $("transfer-options").hidden = mode !== "transfer";
    repaint().catch(report);
  });
}
$("smooth").addEventListener("change", () => repaint().catch(report));
let strengthTimer;
$("strength").addEventListener("input", () => {
  $("strength-out").textContent = `${$("strength").value}%`;
  clearTimeout(strengthTimer);
  strengthTimer = setTimeout(() => repaint().catch(report), 120);
});

$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fmt]");
  if (b) { state.fmt = b.dataset.fmt; renderCode(); }
});
$("swatches").addEventListener("click", (e) => {
  const b = e.target.closest("[data-hex]");
  if (b) copy(b.dataset.hex, b.dataset.hex);
});
$("copy").addEventListener("click", () => state.pal && copy($("code").textContent, FORMATS.find((f) => f[0] === state.fmt)[1]));
$("download-code").addEventListener("click", () => state.pal &&
  download(new Blob([$("code").textContent], { type: "text/plain" }), `${state.sourceName}.${EXT[state.fmt]}`));
$("download-image").addEventListener("click", () =>
  $("after").toBlob((b) => download(b, `${state.mode === "transfer" ? "repainted" : "posterised"}.png`), "image/png"));
$("cut").addEventListener("input", () => $("compare").style.setProperty("--cut", `${$("cut").value}%`));

// Start with something to look at.
renderCode();
Promise.all([setImage("source", "scenes/sunset.jpg", "sunset", "sunset"), setImage("target", "scenes/forest.jpg", "forest", "forest")]).catch(report);
