import { AA, AA_LARGE, AAA, bestContrast, contrastRatio, exportPalette, harmonies, readable, round8, toAse, toHex } from "./palette.js";
import { AbortError, Latest, Pool } from "./pool.js";
import { History } from "./history.js";
import { parseImport, settingsToJSON } from "./settings.js";

const SOURCE_SIDE = 512;    // the palette samples 6,000 pixels, so a small copy is plenty
const TARGET_SIDE = 1600;   // preview repaint size in the browser
const PREVIEW_SIDE = 1200;  // the source picture is only shown, so this is plenty
const MAX_EXPORT_SIDE = 16384;
// The most pixels a download is repainted at: about 3 GB of working memory, near what a browser tab can have.
const MAX_EXPORT_PIXELS = 50e6;
const FORMATS = [["css", "CSS"], ["tailwind", "Tailwind"], ["tokens", "Design tokens"], ["scss", "SCSS"], ["json", "JSON"],
  ["hex", "Hex"], ["gpl", "GIMP"], ["ase", "Adobe ASE"]];
const EXT = { css: "css", tailwind: "json", tokens: "tokens.json", scss: "scss", json: "json", hex: "txt", gpl: "gpl", ase: "ase" };

const $ = (id) => document.getElementById(id);
const state = {
  source: null, target: null, targetBlob: null, original: null, pal: null, locked: [], mode: "transfer", fmt: "css",
  sourceName: "palette", pick: null, fixCell: null,
};

// ---------- workers ----------
// Lanes: "source" (decoding the source and finding palettes), "target" (decoding and repainting the preview) and
// "export" (repainting at download size), each with its own worker, so a slow download never holds up the preview.
// A newer request of the same kind supersedes an older one; `latest` makes sure only the newest result is shown.
const pool = new Pool(() => new Worker(new URL("./worker.js", import.meta.url), { type: "module" }));
const latest = new Latest();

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

/** Decode a picture on the page and shrink it to at most maxSide pixels across (when workers can't draw). */
async function decode(blob, maxSide) {
  let bmp;
  try {
    bmp = await createImageBitmap(blob);
  } catch {
    throw new Error("That file couldn't be read as a picture.");
  }
  const original = [bmp.width, bmp.height];
  const s = maxSide / Math.max(bmp.width, bmp.height);
  if (s < 1) {
    const small = await createImageBitmap(bmp, {
      resizeWidth: Math.max(1, Math.round(bmp.width * s)), resizeHeight: Math.max(1, Math.round(bmp.height * s)), resizeQuality: "high",
    });
    bmp.close();
    bmp = small;
  }
  return { bmp, original };
}

/** {rgba, w, h, original: [w, h]} at most maxSide across, plus a preview bitmap at most previewSide across. */
async function loadPicture(lane, key, blob, maxSide, previewSide) {
  if (workerCanDecode) {
    const r = await pool.run(lane, { kind: "load", blob, maxSide, previewSide }, { key });
    return { rgba: new Uint8ClampedArray(r.rgba), w: r.w, h: r.h, preview: r.preview, original: r.original };
  }
  const { bmp, original } = await decode(blob, Math.max(maxSide, previewSide));
  return { ...toPixels(bmp, maxSide), preview: bmp, original };
}

/** Show a picture and use it. `fresh` says whether this is still the newest picture asked for. */
async function setImage(which, blob, name, scene = null, fresh = latest.claim(`image-${which}`)) {
  const side = which === "source" ? SOURCE_SIDE : TARGET_SIDE;
  const pic = await loadPicture(which, `load-${which}`, blob, side, which === "source" ? PREVIEW_SIDE : TARGET_SIDE);
  const img = pic.preview;
  if (!fresh()) { img.close?.(); return; }   // a newer picture was chosen meanwhile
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
  img.close?.();
  const { rgba, w, h } = pic;
  if (which === "source") {
    state.source = { rgba, w, h };
    state.sourceName = slug(name);
    state.locked = [];
    await updatePalette("New picture to take colours from");
  } else {
    state.target = { rgba, w, h };
    state.targetBlob = blob;
    state.original = pic.original;
    state.pick = null;
    renderPick();
    renderSize();
    draw($("before"), state.target.rgba, state.target.w, state.target.h);
    await repaint();
  }
}

