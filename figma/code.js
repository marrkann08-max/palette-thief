// Built by figma/build.mjs from figma/src/code.js: edit that, then run node figma/build.mjs.
// Palette Thief for Figma: the plugin's main code, which talks to the document. The interface (ui.html) does the
// colour work with the Palette Thief engine; this side reads the selected images' bytes, writes repainted images
// back, and adds colours as styles, variables or swatches. Nothing is sent over the network.

const MAX_IMAGES = 50;   // images found in one selection (a frame full of photos), so a huge page doesn't stall
const WIDTH = 320, MIN_HEIGHT = 160, MAX_HEIGHT = 760;   // the window grows to fit what it shows, up to MAX_HEIGHT

figma.showUI(__html__, { width: WIDTH, height: 220, themeColors: true, title: "Palette Thief" });

/** The node's first visible image fill, and where it is in the fills, or null. */
function imageFill(node) {
  if (!("fills" in node) || !Array.isArray(node.fills)) return null;   // fills can be figma.mixed on text
  const index = node.fills.findIndex((p) => p.type === "IMAGE" && p.visible !== false && p.imageHash);
  return index < 0 ? null : { index, paint: node.fills[index] };
}

/** The selected layers that show an image, and images inside selected frames and groups, at most MAX_IMAGES. */
function selectedImages() {
  const found = [];
  for (const node of figma.currentPage.selection) {
    if (found.length >= MAX_IMAGES) break;
    if (imageFill(node)) found.push(node);
    else if ("findAll" in node) found.push(...node.findAll((n) => imageFill(n) !== null).slice(0, MAX_IMAGES - found.length));
  }
  return found;
}

async function bytesOf(node) {
  const image = figma.getImageByHash(imageFill(node).paint.imageHash);
  if (!image) throw new Error(`the image in "${node.name}" can't be read`);
  return image.getBytesAsync();
}

function tellSelection() {
  const images = selectedImages();
  figma.ui.postMessage({ type: "selection", count: images.length, name: images[0] ? images[0].name : null });
}

const rgb = ([r, g, b]) => ({ r, g, b });

