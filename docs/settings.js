// Saving and loading the app's settings, and reading palettes exported by the app or the Python package.
// No imports and no DOM, so Node can test it on its own.

export const SETTINGS_FORMAT = "palette-thief-settings";
export const SETTINGS_VERSION = 1;
export const MAX_COLOURS = 64;

const OPTIONS = {
  k: { type: "int", min: 2, max: 12 },
  auto: { type: "bool" },
  vivid: { type: "int", min: 0, max: 100 },
  mode: { type: "enum", values: ["transfer", "posterise"] },
  strength: { type: "int", min: 0, max: 100 },
  lightness: { type: "int", min: 0, max: 100 },
  match: { type: "enum", values: ["transport", "sinkhorn", "rank"] },
  smooth: { type: "bool" },
  region: { type: "enum", values: ["all", "pick"] },
  tolerance: { type: "int", min: 4, max: 60 },
  pick: { type: "colour" },
};

const hex2 = (v) => Math.round(Math.min(1, Math.max(0, v)) * 255).toString(16).padStart(2, "0");
export const hexOf = (c) => "#" + c.map(hex2).join("");
export function parseHex(text) {
  const m = /^#?([0-9a-f]{6}|[0-9a-f]{3})$/i.exec(String(text).trim());
  if (!m) return null;
  const h = m[1].length === 3 ? [...m[1]].map((ch) => ch + ch).join("") : m[1];
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
}

/** The settings as a JSON-ready object. palette: { colours, shares, locked }; options: as OPTIONS. */
export function settingsToJSON(palette, options) {
  return {
    format: SETTINGS_FORMAT, version: SETTINGS_VERSION,
    palette: palette.colours.map((c, i) => ({
      hex: hexOf(c), rgb: c.map((v) => Math.round(v * 1e6) / 1e6), share: Math.round(palette.shares[i] * 1e6) / 1e6,
      locked: !!(palette.locked && palette.locked[i]),
    })),
    options: Object.fromEntries(Object.keys(OPTIONS).filter((k) => k in options).map((k) =>
      [k, OPTIONS[k].type === "colour" ? (options[k] ? hexOf(options[k]) : null) : options[k]])),
  };
}

const fail = (msg) => { throw new Error(msg); };

/** A checked palette: colours in [0, 1], finite shares (normalised to sum 1), as many as colours. */
export function checkPalette(colours, shares = null, locked = null) {
  if (!Array.isArray(colours) || colours.length === 0) fail("No colours found.");
  if (colours.length > MAX_COLOURS) fail(`Too many colours (${colours.length}; at most ${MAX_COLOURS}).`);
  colours.forEach((c, i) => {
    if (!Array.isArray(c) || c.length !== 3 || !c.every((v) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1)) {
      fail(`Colour ${i + 1} isn't an RGB colour with values from 0 to 1.`);
    }
  });
  if (shares == null) shares = colours.map(() => 1);
  if (!Array.isArray(shares) || shares.length !== colours.length) fail(`There are ${colours.length} colours but ${shares?.length ?? 0} shares.`);
  if (!shares.every((s) => typeof s === "number" && Number.isFinite(s) && s >= 0)) fail("Shares must be finite numbers, 0 or more.");
  const total = shares.reduce((a, b) => a + b, 0);
  shares = total > 0 ? shares.map((s) => s / total) : colours.map(() => 1 / colours.length);
  return { colours: colours.map((c) => c.slice()), shares, locked: colours.map((_, i) => !!(locked && locked[i])) };
}

function checkOptions(raw) {
  if (raw == null) return {};
  if (typeof raw !== "object" || Array.isArray(raw)) fail("\"options\" must be an object.");
  const out = {};
  for (const [k, v] of Object.entries(raw)) {
    const spec = OPTIONS[k];
    if (!spec) continue;   // from a newer version: ignore
    const bad = () => fail(`Option "${k}" has an invalid value: ${JSON.stringify(v)}.`);
    if (spec.type === "int") { if (!Number.isFinite(v) || v < spec.min || v > spec.max) bad(); out[k] = Math.round(v); }
    else if (spec.type === "bool") { if (typeof v !== "boolean") bad(); out[k] = v; }
    else if (spec.type === "enum") { if (!spec.values.includes(v)) bad(); out[k] = v; }
    else if (v === null) out[k] = null;
    else { const c = typeof v === "string" ? parseHex(v) : null; if (!c) bad(); out[k] = c; }
  }
  return out;
}

// An entry is a hex string, or { hex } with an optional exact { rgb } (0-1 in settings; the palette JSON's 0-255 rgb is
// only rounded, so its hex is used).
const fromEntry = (e, i, exactRgb = false) => {
  if (typeof e === "string") return parseHex(e) || fail(`Colour ${i + 1} (${JSON.stringify(e)}) isn't a hex colour.`);
  if (exactRgb && e && Array.isArray(e.rgb)) return e.rgb;   // checked by checkPalette
  if (e && typeof e.hex === "string") return parseHex(e.hex) || fail(`Colour ${i + 1} (${JSON.stringify(e.hex)}) isn't a hex colour.`);
  if (e && Array.isArray(e.rgb) && e.rgb.length === 3 && e.rgb.every((v) => Number.isInteger(v) && v >= 0 && v <= 255)) return e.rgb.map((v) => v / 255);
  return fail(`Colour ${i + 1} has no hex code.`);
};