async function scene(name) {
  const res = await fetch(`scenes/${name}.jpg`);
  if (!res.ok) throw new Error(`Couldn't load the ${name} scene.`);
  return res.blob();
}

/** Load a demo scene; claims the slot first, so a slower earlier choice can't win. */
function useScene(which, name) {
  const fresh = latest.claim(`image-${which}`);
  return scene(name).then((blob) => (fresh() ? setImage(which, blob, name, name, fresh) : undefined));
}

const slug = (name) => (name || "palette").replace(/\.[^.]+$/, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "palette";
const fromHex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);

// ---------- palette ----------
async function updatePalette(label = "New palette") {
  if (!state.source) return;
  const fresh = latest.claim("palette");
  const auto = $("auto-k").checked;
  const locked = state.pal ? state.pal.colours.filter((_, i) => state.locked[i]) : [];
  const k = auto ? "auto" : +$("k").value;
  const pal = await pool.run("source", { kind: "palette", k, vivid: +$("vivid").value / 100, locked },
    { rgba: state.source.rgba, key: "palette" });
  if (!fresh()) return;
  const lockedHex = new Set(locked.map(toHex));
  state.pal = pal;
  state.locked = pal.colours.map((c) => lockedHex.has(toHex(c)));
  if (auto) { $("k").value = pal.colours.length; $("k-out").textContent = `${pal.colours.length}`; }
  const asked = +$("k").value, got = pal.colours.length;
  $("k-note").textContent = auto ? `Auto: ${got} colours a person would tell apart.`
    : got < asked ? `This picture has only ${got} distinct colour${got === 1 ? "" : "s"}.` : "";
  renderPalette();
  commit(label);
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
      <button class="lock" data-lock="${i}" aria-pressed="${!!state.locked[i]}" aria-label="Lock ${h}" title="${state.locked[i] ? "Locked: kept when the palette changes" : "Lock: keep this colour when the palette changes"}">${state.locked[i] ? "🔒" : "🔓"}</button>
    </div>`).join("");
  $("unlock-all").hidden = !state.locked.some(Boolean);
  $("brand").innerHTML = hexes.slice(0, 4).map((h) => `<span style="background:${h}"></span>`).join("");
  $("save-settings").disabled = false;
  renderCode();
  renderContrast();
  renderHarmonyBase();
}

function renderCode() {
  $("tabs").innerHTML = FORMATS.map(([f, label]) =>
    `<button role="tab" id="tab-${f}" data-fmt="${f}" aria-selected="${f === state.fmt}" aria-controls="code" tabindex="${f === state.fmt ? 0 : -1}">${label}</button>`).join("");
  $("code").setAttribute("aria-labelledby", `tab-${state.fmt}`);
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
  commit(`Change colour ${i + 1} to ${toHex(rgb)}`);
  scheduleRepaint();
}

// ---------- contrast ----------
// Contrast is measured on the colours as exported (rounded to 8 bits), so what the table says is what the hex codes get.
function grade(r) {
  return r >= AAA ? "AAA" : r >= AA ? "AA" : r >= AA_LARGE ? "AA large" : "fails";
}

/** Ratios are shown rounded down, so a ratio just under a threshold never looks as if it reaches it. */
const ratioText = (r, digits = 1) => (Math.floor(r * 10 ** digits) / 10 ** digits).toFixed(digits);

function renderContrast() {
  const cs = state.pal.colours.map(round8), hexes = cs.map(toHex);
  const head = `<tr><td></td>${hexes.map((h) => `<th scope="col"><i style="background:${h}"></i>${h}</th>`).join("")}</tr>`;
  const rows = cs.map((fg, i) => `<tr><th scope="row"><i style="background:${hexes[i]}"></i>${hexes[i]}</th>${cs.map((bg, j) => {
    if (i === j) return `<td class="self"><button disabled style="background:${hexes[j]};color:${hexes[i]}" aria-label="Same colour">Aa</button></td>`;
    const r = contrastRatio(fg, bg), g = grade(r);
    return `<td><button data-fg="${i}" data-bg="${j}" style="background:${hexes[j]};color:${hexes[i]}" aria-label="Aa ${ratioText(r)} ${g}: ${hexes[i]} text on ${hexes[j]}">Aa <small>${ratioText(r)} ${g === "fails" ? "✕" : g}</small></button></td>`;
  }).join("")}</tr>`).join("");
  $("contrast").innerHTML = `<table>${head}${rows}</table>`;
  renderFix();
}

function renderFix() {
  const cell = state.fixCell, cs = state.pal.colours;
  if (!cell || cell[0] >= cs.length || cell[1] >= cs.length) { $("fix").textContent = ""; return; }
  const [i, j] = cell, fg = round8(cs[i]), bg = round8(cs[j]), r = contrastRatio(fg, bg);
  const parts = [`<span class="sample" style="background:${toHex(bg)};color:${toHex(fg)}">${toHex(fg)} on ${toHex(bg)}</span> ${ratioText(r, 2)}:1, ${grade(r)}.`];
  const most = bestContrast(bg);
  for (const [label, target] of [["AA", AA], ["AAA", AAA]]) {
    if (r >= target) continue;
    const fixed = round8(readable(fg, bg, target)), got = contrastRatio(fixed, bg);
    if (got >= target) {
      parts.push(`<button data-fix="${i}" data-rgb="${fixed.join(",")}">Use ${toHex(fixed)} for ${label} (${ratioText(got, 2)}:1)</button>`);
      continue;
    }
    // No colour gets there on this background: say so, and offer the most readable one without claiming it passes.
    parts.push(`<span class="impossible">No colour reaches ${target}:1 (${label}) on ${toHex(bg)}; the most any can is ${ratioText(most, 2)}:1.</span>`);
    if (got > r) parts.push(`<button data-fix="${i}" data-rgb="${fixed.join(",")}">Use ${toHex(fixed)}, the most readable (${ratioText(got, 2)}:1)</button>`);
    break;   // a higher target is impossible too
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

// ---------- progress ----------
// The preview repaint and the download each report progress; the download's is shown while it runs.
const jobs = new Map();   // "repaint" | "export" -> { what, stage, value }
let progressTimer = null;

function startJob(kind, what) {
  jobs.set(kind, { what, stage: "Starting", value: 0 });
  clearTimeout(progressTimer);
  // Quick repaints don't flash a progress bar.
  progressTimer = setTimeout(renderProgress, kind === "export" ? 0 : 250);
  $("retry").hidden = true;
  return (p) => {
    const j = jobs.get(kind);
    if (!j) return;
    j.stage = p.stage; j.value = p.value;
    if (kind === "export" || !$("progress").hidden) renderProgress();
  };
}

function endJob(kind) {
  jobs.delete(kind);
  if (!jobs.size) clearTimeout(progressTimer);
  renderProgress();
}

let announced = "";
function renderProgress() {
  const j = jobs.get("export") || jobs.get("repaint");
  $("progress").hidden = !j;
  if (!j) { if (announced) $("progress-text").textContent = ""; announced = ""; return; }
  $("progress-bar").value = j.value;
  $("progress-bar").setAttribute("aria-valuetext", `${j.what}: ${j.stage}, ${Math.round(j.value * 100)}%`);
  const text = `${j.what}: ${j.stage}…`;
  if (text !== announced) { $("progress-text").textContent = text; announced = text; }   // announce stages, not every tick
}

function cancel() {
  pool.supersede("repaint", "Cancelled.");
  pool.supersede("export", "Cancelled.");
}

// ---------- repaint ----------
let repaintTimer;
function scheduleRepaint() {
  clearTimeout(repaintTimer);
  repaintTimer = setTimeout(() => repaint().catch(report), 120);
}

function repaintOptions() {
  return {
    kind: state.mode, colours: state.pal.colours, shares: state.pal.shares, smooth: $("smooth").checked,
    strength: +$("strength").value / 100, lightness: +$("lightness").value / 100, match: $("match").value,
    pick: $("region").value === "pick" ? state.pick : null, tolerance: +$("tolerance").value,
  };
}

async function repaint() {
  if (!state.pal || !state.target) return;
  const fresh = latest.claim("repaint");
  if ($("region").value === "pick" && !state.pick) {
    pool.supersede("repaint");
    endJob("repaint");
    draw($("after"), state.target.rgba.slice(), state.target.w, state.target.h);
    $("compare").classList.add("ready");
    $("status").textContent = "Click the picture to pick a colour.";
    return;
  }
  const t0 = performance.now();
  const { rgba, w, h } = state.target;
  $("status").textContent = "Repainting…";
  const onProgress = startJob("repaint", "Repainting the preview");
  let result;
  try {
    result = await pool.run("target", { ...repaintOptions(), w, h }, { rgba, key: "repaint", onProgress });
  } finally {
    if (fresh()) endJob("repaint");
  }
  if (!fresh()) return;   // a newer request has started
  draw($("after"), new Uint8ClampedArray(result), w, h);
  $("compare").classList.add("ready");
  $("download-image").disabled = false;
  $("status").textContent = `${w} × ${h} px in ${((performance.now() - t0) / 1000).toFixed(1)} s`;
}

// ---------- download size ----------
// The longest side the download is repainted at, or null for the preview. Original and custom sizes are held to
// the same caps (MAX_EXPORT_SIDE across, MAX_EXPORT_PIXELS in all), so a huge photo can't exhaust the tab.
function exportSide() {
  const size = $("out-size").value;
  if (size === "preview" || !state.original) return null;
  let side;
  if (size === "original") side = Math.max(...state.original);
  else {
    const v = Math.round(+$("out-side").value);
    if (!(Number.isFinite(v) && v > 0)) return null;
    side = Math.max(16, v);
  }
  return capSide(state.original, side);
}

function capSide([w, h], side) {
  side = Math.min(side, MAX_EXPORT_SIDE);
  const [dw, dh] = fitTo([w, h], side);
  if (dw * dh > MAX_EXPORT_PIXELS) side = Math.floor(side * Math.sqrt(MAX_EXPORT_PIXELS / (dw * dh)));
  while (side > 16 && fitTo([w, h], side).reduce((a, b) => a * b) > MAX_EXPORT_PIXELS) side--;   // rounding
  return side;
}

const fitTo = ([w, h], side) => {
  const s = Math.min(1, side / Math.max(w, h));
  return [Math.max(1, Math.round(w * s)), Math.max(1, Math.round(h * s))];
};

function renderSize() {
  $("out-side-row").hidden = $("out-size").value !== "custom";
  if (!state.target || !state.original) { $("size-note").textContent = ""; return; }
  const [ow, oh] = state.original, { w, h } = state.target;
  const opts = $("out-size").options;
  opts[0].textContent = `Preview size (${w} × ${h})`;
  opts[1].textContent = `Original size (${ow} × ${oh})`;
  const side = exportSide();
  const [dw, dh] = side ? fitTo(state.original, side) : [w, h];
  const mp = (dw * dh) / 1e6;
  const asked = $("out-size").value === "original" ? Math.max(ow, oh) : Math.round(+$("out-side").value);
  const capped = side && side < Math.min(asked, Math.max(ow, oh));
  $("size-note").textContent = `The preview is ${w} × ${h} px${w === ow && h === oh ? ", the original's full size" : `; the original is ${ow} × ${oh} px`}. `
    + (side ? `The download is repainted from the original at ${dw} × ${dh} px`
      + (capped ? ` (the most a browser tab can safely repaint: ${MAX_EXPORT_PIXELS / 1e6} megapixels, ${MAX_EXPORT_SIDE} px across)` : "")
      + `${mp > 24 ? ` (${mp.toFixed(0)} megapixels: this can take a while and a lot of memory)` : ""}.`
      : "The download is the preview.");
}

async function downloadImage() {
  if (!state.pal || !state.target) return;
  const name = (w, h) => `${state.mode === "transfer" ? "repainted" : "posterised"}-${w}x${h}.png`;
  const side = exportSide();
  if (!side) {
    const c = $("after");
    c.toBlob((b) => (b ? saveImage(b, name(c.width, c.height)) : report(new Error("The browser couldn't save the picture."))), "image/png");
    return;
  }
  const t0 = performance.now(), fresh = latest.claim("export");
  $("download-image").disabled = true;
  const onProgress = startJob("export", "Repainting the download");
  try {
    let out;
    if (workerCanDecode) {
      out = await pool.run("export", { ...repaintOptions(), kind: "export", paint: state.mode, blob: state.targetBlob, maxSide: side },
        { key: "export", onProgress });
    } else {
      onProgress({ stage: "Decoding the original", value: 0.02 });
      const pic = await loadPicture("export", "export", state.targetBlob, side, 16);
      pic.preview.close?.();
      const rgba = await pool.run("export", { ...repaintOptions(), w: pic.w, h: pic.h }, { rgba: pic.rgba, key: "export", onProgress });
      out = { rgba, w: pic.w, h: pic.h };
    }
    if (!fresh()) return;
    onProgress({ stage: "Saving the PNG", value: 0.97 });
    const c = document.createElement("canvas");
    draw(c, new Uint8ClampedArray(out.rgba), out.w, out.h);
    const blob = await new Promise((resolve) => c.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("The browser couldn't save a picture this large. Choose a smaller size.");
    saveImage(blob, name(out.w, out.h));
    $("status").textContent = `Saved ${out.w} × ${out.h} px in ${((performance.now() - t0) / 1000).toFixed(1)} s`;
  } finally {
    if (fresh()) endJob("export");
    $("download-image").disabled = false;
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
  commit(`Pick ${toHex(state.pick)} to recolour`);
  repaint().catch(report);
}

// ---------- before/after slider ----------
function setCut(v) {
  v = Math.min(100, Math.max(0, Math.round(v)));
  const handle = $("cut");
  $("compare").style.setProperty("--cut", `${v}%`);
  handle.setAttribute("aria-valuenow", v);
  handle.setAttribute("aria-valuetext", `Divider at ${v}%: before on the left, after on the right`);
}

$("cut").addEventListener("keydown", (e) => {
  const now = +$("cut").getAttribute("aria-valuenow"), big = e.shiftKey ? 10 : 1;
  const to = { ArrowLeft: now - big, ArrowDown: now - big, ArrowRight: now + big, ArrowUp: now + big,
    PageDown: now - 10, PageUp: now + 10, Home: 0, End: 100 }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  setCut(to);
});

{
  let dragging = null;
  const at = (e) => {
    const box = $("compare").getBoundingClientRect();
    return ((e.clientX - box.left) / box.width) * 100;
  };
  $("compare").addEventListener("pointerdown", (e) => {
    if ($("region").value === "pick" || !$("compare").classList.contains("ready") || e.button !== 0) return;
    dragging = e.pointerId;
    $("compare").setPointerCapture?.(e.pointerId);
    setCut(at(e));
    e.preventDefault();
    $("cut").focus({ preventScroll: true });
  });
  $("compare").addEventListener("pointermove", (e) => { if (dragging === e.pointerId) setCut(at(e)); });
  const stop = (e) => { if (dragging === e.pointerId) dragging = null; };
  $("compare").addEventListener("pointerup", stop);
  $("compare").addEventListener("pointercancel", stop);
}

// ---------- undo and redo ----------
const history = new History();
let restoring = false;

function snapshot(label) {
  return {
    label, pal: state.pal && { colours: state.pal.colours, shares: state.pal.shares }, locked: state.locked.map(Boolean),
    k: +$("k").value, auto: $("auto-k").checked, vivid: +$("vivid").value, mode: state.mode,
    strength: +$("strength").value, lightness: +$("lightness").value, match: $("match").value, smooth: $("smooth").checked,
    region: $("region").value, tolerance: +$("tolerance").value, pick: state.pick,
  };
}

/** Record the current palette and settings as a step that can be undone. */
function commit(label) {
  if (restoring || !state.pal) return;
  history.push(snapshot(label));
  renderHistory();
}

function renderHistory() {
  $("undo").disabled = !history.canUndo;
  $("redo").disabled = !history.canRedo;
  $("undo").title = history.canUndo ? `Undo: ${history.undoLabel} (Ctrl+Z or ⌘Z)` : "Undo (Ctrl+Z or ⌘Z)";
  $("redo").title = history.canRedo ? `Redo: ${history.redoLabel} (Ctrl+Shift+Z or ⌘⇧Z)` : "Redo (Ctrl+Shift+Z or ⌘⇧Z)";
}

const OUT = { k: "", vivid: "%", strength: "%", lightness: "%", tolerance: "" };

function setMode(mode) {
  state.mode = mode;
  $("mode-transfer").setAttribute("aria-pressed", mode === "transfer");
  $("mode-posterise").setAttribute("aria-pressed", mode === "posterise");
  $("transfer-options").hidden = mode !== "transfer";
  if (mode === "posterise") { $("region").value = "all"; renderPick(); }
}

/** Put settings (from history or a settings file) back into the controls and the palette. */
function applySettings(s) {
  for (const id of Object.keys(OUT)) if (s[id] !== undefined) { $(id).value = s[id]; $(`${id}-out`).textContent = `${s[id]}${OUT[id]}`; }
  if (s.auto !== undefined) $("auto-k").checked = s.auto;
  if (s.match !== undefined) $("match").value = s.match;
  if (s.smooth !== undefined) $("smooth").checked = s.smooth;
  if (s.mode !== undefined) setMode(s.mode);
  if (s.region !== undefined) $("region").value = state.mode === "posterise" ? "all" : s.region;
  if (s.pick !== undefined) state.pick = s.pick;
  if (s.pal) {
    // Any palette still being worked out is now out of date.
    latest.claim("palette");
    pool.supersede("palette");
    state.pal = { colours: s.pal.colours.map((c) => c.slice()), shares: s.pal.shares.slice() };
    state.locked = (s.locked || []).slice();
    $("k-note").textContent = "";
    renderPalette();
  }
  renderPick();
}

function step(dir) {
  const label = dir < 0 ? history.undoLabel : history.redoLabel;
  const s = dir < 0 ? history.undo() : history.redo();
  if (!s) return;
  restoring = true;
  try { applySettings(s); } finally { restoring = false; }
  renderHistory();
  $("history-note").textContent = `${dir < 0 ? "Undone" : "Redone"}: ${label}`;
  repaint().catch(report);
}

// ---------- saving and loading settings ----------
function saveSettings() {
  if (!state.pal) return;
  const json = settingsToJSON({ ...state.pal, locked: state.locked }, snapshot());
  download(new Blob([JSON.stringify(json, null, 2) + "\n"], { type: "application/json" }), `${state.sourceName}-settings.json`);
}

async function loadSettings(file) {
  if (file.size > 2e6) throw new Error("That file is too large to be settings or a palette.");
  const got = parseImport(await file.text(), file.name);
  if (got.kind === "settings") {
    applySettings({ ...got.options, pal: got.palette, locked: got.palette.locked });
    commit(`Load settings from ${file.name}`);
    $("history-note").textContent = `Loaded settings from ${file.name}.`;
  } else {
    const n = got.palette.colours.length;
    applySettings({ pal: got.palette, locked: got.palette.colours.map(() => true), auto: false, k: Math.min(12, Math.max(2, n)) });
    $("k-note").textContent = `Using ${n} colour${n === 1 ? "" : "s"} from ${file.name}. Unlock all to go back to the picture's colours.`;
    commit(`Load palette from ${file.name}`);
    $("history-note").textContent = `Loaded ${n} colours from ${file.name}.`;
  }
  await repaint();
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

