// Exporting palettes (same text as export.py).
import { clip01, roundEven } from "./colour.js";
import { checkColours, checkWeights } from "./validate.js";

export const to255 = (v) => roundEven(clip01(v) * 255);
export const toHex = (c) => {
  if (!c || c.length !== 3 || !Array.from(c).every(Number.isFinite)) throw new Error(`a colour must be [r, g, b] finite numbers, got ${JSON.stringify(c && Array.from(c))}`);
  return "#" + Array.from(c, (v) => to255(v).toString(16).padStart(2, "0")).join("");
};

// JSON as Python's json.dumps writes it (ensure_ascii): every character past ASCII as a \uXXXX escape of its UTF-16
// code units, so a palette named "café" is the same text from both ports.
const asciiJSON = (value, replacer, indent) => JSON.stringify(value, replacer, indent)
  .replace(/[\u0080-\uffff]/g, (ch) => "\\u" + ch.charCodeAt(0).toString(16).padStart(4, "0"));
// Python holds shares and token components as floats, so writes a whole one as "1.0" where JSON.stringify writes "1".
// A line holding only a number can't come from a string (JSON escapes their line breaks), so this touches only them.
const floatLines = (text, pattern) => text.replace(pattern, (line, lead, num, tail) => lead + (/^-?\d+$/.test(num) ? num + ".0" : num) + tail);

export const FORMATS = {
  hex: (cs) => cs.map(toHex).join("\n") + "\n",
  css: (cs, sh, name) => ":root {\n" + cs.map((c, i) => `  --${slug(name)}-${i + 1}: ${toHex(c)};`).join("\n") + "\n}\n",
  scss: (cs, sh, name) => cs.map((c, i) => `$${scssName(name)}-${i + 1}: ${toHex(c)};\n`).join(""),
  tailwind: (cs, sh, name) => asciiJSON({ [name]: Object.fromEntries(cs.map((c, i) => [String(i + 1), toHex(c)])) }, null, 2) + "\n",
  json: (cs, sh, name) => floatLines(asciiJSON({
    name, colours: cs.map((c, i) => ({ hex: toHex(c), rgb: c.map(to255), share: Math.round(sh[i] * 1e4) / 1e4 })),
  }, null, 2), /^( {6}"share": )(-?[\d.e+-]+)()$/gm) + "\n",
  tokens: (cs, sh, name) => floatLines(asciiJSON({
    [name]: {
      $type: "color", $description: `Palette Thief palette: ${name}`,
      ...Object.fromEntries(cs.map((c, i) => [String(i + 1), {
        $value: { colorSpace: "srgb", components: c.map((v) => Math.round(clip01(v) * 1e4) / 1e4), hex: toHex(c) },
        $description: `${(sh[i] * 100).toFixed(1)}% of the picture`,
      }])),
    },
  }, null, 2), /^( {10})(-?[\d.e+-]+)(,?)$/gm) + "\n",
  gpl: (cs, sh, name) => ["GIMP Palette", `Name: ${oneLine(name)}`, "Columns: 0", "#",
    ...cs.map((c) => c.map((v) => String(to255(v)).padStart(3)).join(" ") + "\t" + toHex(c))].join("\n") + "\n",
  svg: (cs, sh, name, width = 600, height = 120) => {
    // As export._svg: shares that don't add to 1 are scaled (equal widths if all are 0).
    const top = Math.max(...sh), total = sh.reduce((s, v) => s + v / top, 0);
    sh = top > 0 ? sh.map((v) => v / top / total) : sh.map(() => 1 / sh.length);
    let x = 0;
    const rects = cs.map((c, i) => {
      const w = width * sh[i];
      const r = `  <rect x="${x.toFixed(2)}" y="0" width="${w.toFixed(2)}" height="${height}" fill="${toHex(c)}"/>`;
      x += w;
      return r;
    });
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">\n`
      + `  <title>${escapeXml(name)}</title>\n` + rects.join("\n") + "\n</svg>\n";
  },
};

// As export._slug: a CSS custom-property / SCSS name; any other run of characters becomes one "-".
const slug = (name) => {
  const s = String(name).replace(/[^A-Za-z0-9_-]+/g, "-");
  return /[A-Za-z0-9_]/.test(s) ? s : "palette";
};
// A Sass variable name cannot start with a digit (as export._scss).
const scssName = (name) => { const s = slug(name); return /^[0-9]/.test(s) ? "palette-" + s : s; };
// As export._one_line: control characters and line breaks become spaces, for one-line headers (GPL's Name:).
// eslint-disable-next-line no-control-regex
const oneLine = (name) => String(name).replace(/[\x00-\x1f\x7f-\x9f\u2028\u2029]+/g, " ").trim();

// As export._xml_text: the characters XML 1.0 does not allow are dropped (most control characters, lone
// surrogates, U+FFFE and U+FFFF), then, as Python's html.escape, the five that can break out of XML text or attributes.
// eslint-disable-next-line no-control-regex
const NOT_XML = /[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g;
const escapeXml = (t) => String(t).replace(NOT_XML, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");

export function exportPalette(colours, shares, fmt = "hex", name = "palette") {
  if (typeof fmt !== "string" || !Object.hasOwn(FORMATS, fmt)) throw new Error(`unknown format ${String(fmt)}; one of ${Object.keys(FORMATS).join(", ")}`);
  checkColours(colours);
  if (shares != null) checkWeights(shares, colours.length, "shares", { zero: true });
  return FORMATS[fmt](colours, shares ?? colours.map(() => 1 / colours.length), name);   // equal shares when not given, as in Python
}

/** Adobe Swatch Exchange bytes, as export.to_ase. */
export function toAse(colours, name = "palette") {
  checkColours(colours);
  const text = (t) => {
    // UTF-16 code units, as ASE stores them (and Python's "utf-16-be"): a character outside the Basic
    // Multilingual Plane, such as an emoji, is two of them.
    const s = String(t) + "\0", u = Array.from({ length: s.length }, (_, i) => s.charCodeAt(i));
    const b = new Uint8Array(2 + 2 * u.length), v = new DataView(b.buffer);
    v.setUint16(0, u.length);
    u.forEach((c, i) => v.setUint16(2 + 2 * i, c));
    return b;
  };
  const block = (type, body) => {
    const b = new Uint8Array(6 + body.length), v = new DataView(b.buffer);
    v.setUint16(0, type); v.setUint32(2, body.length); b.set(body, 6);
    return b;
  };
  const blocks = [block(0xc001, text(name))];
  for (const c of colours) {
    const nm = text(toHex(c)), body = new Uint8Array(nm.length + 4 + 12 + 2), v = new DataView(body.buffer);
    body.set(nm, 0); body.set([82, 71, 66, 32], nm.length);   // "RGB "
    c.forEach((x, i) => v.setFloat32(nm.length + 4 + 4 * i, clip01(x)));
    v.setUint16(nm.length + 16, 2);
    blocks.push(block(1, body));
  }
  blocks.push(block(0xc002, new Uint8Array(0)));
  const head = new Uint8Array(12), hv = new DataView(head.buffer);
  head.set([65, 83, 69, 70]); hv.setUint16(4, 1); hv.setUint16(6, 0); hv.setUint32(8, blocks.length);
  const out = new Uint8Array(12 + blocks.reduce((t, b) => t + b.length, 0));
  out.set(head);
  let pos = 12;
  for (const b of blocks) { out.set(b, pos); pos += b.length; }
  return out;
}
