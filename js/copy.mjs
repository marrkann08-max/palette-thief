// The package ships the same files the browser demo runs (docs/palette.js and its WebAssembly kernels), which the
// Python tests check, and the promise-based worker API around them (docs/palette-async.js).
import { copyFileSync } from "node:fs";
for (const f of ["palette.js", "palette-wasm.js", "palette.wasm", "palette-async.js", "palette-worker-api.js"]) copyFileSync(new URL(`../docs/${f}`, import.meta.url), new URL(`./${f}`, import.meta.url));
copyFileSync(new URL("../LICENSE", import.meta.url), new URL("./LICENSE", import.meta.url));