function fromJSON(data) {
  if (data && data.format === SETTINGS_FORMAT) {
    if (!(data.version >= 1)) fail("Unknown settings version.");
    if (data.version > SETTINGS_VERSION) fail(`These settings are from a newer version (${data.version}) of Palette Thief.`);
    if (!Array.isArray(data.palette)) fail("The settings have no palette.");
    const entries = data.palette;
    const pal = checkPalette(entries.map((e, i) => fromEntry(e, i, true)), entries.map((e) => e.share ?? 1), entries.map((e) => !!e.locked));
    return { kind: "settings", palette: pal, options: checkOptions(data.options) };
  }
  // The Python package's own Palette file (Palette.save, *.palette.json): colours are [r, g, b] lists, extended
  // sRGB for a wide palette, so the hex codes it also stores (already brought into sRGB) are what the app reads.
  if (data && data.format === "palette-thief.palette") {
    if (!(data.version >= 1)) fail("Unknown palette file version.");
    if (data.version > 1) fail(`This palette file is from a newer version (${data.version}) of Palette Thief.`);
    if (!Array.isArray(data.hex)) fail("The palette file has no hex codes.");
    return { kind: "palette", name: data.name ?? undefined, palette: checkPalette(data.hex.map((e, i) => fromEntry(e, i)), Array.isArray(data.shares) ? data.shares : undefined) };
  }
  // The app's (and export.py's) "json" export: { name, colours: [{ hex, rgb, share }] }
  if (data && Array.isArray(data.colours)) {
    return { kind: "palette", name: data.name, palette: checkPalette(data.colours.map((e, i) => fromEntry(e, i)), data.colours.map((e) => e.share ?? 1)) };
  }
  // A plain list of hex codes.
  if (Array.isArray(data)) return { kind: "palette", palette: checkPalette(data.map((e, i) => fromEntry(e, i))) };
  // Tailwind ({ name: { "1": "#..." } }) or design tokens ({ name: { $type: "color", "1": { $value: { hex } } } })
  if (data && typeof data === "object") {
    const groups = Object.entries(data);
    if (groups.length === 1 && groups[0][1] && typeof groups[0][1] === "object") {
      const [name, group] = groups[0];
      const items = Object.entries(group).filter(([k]) => !k.startsWith("$")).map(([, v]) => v);
      const hexes = items.map((v) => (typeof v === "string" ? v : v && v.$value && v.$value.hex));
      if (items.length && hexes.every((h) => typeof h === "string")) return { kind: "palette", name, palette: checkPalette(hexes.map((e, i) => fromEntry(e, i))) };
    }
  }
  return fail("This JSON isn't Palette Thief settings or a palette.");
}

function fromGpl(text) {
  const lines = text.split(/\r?\n/);
  let name;
  const colours = [];
  for (const raw of lines.slice(1)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const m = /^Name:\s*(.*)$/i.exec(line);
    if (m) { name = m[1]; continue; }
    if (/^Columns:/i.test(line)) continue;
    const parts = line.split(/\s+/).slice(0, 3).map(Number);
    if (parts.length < 3 || !parts.every((v) => Number.isInteger(v) && v >= 0 && v <= 255)) fail(`Unreadable GIMP palette line: ${JSON.stringify(line)}`);
    colours.push(parts.map((v) => v / 255));
  }
  return { kind: "palette", name, palette: checkPalette(colours) };
}

/**
 * Read a file the user chose: Palette Thief settings (JSON), a palette exported as JSON, Tailwind or design tokens,
 * a GIMP palette (.gpl), or any text with hex codes (the hex, CSS and SCSS exports).
 * @returns {{kind: "settings" | "palette", palette: {colours, shares, locked}, options?: object, name?: string}}
 */
export function parseImport(text, filename = "") {
  if (typeof text !== "string") fail("Couldn't read the file as text.");
  if (text.length > 2e6) fail("That file is too large to be a palette.");
  const t = text.replace(/^\uFEFF/, "").trim();
  if (!t) fail("The file is empty.");
  if (/^GIMP Palette/.test(t)) return fromGpl(t);
  if (/\.json$/i.test(filename) || /^[[{]/.test(t)) {
    let data;
    try { data = JSON.parse(t); } catch { fail("The file isn't valid JSON."); }
    return fromJSON(data);
  }
  const hexes = t.match(/#[0-9a-f]{6}\b|#[0-9a-f]{3}\b/gi);
  if (!hexes) fail("No colours found: expected settings JSON, a GIMP palette, or hex codes like #1a2b3c.");
  return { kind: "palette", palette: checkPalette(hexes.map((h) => parseHex(h))) };
}