// The link is put in the page before it is clicked (Firefox for Android ignores a detached one), and its file is kept
// for a minute: Safari on iPhone first asks whether to download, and a file gone by the time the person answers saves
// nothing.
function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.hidden = true;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
}

// A repainted picture also stays on offer as a link to tap, and as Share where the browser can share files (on a
// phone, the way to Photos). A phone browser lets a page start a download only just after a tap, and a download that
// waits seconds for its repaint can be refused without a word; tapping the link is a fresh tap.
let offered = null;

// The browsers built into Instagram, Facebook, TikTok, Snapchat and the like open links inside their apps and download
// no files at all. There the page says so, and offers the picture to press and hold instead.
const IN_APP = /\b(Instagram|FBAN|FBAV|FB_IAB|FBIOS|musical_ly|TikTok|Snapchat|LinkedInApp|Line\/|MicroMessenger|Pinterest)\b/i;
const inAppBrowser = IN_APP.test(navigator.userAgent || "");
if (inAppBrowser) {
  const app = (navigator.userAgent.match(IN_APP)?.[1] || "").replace(/^FB.*/i, "Facebook").replace(/musical_ly/i, "TikTok");
  $("in-app").textContent = `You're in ${/^(Instagram|Facebook|TikTok|Snapchat|Pinterest)$/i.test(app) ? `${app}'s` : "an app's"} built-in browser, `
    + "which can't download files. To save pictures, open this page in your browser (the ⋯ or share menu, then Open in "
    + "browser), or press and hold a repainted picture.";
  $("in-app").hidden = false;
}

