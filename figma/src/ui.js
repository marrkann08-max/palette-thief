// The plugin's interface: decodes the images code.js sends, runs the Palette Thief engine on them (inlined above this
// file by build.mjs as `PaletteThief`), and sends repainted images and palette colours back. Everything stays in
// this window: there is no network access.
const { palette, transfer, toHex, exportPalette } = PaletteThief;

const SAMPLE_SIDE = 512;    // palettes are taken from a copy at most this many pixels a side
const MAX_SIDE = 4096;      // the largest image Figma keeps; bigger ones are repainted at this size

const $ = (id) => document.getElementById(id);
const post = (msg) => parent.postMessage({ pluginMessage: msg }, "*");
const pause = () => new Promise((r) => setTimeout(r, 30));   // lets the status line repaint before heavy work
let current = null;   // { colours, shares, hex, name }
let waiting = null;   // resolves the next "target" message

function status(text, error = false) {
  $("status").textContent = text;
  $("status").classList.toggle("error", error);
}

/** Image bytes -> { rgb, alpha (or null), w, h }, scaled so the longer side is at most `side`. */
async function decode(bytes, side) {
  const bitmap = await createImageBitmap(new Blob([bytes]));
  const s = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
  const w = Math.max(1, Math.round(bitmap.width * s)), h = Math.max(1, Math.round(bitmap.height * s));
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bitmap, 0, 0, w, h);
  bitmap.close?.();
  const data = ctx.getImageData(0, 0, w, h).data;
  const rgb = new Float64Array(w * h * 3), alpha = new Float64Array(w * h);
  let transparent = false;
  for (let i = 0; i < w * h; i++) {
    rgb[3 * i] = data[4 * i] / 255; rgb[3 * i + 1] = data[4 * i + 1] / 255; rgb[3 * i + 2] = data[4 * i + 2] / 255;
    alpha[i] = data[4 * i + 3] / 255;
    if (data[4 * i + 3] < 255) transparent = true;
  }
  return { rgb, alpha: transparent ? alpha : null, w, h };
}

/** Repainted pixels (and the original alpha) -> PNG bytes. */
async function encode(rgb, alpha, w, h) {
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(w, h);
  for (let i = 0; i < w * h; i++) {
    img.data[4 * i] = Math.round(rgb[3 * i] * 255);
    img.data[4 * i + 1] = Math.round(rgb[3 * i + 1] * 255);
    img.data[4 * i + 2] = Math.round(rgb[3 * i + 2] * 255);
    img.data[4 * i + 3] = alpha ? Math.round(alpha[i] * 255) : 255;
  }
  ctx.putImageData(img, 0, 0);
  const blob = await new Promise((r) => canvas.toBlob(r, "image/png"));
  return new Uint8Array(await blob.arrayBuffer());
}

function showPalette(p) {
  current = p;
  const box = $("swatches");
  box.replaceChildren(...p.colours.map((c, i) => {
    const b = document.createElement("button");
    b.className = "swatch";
    b.title = `Copy ${p.hex[i]}`;
    b.setAttribute("aria-label", `${p.hex[i]}, ${Math.round(p.shares[i] * 100)}% of the image: copy`);
    const chip = document.createElement("div");
    chip.className = "chip";
    chip.style.background = p.hex[i];
    const label = document.createElement("span");
    label.textContent = p.hex[i] + " ";
    const share = document.createElement("small");
    share.textContent = `${Math.round(p.shares[i] * 100)}%`;
    label.append(share);
    b.append(chip, label);
    b.onclick = () => copy(p.hex[i], `Copied ${p.hex[i]}`);
    return b;
  }));
  $("result").hidden = false;
}

