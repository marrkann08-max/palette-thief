// A quick check that the packaged module works on its own.
import assert from "node:assert/strict";
import * as P from "./palette.js";

const w = 40, h = 30, rgb = new Float64Array(w * h * 3);
for (let i = 0; i < w * h; i++) rgb.set(i % w < 20 ? [0.9, 0.2, 0.1] : [0.1, 0.3, 0.8], 3 * i);
const { colours, shares } = P.palette(rgb, "auto");
assert.equal(colours.length, 2);
assert.ok(Math.abs(shares[0] + shares[1] - 1) < 1e-9);
const out = P.transfer(rgb, h, w, [[0.95, 0.85, 0.3], [0.2, 0.1, 0.3]]);
assert.equal(out.length, rgb.length);
assert.ok(P.contrastRatio([0, 0, 0], [1, 1, 1]) > 20.99);
assert.equal(P.toHex([1, 0, 0]), "#ff0000");
assert.equal(new TextDecoder().decode(P.toAse(colours).slice(0, 4)), "ASEF");
console.log("palette-thief (npm) ok:", colours.map(P.toHex).join(" "));