function offer(blob, name) {
  if (offered) URL.revokeObjectURL(offered.url);
  offered = { url: URL.createObjectURL(blob), file: new File([blob], name, { type: blob.type }) };
  const link = $("save-link");
  link.href = offered.url;
  link.download = name;
  link.textContent = `Save ${name}`;
  link.hidden = inAppBrowser;   // there a download link can open the picture in place of the page
  $("share-image").hidden = !navigator.canShare?.({ files: [offered.file] });
  if (inAppBrowser) {
    $("hold-image").src = offered.url;
    $("hold-to-save").hidden = false;
  }
}

async function share() {
  if (!offered) return;
  try {
    await navigator.share({ files: [offered.file], title: offered.file.name });
  } catch (err) {
    if (err?.name !== "AbortError") toast("Sharing failed: use Save instead");   // AbortError: the person closed the sheet
  }
}

function saveImage(blob, name) {
  offer(blob, name);
  if (!inAppBrowser) download(blob, name);
}

function report(err) {
  if (err instanceof AbortError || err?.name === "AbortError") {
    // Superseded requests are routine; a cancel by the user is worth saying.
    if (err.message === "Cancelled.") { $("status").textContent = "Cancelled."; $("retry").hidden = !(state.target && state.pal); }
    return;
  }
  $("status").textContent = err.message;
  $("retry").hidden = !(state.target && state.pal);
  toast(err.message);
}