function copy(text, done) {
  // navigator.clipboard isn't allowed in Figma's plugin window; a selected textarea and execCommand is.
  const area = document.createElement("textarea");
  area.value = text;
  document.body.append(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  status(ok ? done : "Couldn't copy: your browser blocked it", !ok);
}

async function takeColours(name, bytes) {
  status(`Taking colours from "${name}"…`);
  await pause();
  const { rgb, alpha } = await decode(bytes, SAMPLE_SIDE);
  const k = $("count").value === "auto" ? "auto" : Number($("count").value);
  const { colours, shares } = palette(rgb, k, 0, alpha);
  showPalette({ colours, shares, hex: colours.map(toHex), name });
  if ($("name").value === "Palette" || $("name").dataset.auto === "1") {
    $("name").value = name;
    $("name").dataset.auto = "1";
  }
  status(`${colours.length} colours from "${name}". Click a colour to copy it.`);
}

async function repaint(items) {
  const strength = Number($("strength").value) / 100;
  let done = 0;
  for (const [n, item] of items.entries()) {
    status(`Repainting "${item.name}" (${n + 1} of ${items.length})…`);
    const target = await new Promise((resolve) => { waiting = resolve; post({ type: "get-target", id: item.id }); });
    if (target.error) { status(`Skipped "${item.name}": ${target.error}`, true); continue; }
    await pause();
    const { rgb, alpha, w, h } = await decode(target.bytes, MAX_SIDE);
    const out = transfer(rgb, h, w, current.colours, { shares: current.shares, strength, alpha });
    post({ type: "replace-image", id: item.id, bytes: await encode(out, alpha, w, h) });
    done++;
  }
  status(`Repainted ${done} image${done === 1 ? "" : "s"} in the colours of "${current.name}". Undo with Ctrl/Cmd+Z.`);
  post({ type: "notify", text: `Repainted ${done} image${done === 1 ? "" : "s"}` });
}

const paletteMessage = () => ({ colours: current.colours, shares: current.shares, hex: current.hex, name: $("name").value });

$("take").onclick = () => { status("Reading the selected image…"); post({ type: "get-source" }); };
$("styles").onclick = () => post({ type: "add-styles", ...paletteMessage() });
$("variables").onclick = () => post({ type: "add-variables", ...paletteMessage() });
$("swatch-frame").onclick = () => post({ type: "insert-swatches", ...paletteMessage() });
$("copy").onclick = () => {
  const fmt = $("format").value;
  copy(exportPalette(current.colours, current.shares, fmt, $("name").value || "palette"), `Copied as ${$("format").selectedOptions[0].text}`);
};
$("repaint").onclick = () => { status("Finding the selected images…"); post({ type: "get-targets" }); };
$("name").oninput = () => { $("name").dataset.auto = "0"; };
$("strength").oninput = () => { $("strength-value").textContent = `${$("strength").value}%`; };

// The window fits what it shows: Figma's plugin windows have a fixed size unless the plugin asks for another.
let lastHeight = 0;
new ResizeObserver(() => {
  const height = Math.ceil(document.body.getBoundingClientRect().height);   // the content, not the window
  if (height !== lastHeight) { lastHeight = height; post({ type: "resize", height }); }
}).observe(document.body);

const busy = (on) => { for (const id of ["take", "repaint"]) $(id).disabled = on; };

onmessage = async (event) => {
  const msg = event.data && event.data.pluginMessage;
  if (!msg) return;
  try {
    if (msg.type === "selection") {
      $("selection").textContent = msg.count === 0 ? "Select a layer with an image fill."
        : msg.count === 1 ? `Selected: "${msg.name}"` : `Selected: ${msg.count} images`;
    } else if (msg.type === "error") {
      status(msg.text, true);
    } else if (msg.type === "source") {
      busy(true);
      await takeColours(msg.name, msg.bytes);
    } else if (msg.type === "targets") {
      busy(true);
      await repaint(msg.items);
    } else if (msg.type === "target" && waiting) {
      const w = waiting; waiting = null; w(msg);
      return;
    }
  } catch (e) {
    status(`Something went wrong: ${e.message || e}`, true);
  } finally {
    if (msg.type === "source" || msg.type === "targets") busy(false);
  }
};
