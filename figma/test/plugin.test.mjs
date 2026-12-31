// The Figma plugin, without Figma: the inlined engine gives the engine's answers, and code.js does the right thing
// to a stand-in for the Figma API. The interface itself is driven in a browser by tests/e2e/test_figma_ui.py.
//
//   node --test figma/test/plugin.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import * as Engine from "../../js/src/palette.js";
import { build, bundle, ENTRY, read } from "../build.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const bundled = () => new Function(`${bundle(ENTRY)}\nreturn PaletteThief;`)();

test("the built files are up to date", () => {
  const out = build();
  for (const f of ["ui.html", "code.js"]) assert.equal(read(resolve(HERE, "..", f)), out[f], `run node figma/build.mjs (${f})`);
});

test("the inlined engine has exactly the engine's public names", () => {
  assert.deepEqual(Object.keys(bundled()).sort(), Object.keys(Engine).sort());
});

test("the inlined engine gives the engine's answers", () => {
  const B = bundled();
  const rand = Engine.rng(7), h = 24, w = 32;
  const rgb = Float64Array.from({ length: h * w * 3 }, () => rand());
  const other = Float64Array.from({ length: h * w * 3 }, () => rand() ** 2);
  for (const k of [3, 6, "auto"]) assert.deepEqual(B.palette(rgb, k), Engine.palette(rgb, k));
  const { colours, shares } = Engine.palette(other, 5);
  assert.deepEqual(Array.from(B.transfer(rgb, h, w, colours, { shares, strength: 0.7 })),
                   Array.from(Engine.transfer(rgb, h, w, colours, { shares, strength: 0.7 })));
  for (const fmt of Object.keys(Engine.FORMATS)) assert.equal(B.exportPalette(colours, shares, fmt, "x"), Engine.exportPalette(colours, shares, fmt, "x"));
  assert.equal(B.EPS, Engine.EPS);   // undefined in both: constants stay internal
});

// ---- code.js against a stand-in for the Figma API

function fakeFigma({ selection = [], images = {} } = {}) {
  const made = { styles: [], collections: [], frames: [], images: [], notes: [], posted: [], sizes: [] };
  let nextHash = 0;
  const nodes = new Map(selection.flatMap((n) => [n, ...(n.children || [])]).map((n) => [n.id, n]));
  const page = {
    selection,
    appendChild: (n) => made.frames.push(n),
  };
  const node = (extra) => ({ appendChild(c) { (this.children ||= []).push(c); }, resize(w, h) { this.width = w; this.height = h; }, width: 100, height: 100, ...extra });
  const figma = {
    currentPage: page,
    mixed: Symbol("mixed"),
    showUI: () => {},
    on: () => {},
    notify: (text, opts) => made.notes.push({ text, ...opts }),
    closePlugin: () => {},
    ui: { postMessage: (m) => made.posted.push(m), onmessage: null, resize: (w, h) => made.sizes.push([w, h]) },
    viewport: { center: { x: 500, y: 300 }, scrollAndZoomIntoView: () => {} },
    getImageByHash: (hash) => (hash in images ? { getBytesAsync: async () => images[hash] } : null),
    createImage: (bytes) => { const hash = `new-${nextHash++}`; made.images.push({ hash, bytes }); return { hash }; },
    getNodeByIdAsync: async (id) => nodes.get(id) || null,
    createPaintStyle: () => { const s = {}; made.styles.push(s); return s; },
    createFrame: () => node({ type: "FRAME" }),
    createRectangle: () => node({ type: "RECTANGLE" }),
    createText: () => node({ type: "TEXT" }),
    loadFontAsync: async () => {},
    variables: {
      createVariableCollection: (name) => { const c = { name, modes: [{ modeId: "m1" }], variables: [] }; made.collections.push(c); return c; },
      createVariable: (name, collection, type) => {
        const v = { name, type, values: {}, setValueForMode(mode, value) { this.values[mode] = value; } };
        collection.variables.push(v);
        return v;
      },
    },
  };
  return { figma, made };
}

function loadPlugin(figma) {
  const module = { exports: {} };
  new Function("figma", "module", "__html__", readFileSync(resolve(HERE, "../code.js"), "utf8"))(figma, module, "<html>");
  return module.exports;
}

const imageLayer = (id, hash, extra = {}) => ({
  id, name: `layer ${id}`, type: "RECTANGLE",
  fills: [{ type: "SOLID", color: { r: 1, g: 1, b: 1 } }, { type: "IMAGE", imageHash: hash, scaleMode: "FILL", filters: { exposure: 0.2 } }],
  ...extra,
});