for (const which of ["source", "target"]) {
  const drop = $(`drop-${which}`), input = $(`file-${which}`);
  const take = (file) => { if (file) setImage(which, file, file.name).catch(report); };
  input.addEventListener("change", () => { take(input.files[0]); input.value = ""; });
  drop.addEventListener("click", () => input.click());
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
  b.addEventListener("click", () => useScene(b.dataset.for, b.dataset.scene).catch(report)));

let kTimer;
for (const [id, unit] of [["k", ""], ["vivid", "%"]]) $(id).addEventListener("input", () => {
  $(`${id}-out`).textContent = $(id).value + unit;
  if (id === "k") $("auto-k").checked = false;
  clearTimeout(kTimer);
  kTimer = setTimeout(() => updatePalette(id === "k" ? `${$("k").value} colours` : `Vivid ${$("vivid").value}%`).catch(report), 120);
});
$("auto-k").addEventListener("change", () => updatePalette($("auto-k").checked ? "Automatic number of colours" : "Fixed number of colours").catch(report));

for (const mode of ["transfer", "posterise"]) {
  $(`mode-${mode}`).addEventListener("click", () => {
    setMode(mode);
    commit(mode === "transfer" ? "Transfer mode" : "Posterise mode");
    repaint().catch(report);
  });
}
const LABELS = { strength: "Strength", lightness: "Lightness", tolerance: "Tolerance" };
$("smooth").addEventListener("change", () => { commit(`Smooth grain ${$("smooth").checked ? "on" : "off"}`); repaint().catch(report); });
$("match").addEventListener("change", () => { commit(`Matching: ${$("match").selectedOptions[0].text}`); repaint().catch(report); });
$("region").addEventListener("change", () => { renderPick(); commit(`Recolour: ${$("region").selectedOptions[0].text}`); repaint().catch(report); });
for (const [id, unit] of [["strength", "%"], ["lightness", "%"], ["tolerance", ""]]) {
  $(id).addEventListener("input", () => {
    $(`${id}-out`).textContent = `${$(id).value}${unit}`;
    scheduleRepaint();
  });
  $(id).addEventListener("change", () => commit(`${LABELS[id]} ${$(id).value}${unit}`));
}
$("compare").addEventListener("click", pickAt);

