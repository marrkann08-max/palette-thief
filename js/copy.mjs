// The package ships the library from src/ (the same code the browser app runs: sync-docs.mjs copies it into docs/),
// at the top of the package, where package.json's exports map points. The copies here are not committed.
import { copyFileSync } from "node:fs";
for (const f of ["palette.js", "palette-wasm.js", "palette.wasm", "palette-async.js", "palette-worker-api.js"]) copyFileSync(new URL(`./src/${f}`, import.meta.url), new URL(`./${f}`, import.meta.url));
copyFileSync(new URL("../LICENSE", import.meta.url), new URL("./LICENSE", import.meta.url));
