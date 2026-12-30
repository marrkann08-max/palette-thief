// Palette names that are not identifiers, and negative transport costs: the JS library must give Python's answer.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as P from "../src/palette.js";

const cs = [[1, 0, 0], [0, 0.5, 1]], sh = [0.6, 0.4];
const css = (name) => `:root {\n  --${name}-1: #ff0000;\n  --${name}-2: #0080ff;\n}\n`;

test("CSS and SCSS names are slugged as export._slug", () => {
  assert.equal(P.exportPalette(cs, sh, "css", "My Brand!"), css("My-Brand-"));
  assert.equal(P.exportPalette(cs, sh, "css", "x}y{z;"), css("x-y-z-"));     // cannot close the rule or inject one
  assert.equal(P.exportPalette(cs, sh, "css", "日本"), css("palette"));       // nothing usable left
  assert.equal(P.exportPalette(cs, sh, "css", "brand_2"), css("brand_2"));   // identifiers kept as they are
});

test("an SCSS name never starts with a digit", () => {
  assert.equal(P.exportPalette(cs, sh, "scss", "9lives"), "$palette-9lives-1: #ff0000;\n$palette-9lives-2: #0080ff;\n");
});

test("the GPL Name: header stays on one line", () => {
  const gpl = P.exportPalette(cs, sh, "gpl", "a\nb\tc\u2028");
  assert.equal(gpl.split("\n")[1], "Name: a b c");
  assert.equal(gpl.split("\n").length, 7);
});

test("Sinkhorn with negative costs minimises, as core._sinkhorn", () => {
  const plan = Array.from(P.transportPlan([0.5, 0.5], [0.3, 0.7], [-5, -1, -2, -4], { method: "sinkhorn" }));
  const exact = Array.from(P.transportPlan([0.5, 0.5], [0.3, 0.7], [-5, -1, -2, -4]));
  plan.forEach((v, i) => assert.ok(Math.abs(v - exact[i]) < 1e-3, `${plan} vs ${exact}`));
  assert.ok(Math.abs(plan[0] - 0.3) < 1e-3 && Math.abs(plan[3] - 0.5) < 1e-3);
});

test("8-bit codes round halves to even, as Python's round", () => {
  assert.equal(P.exportPalette([[0.3, 0.7, 0.1]], [1], "hex"), "#4cb21a\n");   // 76.5 -> 76, 178.5 -> 178, 25.5 -> 26
});

test("the json export writes a whole-number share as Python does (1.0)", () => {
  assert.match(P.exportPalette([[1, 0, 0]], [1], "json", "x"), /"share": 1\.0\n/);
});