$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fmt]");
  if (b) { state.fmt = b.dataset.fmt; renderCode(); $(`tab-${state.fmt}`).focus(); }
});
$("tabs").addEventListener("keydown", (e) => {
  const i = FORMATS.findIndex(([f]) => f === state.fmt);
  const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: FORMATS.length - 1 }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  state.fmt = FORMATS[(to + FORMATS.length) % FORMATS.length][0];
  renderCode();
  $(`tab-${state.fmt}`).focus();
});
$("swatches").addEventListener("click", (e) => {
  const hex = e.target.closest("[data-hex]");
  if (hex) { copy(hex.dataset.hex, hex.dataset.hex); return; }
  const lock = e.target.closest("[data-lock]");
  if (lock) {
    const i = +lock.dataset.lock;
    state.locked[i] = !state.locked[i];
    renderPalette();
    commit(`${state.locked[i] ? "Lock" : "Unlock"} colour ${i + 1}`);
    $("swatches").querySelector(`[data-lock="${i}"]`)?.focus();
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
$("swatches").addEventListener("change", (e) => {
  const edit = e.target.closest("[data-edit]");
  if (!edit) return;
  renderPalette();
  commit(`Edit colour ${+edit.dataset.edit + 1} to ${edit.value}`);
});
$("unlock-all").addEventListener("click", () => { state.locked = []; updatePalette("Unlock all").catch(report); });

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
  latest.claim("palette");
  pool.supersede("palette");
  state.pal = { colours: cols, shares: cols.map(() => 1 / cols.length) };
  state.locked = cols.map(() => true);
  $("auto-k").checked = false;
  $("k").value = cols.length; $("k-out").textContent = `${cols.length}`;
  $("k-note").textContent = `Using the ${b.dataset.harmony} harmony. Unlock all to go back to the picture's colours.`;
  renderPalette();
  commit(`Use the ${b.dataset.harmony} harmony`);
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
$("download-image").addEventListener("click", () => downloadImage().catch(report));
$("share-image").addEventListener("click", () => share());
$("out-size").addEventListener("change", renderSize);
$("out-side").addEventListener("input", renderSize);
$("cancel").addEventListener("click", cancel);
$("retry").addEventListener("click", () => { $("retry").hidden = true; repaint().catch(report); });

$("undo").addEventListener("click", () => step(-1));
$("redo").addEventListener("click", () => step(1));
window.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
  const key = e.key.toLowerCase();
  if (key !== "z" && key !== "y") return;
  // Text fields keep their own undo.
  const t = e.target;
  if (t && (t.isContentEditable || t.tagName === "TEXTAREA" || (t.tagName === "INPUT" && !["range", "checkbox", "radio", "color", "button"].includes(t.type)))) return;
  e.preventDefault();
  step(key === "y" || e.shiftKey ? 1 : -1);
});
$("save-settings").addEventListener("click", saveSettings);
$("load-settings").addEventListener("click", () => $("file-settings").click());
$("file-settings").addEventListener("change", () => {
  const file = $("file-settings").files[0];
  $("file-settings").value = "";
  if (file) loadSettings(file).catch((err) => { $("history-note").textContent = `Couldn't load ${file.name}: ${err.message}`; toast(err.message); });
});

// Offline: a service worker keeps the page, its code and the demo scenes.
if ("serviceWorker" in navigator && location.protocol !== "file:") {
  navigator.serviceWorker.register("sw.js").then(() => { $("offline").textContent = "Ready to work offline."; }).catch(() => {});
}

// Start with something to look at.
renderCode();
renderSize();
Promise.all([useScene("source", "sunset"), useScene("target", "forest")]).catch(report);
