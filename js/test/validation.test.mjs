// Bad input is refused with a clear message, as the Python library refuses it, instead of giving NaN colours,
// "#NaNff00", "[object Object]" or an error from deep inside an algorithm. And ASE names keep every character.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as P from "../src/palette.js";

const grey = (n) => new Float64Array(3 * n).fill(0.5);

test("pictures with NaN, infinite or out-of-range values are refused", () => {
  for (const bad of [NaN, Infinity, -0.1, 1.5]) {
    const px = grey(4);
    px[5] = bad;
    assert.throws(() => P.palette(px, 2), /NaN or infinite|in \[0, 1\]/);
    assert.throws(() => P.chooseK(px), /NaN or infinite|in \[0, 1\]/);
    assert.throws(() => P.posterise(px, [[1, 0, 0]]), /NaN or infinite|in \[0, 1\]/);
    assert.throws(() => P.transfer(px, 2, 2, [[1, 0, 0]]), /NaN or infinite|in \[0, 1\]/);
    assert.throws(() => P.colourMask(px, [1, 0, 0]), /NaN or infinite|in \[0, 1\]/);
  }
  assert.throws(() => P.palette(new Float64Array(0), 2), /empty/);
  assert.throws(() => P.palette(new Float64Array(4), 2), /three values/);
});

test("a picture whose size does not match its height and width is refused", () => {
  assert.throws(() => P.transfer(grey(4), 3, 3, [[1, 0, 0]]), /4 pixels, not the 3 × 3 = 9/);
  assert.throws(() => P.transfer(grey(4), 0, 4, [[1, 0, 0]]), /whole numbers of at least 1/);
  assert.throws(() => P.transfer(grey(4), 2, 2, [[1, 0, 0]], { alpha: new Float64Array(3) }), /one value per pixel/);
  assert.ok(P.transfer(grey(4), 2, 2, [[1, 0, 0]]).length === 12);
});

test("palette colours must be finite RGB in [0, 1]", () => {
  assert.throws(() => P.toHex([NaN, 1, 0]), /finite numbers/);
  assert.throws(() => P.exportPalette([[NaN, 1, 0]], null, "hex"), /finite numbers/);
  assert.throws(() => P.exportPalette([[2, 1, 0]], null, "hex"), /in \[0, 1\]/);
  assert.throws(() => P.exportPalette([], null, "hex"), /non-empty/);
  assert.throws(() => P.transfer(grey(4), 2, 2, [[1, 0]]), /\[r, g, b\]/);
  assert.equal(P.toHex([1, 0.5, 0]), "#ff8000");
});

test("shares and transport masses are checked as in Python", () => {
  assert.throws(() => P.transportPlan([0, 0], [0.5, 0.5], [1, 1, 1, 1]), /not all be zero/);
  assert.throws(() => P.transportPlan([NaN, 1], [0.5, 0.5], [1, 1, 1, 1]), /NaN or infinity/);
  assert.throws(() => P.transportPlan([1, 1], [0.5, 0.5], [1, 1, NaN, 1]), /finite costs/);
  assert.throws(() => P.transportPlan([1, 1], [0.5, 0.5], [1, 1, 1]), /a cost for each pair/);
  assert.equal(P.transportPlan([1, -1], [0.5, 0.5], [1, 1, 1, 1]).length, 4);   // negative masses count as zero, as in Python
  assert.throws(() => P.transfer(grey(4), 2, 2, [[1, 0, 0], [0, 0, 1]], { shares: [0, 0] }), /not all be zero/);
  assert.throws(() => P.exportPalette([[1, 0, 0]], [-1], "hex"), /not negative/);
});

test("only the real export formats are accepted", () => {
  for (const fmt of ["toString", "constructor", "__proto__", "hasOwnProperty", "", null, 3])
    assert.throws(() => P.exportPalette([[1, 0, 0]], null, fmt), /unknown format/);
  for (const fmt of Object.keys(P.FORMATS)) assert.equal(typeof P.exportPalette([[1, 0, 0]], null, fmt), "string");
});

test("ASE names are UTF-16 code units, so emoji and other scripts survive", () => {
  const nameOf = (bytes) => {
    const v = new DataView(bytes.buffer, bytes.byteOffset);
    const n = v.getUint16(18);   // the group block's name: length in code units (with the final 0), then the units
    return String.fromCharCode(...Array.from({ length: n - 1 }, (_, i) => v.getUint16(20 + 2 * i)));
  };
  for (const name of ["🎨", "palette 🎨 日本語", "Ünïcödé", "𝒜𝒷𝒸"]) assert.equal(nameOf(P.toAse([[1, 0, 0]], name)), name);
});

test("SVG bars fill the strip whatever the shares add to", () => {
  const widths = (svg) => [...svg.matchAll(/width="([\d.]+)" height="120" fill/g)].map((m) => Number(m[1]));
  const cs = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  for (const sh of [[2, 2, 4], [0.1, 0.1, 0.2], [0.25, 0.25, 0.5]])
    assert.deepEqual(widths(P.exportPalette(cs, sh, "svg")), [150, 150, 300]);
  assert.deepEqual(widths(P.exportPalette(cs, [0, 0, 0], "svg")), [200, 200, 200]);
});

test("SVG names drop the characters XML does not allow, as in Python", () => {
  const title = (name) => P.exportPalette([[1, 0, 0]], null, "svg", name).match(/<title>(.*)<\/title>/s)[1];
  for (const bad of ["a\ufffeb", "a\uffffb", "a\ud800b", "a\udc00b", "a\x01\x0b\x1fb"]) assert.equal(title(bad), "ab");
  assert.equal(title("a🎨b"), "a🎨b");
  assert.equal(title("a<&>b"), "a&lt;&amp;&gt;b");
});
