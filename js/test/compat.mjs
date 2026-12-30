// Saved files from released versions must still load in the browser app (docs/settings.js): its settings files, and
// the palette files the Python package wrote (tests/fixtures/compat/, see its README.md). Run from a source checkout:
//   node js/test/compat.mjs                    # check every fixture
//   node js/test/compat.mjs --write <folder>   # write a NEW settings fixture folder (never rewrite an old one)
import assert from "node:assert/strict";
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";

// docs/ has no package.json, so Node 18 would read its .js files as CommonJS: import them from their source instead.
const S = await import("data:text/javascript;base64," +
  Buffer.from(readFileSync(new URL("../../docs/settings.js", import.meta.url))).toString("base64"));
const COMPAT = new URL("../../tests/fixtures/compat/", import.meta.url);
const at = (...parts) => new URL(parts.join("/"), COMPAT);

const plain = (parsed) => JSON.parse(JSON.stringify(parsed));

if (process.argv[2] === "--write") {
  const folder = process.argv[3];
  if (!folder || existsSync(at(folder))) throw new Error(`give a new folder name; ${folder} exists (fixtures are never rewritten)`);
  mkdirSync(at(folder));
  // Awkward on purpose: an exact 0 and 1, a value between 8-bit steps, unequal shares, one locked colour, every option.
  const palette = {
    colours: [[0.894, 0.341, 0.18], [0.5, 0.5, 0.5], [0, 0.2, 1], [0.123456789, 0.987654321, 0.333333333]],
    shares: [0.4, 0.3, 0.2, 0.1], locked: [false, true, false, false],
  };
  const options = { k: 4, auto: false, vivid: 35, mode: "transfer", strength: 80, lightness: 50, match: "sinkhorn",
    smooth: true, region: "pick", tolerance: 20, pick: [0.894, 0.341, 0.18] };
  const text = JSON.stringify(S.settingsToJSON(palette, options), null, 1) + "\n";
  writeFileSync(at(folder, "settings.json"), text);
  // Without the optional pick colour and with posterise: the other branch of every option.
  const other = JSON.stringify(S.settingsToJSON({ colours: palette.colours.slice(0, 2), shares: [1, 3] },
    { k: 2, auto: true, mode: "posterise", match: "rank", smooth: false, region: "all", pick: null }), null, 1) + "\n";
  writeFileSync(at(folder, "settings-posterise.json"), other);
  const expected = Object.fromEntries(["settings.json", "settings-posterise.json"].map((f) =>
    [f, plain(S.parseImport(readFileSync(at(folder, f), "utf8"), f))]));
  writeFileSync(at(folder, "expected.json"), JSON.stringify(expected, null, 1) + "\n");
  console.log(`wrote ${folder}`);
  process.exit(0);
}

let checks = 0;
const close = (got, want, tol, what) => {
  assert.equal(got.length, want.length, what);
  got.forEach((g, i) => assert.ok(Math.abs(g - want[i]) <= tol, `${what}[${i}]: ${g} vs ${want[i]}`));
};

// Settings: every settings-v* folder, read exactly as recorded.
for (const folder of readdirSync(COMPAT).filter((f) => f.startsWith("settings-v"))) {
  const expected = JSON.parse(readFileSync(at(folder, "expected.json"), "utf8"));
  for (const [file, want] of Object.entries(expected)) {
    const got = plain(S.parseImport(readFileSync(at(folder, file), "utf8"), file));
    assert.deepEqual(got, want, `${folder}/${file}`);
    checks++;
  }
}

// Palettes the Python package wrote, in the formats the app's import reads. Python's expected.json gives the hex codes
// (and the shares, for formats that keep them). The app keeps shares only from its own json export; it reads the
// others' colours with equal shares. Formats it does not read (svg's shares, ase) are listed in UNREAD.
const UNREAD = new Set(["palette.ase"]);
// .palette.json (Palette.save's own lossless format) holds colours as [r, g, b] arrays, which the app's import does not read.
const KNOWN_GAPS = new Set(["palette.palette.json", "wide-palette.palette.json"]);
const hexOf = (c) => S.hexOf(c);
const gaps = [];
for (const folder of readdirSync(COMPAT).filter((f) => f.startsWith("palette-"))) {
  const expected = JSON.parse(readFileSync(at(folder, "expected.json"), "utf8"));
  for (const [file, want] of Object.entries(expected)) {
    if (UNREAD.has(file) || file.startsWith("wide-") && !file.endsWith(".palette.json")) {
      // Wide palettes: the app reads their sRGB fallback (hex) codes; Python reads the Display P3 values. Check
      // only that the file loads with as many colours.
      if (UNREAD.has(file)) continue;
      const got = S.parseImport(readFileSync(at(folder, file), "utf8"), file);
      assert.equal(got.palette.colours.length, want.hex.length, `${folder}/${file}`);
      checks++;
      continue;
    }
    let got;
    try {
      got = S.parseImport(readFileSync(at(folder, file), "utf8"), file);
    } catch (e) {
      if (KNOWN_GAPS.has(file)) { gaps.push(`${folder}/${file}: ${e.message}`); continue; }
      throw new Error(`${folder}/${file}: ${e.message}`);
    }
    if (KNOWN_GAPS.has(file)) throw new Error(`${folder}/${file} now loads: remove it from KNOWN_GAPS (and the xfail)`);
    assert.deepEqual(got.palette.colours.map(hexOf), want.hex, `${folder}/${file} hex codes`);
    if (/^palette\.json$/.test(file)) close(got.palette.shares, want.shares, 1e-4, `${folder}/${file} shares`);
    checks++;
  }
}
console.log(`ok: ${checks} saved files load in the app${gaps.length ? `; known gaps: ${gaps.join("; ")}` : ""}`);