test("image fills are found on selected layers and inside selected frames, hidden ones skipped", () => {
  const hidden = { id: "h", name: "hidden", fills: [{ type: "IMAGE", imageHash: "a", visible: false }] };
  const text = { id: "t", name: "text", fills: Symbol("mixed") };
  const inside = imageLayer("in", "b");
  const frame = { id: "f", name: "frame", fills: [], children: [inside], findAll(pred) { return this.children.filter(pred); } };
  const { figma } = fakeFigma({ selection: [imageLayer("1", "a"), hidden, text, frame] });
  const plugin = loadPlugin(figma);
  assert.deepEqual(plugin.selectedImages().map((n) => n.id), ["1", "in"]);
  assert.equal(plugin.imageFill(hidden), null);
  assert.equal(plugin.imageFill(text), null);
  assert.equal(plugin.imageFill(imageLayer("2", "z")).index, 1);
});

test("the selection is reported to the interface when the plugin opens", () => {
  const { figma, made } = fakeFigma({ selection: [imageLayer("1", "a")] });
  loadPlugin(figma);
  assert.deepEqual(made.posted.at(-1), { type: "selection", count: 1, name: "layer 1" });
});

test("style names group under the palette name, and a slash in it can't make extra levels", () => {
  const { figma } = fakeFigma();
  const { names } = loadPlugin(figma);
  assert.deepEqual(names("Brand", 3), ["Brand/1", "Brand/2", "Brand/3"]);
  assert.deepEqual(names("a/b", 1), ["a-b/1"]);
  assert.deepEqual(names("  ", 1), ["Palette/1"]);
});

const PAL = { colours: [[1, 0, 0], [0, 0.5, 1]], shares: [0.7, 0.3], hex: ["#ff0000", "#0080ff"], name: "Sunset" };

test("colours become paint styles", async () => {
  const { figma, made } = fakeFigma();
  await loadPlugin(figma).handlers["add-styles"](PAL);
  assert.deepEqual(made.styles.map((s) => s.name), ["Sunset/1", "Sunset/2"]);
  assert.deepEqual(made.styles[1].paints, [{ type: "SOLID", color: { r: 0, g: 0.5, b: 1 } }]);
  assert.equal(made.styles[0].description, "#ff0000");
});

test("colours become a variable collection", async () => {
  const { figma, made } = fakeFigma();
  await loadPlugin(figma).handlers["add-variables"](PAL);
  const [c] = made.collections;
  assert.equal(c.name, "Sunset");
  assert.deepEqual(c.variables.map((v) => [v.name, v.type, v.values.m1]),
                   [["colour-1", "COLOR", { r: 1, g: 0, b: 0, a: 1 }], ["colour-2", "COLOR", { r: 0, g: 0.5, b: 1, a: 1 }]]);
});

test("swatches are a frame of labelled colour chips, selected after it is made", async () => {
  const { figma, made } = fakeFigma();
  await loadPlugin(figma).handlers["insert-swatches"](PAL);
  const [frame] = made.frames;
  assert.equal(frame.name, "Sunset swatches");
  assert.deepEqual(frame.children.map((c) => c.name), ["#ff0000", "#0080ff"]);
  assert.equal(frame.children[0].children[1].characters, "#ff0000\n70%");
  assert.deepEqual(figma.currentPage.selection, [frame]);
});

test("a repainted image replaces only the image fill, keeping its scale and filters", async () => {
  const layer = imageLayer("1", "a");
  const { figma, made } = fakeFigma({ selection: [layer], images: { a: new Uint8Array([1]) } });
  const bytes = new Uint8Array([9, 9]);
  await loadPlugin(figma).handlers["replace-image"]({ id: "1", bytes });
  assert.equal(made.images[0].bytes, bytes);
  assert.equal(layer.fills[0].type, "SOLID");
  assert.deepEqual(layer.fills[1], { type: "IMAGE", imageHash: "new-0", scaleMode: "FILL", filters: { exposure: 0.2 } });
});

test("asking for an image always gets an answer, even when it can't be read", async () => {
  const { figma, made } = fakeFigma({ selection: [imageLayer("1", "a"), imageLayer("2", "missing")], images: { a: new Uint8Array([1, 2]) } });
  const plugin = loadPlugin(figma);
  await plugin.handlers["get-target"]({ id: "1" });
  await plugin.handlers["get-target"]({ id: "2" });
  await plugin.handlers["get-target"]({ id: "gone" });
  const answers = made.posted.filter((m) => m.type === "target");
  assert.deepEqual(answers.map((m) => [m.id, !!m.bytes, !!m.error]), [["1", true, false], ["2", false, true], ["gone", false, true]]);
});

test("with nothing selected, the interface is told what to select", async () => {
  const { figma, made } = fakeFigma();
  const plugin = loadPlugin(figma);
  await plugin.handlers["get-source"]({});
  await plugin.handlers["get-targets"]({});
  assert.deepEqual(made.posted.filter((m) => m.type === "error").map((m) => m.text),
                   ["Select a layer with an image fill first.", "Select the images to repaint first."]);
});

test("the window is resized to fit its contents, within limits", async () => {
  const { figma, made } = fakeFigma();
  const { handlers } = loadPlugin(figma);
  for (const height of [500, 20, 5000, "x", 333.4]) handlers.resize({ height });
  assert.deepEqual(made.sizes, [[320, 500], [320, 160], [320, 760], [320, 333]]);
});