/** "Brand" and 3 colours -> "Brand/1", "Brand/2", ...: Figma groups names with slashes. */
function names(base, count) {
  const clean = String(base || "").replace(/\//g, "-").trim() || "Palette";
  return Array.from({ length: count }, (_, i) => `${clean}/${i + 1}`);
}

// Pressing a button again with the same name updates what it made before, instead of adding copies.

async function addStyles({ colours, hex, name }) {
  const existing = new Map((await figma.getLocalPaintStylesAsync()).map((s) => [s.name, s]));
  let updated = 0;
  names(name, colours.length).forEach((styleName, i) => {
    const style = existing.get(styleName) || figma.createPaintStyle();
    if (existing.has(styleName)) updated++;
    style.name = styleName;
    style.description = hex[i];
    style.paints = [{ type: "SOLID", color: rgb(colours[i]) }];
  });
  const added = colours.length - updated;
  figma.notify([added && `Added ${added}`, updated && `updated ${updated}`].filter(Boolean).join(", ")
    .replace(/^u/, "U") + " colour styles");
}

async function addVariables({ colours, name }) {
  const title = String(name || "").trim() || "Palette";
  const collections = await figma.variables.getLocalVariableCollectionsAsync();
  const found = collections.find((c) => c.name === title);
  const collection = found || figma.variables.createVariableCollection(title);
  const mode = collection.defaultModeId || collection.modes[0].modeId;
  const existing = new Map();
  for (const id of found ? collection.variableIds : []) {
    const v = await figma.variables.getVariableByIdAsync(id);
    if (v && v.resolvedType === "COLOR") existing.set(v.name, v);
  }
  colours.forEach((c, i) => {
    const varName = `colour-${i + 1}`;
    const variable = existing.get(varName) || figma.variables.createVariable(varName, collection, "COLOR");
    variable.setValueForMode(mode, { ...rgb(c), a: 1 });
  });
  figma.notify(found ? `Updated the "${title}" collection: ${colours.length} colour variables`
                     : `Added a "${title}" collection with ${colours.length} colour variables`);
}

async function insertSwatches({ colours, hex, shares, name }) {
  const font = { family: "Inter", style: "Regular" };
  await figma.loadFontAsync(font);
  const frame = figma.createFrame();
  frame.name = `${String(name || "").trim() || "Palette"} swatches`;
  frame.layoutMode = "HORIZONTAL";
  frame.itemSpacing = 12;
  frame.paddingLeft = frame.paddingRight = frame.paddingTop = frame.paddingBottom = 16;
  frame.primaryAxisSizingMode = frame.counterAxisSizingMode = "AUTO";
  frame.fills = [{ type: "SOLID", color: { r: 1, g: 1, b: 1 } }];
  colours.forEach((c, i) => {
    const column = figma.createFrame();
    column.name = hex[i];
    column.layoutMode = "VERTICAL";
    column.itemSpacing = 6;
    column.primaryAxisSizingMode = column.counterAxisSizingMode = "AUTO";
    column.fills = [];
    const chip = figma.createRectangle();
    chip.resize(80, 80);
    chip.cornerRadius = 8;
    chip.fills = [{ type: "SOLID", color: rgb(c) }];
    const label = figma.createText();
    label.fontName = font;
    label.fontSize = 12;
    label.characters = shares ? `${hex[i]}\n${Math.round(shares[i] * 100)}%` : hex[i];
    column.appendChild(chip);
    column.appendChild(label);
    frame.appendChild(column);
  });
  frame.x = Math.round(figma.viewport.center.x - frame.width / 2);
  frame.y = Math.round(figma.viewport.center.y - frame.height / 2);
  figma.currentPage.appendChild(frame);
  figma.currentPage.selection = [frame];
  figma.viewport.scrollAndZoomIntoView([frame]);
}

async function sendSource() {
  const [node] = selectedImages();
  if (!node) return figma.ui.postMessage({ type: "error", text: "Select a layer with an image fill first." });
  figma.ui.postMessage({ type: "source", name: node.name, bytes: await bytesOf(node) });
}

async function sendTargets() {
  const nodes = selectedImages();
  if (!nodes.length) return figma.ui.postMessage({ type: "error", text: "Select the images to repaint first." });
  figma.ui.postMessage({ type: "targets", items: nodes.map((n) => ({ id: n.id, name: n.name })) });
}

async function sendTarget({ id }) {
  const node = await figma.getNodeByIdAsync(id);
  if (!node || !imageFill(node)) return figma.ui.postMessage({ type: "target", id, error: "the layer is gone or has no image" });
  try {
    figma.ui.postMessage({ type: "target", id, name: node.name, bytes: await bytesOf(node) });
  } catch (e) {   // always answer, so the interface's repaint loop moves on to the next image
    figma.ui.postMessage({ type: "target", id, error: String(e.message || e) });
  }
}

async function replaceImage({ id, bytes }) {
  const node = await figma.getNodeByIdAsync(id);
  const found = node && imageFill(node);
  if (!found) return;
  const fills = node.fills.slice();
  fills[found.index] = { ...found.paint, imageHash: figma.createImage(bytes).hash };   // keeps scale, crop and filters
  node.fills = fills;
}

const handlers = {
  "get-source": sendSource,
  "get-targets": sendTargets,
  "get-target": sendTarget,
  "replace-image": replaceImage,
  "add-styles": addStyles,
  "add-variables": addVariables,
  "insert-swatches": insertSwatches,
  notify: ({ text, error }) => figma.notify(text, { error: !!error }),
  resize: ({ height }) => {
    const h = Number(height);
    if (Number.isFinite(h)) figma.ui.resize(WIDTH, Math.round(Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, h))));
  },
  close: () => figma.closePlugin(),
};

figma.ui.onmessage = async (msg) => {
  const handler = handlers[msg && msg.type];
  if (!handler) return;
  try {
    await handler(msg);
  } catch (e) {
    figma.notify(`Palette Thief: ${e.message || e}`, { error: true });
    figma.ui.postMessage({ type: "error", text: String(e.message || e) });
  }
};

figma.on("selectionchange", tellSelection);
tellSelection();

// For the tests (figma/test/plugin.test.mjs), which run this file with a stand-in for the Figma API.
if (typeof module !== "undefined") module.exports = { imageFill, selectedImages, names, handlers };
