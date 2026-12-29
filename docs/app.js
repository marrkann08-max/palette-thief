import { exportPalette, toHex } from "./palette.js";

const SOURCE_SIDE = 512;    // the palette samples 6,000 pixels, so a small copy is plenty
const TARGET_SIDE = 1600;   // repaint size in the browser
const PREVIEW_SIDE = 1200;  // the source picture is only shown, so this is plenty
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
    await updatePalette();
  } else {
    state.target = { rgba, w, h };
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

// ---------- palette ----------
async function updatePalette() {
  if (!state.source) return;
  state.pal = await run({ kind: "palette", k: +$("k").value, vivid: +$("vivid").value / 100 }, state.source.rgba);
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
  const { rgba, w, h } = state.target;
  $("status").textContent = "Repainting…";
  const job = { kind: state.mode, h, w, colours: state.pal.colours, shares: state.pal.shares, smooth: $("smooth").checked,
                strength: +$("strength").value / 100, lightness: +$("lightness").value / 100, match: $("match").value };
  const out = new Uint8ClampedArray(await run(job, rgba));
  if (token !== repaintToken) return;   // a newer request has started
  draw($("after"), out, w, h);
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
  const take = (file) => { if (file) setImage(which, file, file.name).catch(report); };
  input.addEventListener("change", () => take(input.files[0]));
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); take(e.dataTransfer.files[0]); });
}

document.querySelectorAll("[data-scene]").forEach((b) =>
  b.addEventListener("click", () => scene(b.dataset.scene).then((blob) => setImage(b.dataset.for, blob, b.dataset.scene, b.dataset.scene)).catch(report)));

let kTimer;
for (const [id, unit] of [["k", ""], ["vivid", "%"]]) $(id).addEventListener("input", () => {
  $(`${id}-out`).textContent = $(id).value + unit;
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
let sliderTimer;
$("match").addEventListener("change", () => repaint().catch(report));
for (const id of ["strength", "lightness"]) $(id).addEventListener("input", () => {
  $(`${id}-out`).textContent = `${$(id).value}%`;
  clearTimeout(sliderTimer);
  sliderTimer = setTimeout(() => repaint().catch(report), 120);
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
Promise.all([
  scene("sunset").then((b) => setImage("source", b, "sunset", "sunset")),
  scene("forest").then((b) => setImage("target", b, "forest", "forest")),
]).catch(report);
