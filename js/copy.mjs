// The package ships the library from src/ (the same code the browser app runs: sync-docs.mjs copies it into docs/),
// at the top of the package, where package.json's exports map points. The copies here are not committed.
import { copyFileSync, mkdirSync, readdirSync, rmSync } from "node:fs";
for (const f of ["palette.js", "palette-wasm.js", "palette.wasm", "palette-async.js", "palette-worker-api.js"]) copyFileSync(new URL(`./src/${f}`, import.meta.url), new URL(`./${f}`, import.meta.url));
rmSync(new URL("./lib", import.meta.url), { recursive: true, force: true });   // no module left over from an older copy
mkdirSync(new URL("./lib", import.meta.url));
for (const f of readdirSync(new URL("./src/lib", import.meta.url))) copyFileSync(new URL(`./src/lib/${f}`, import.meta.url), new URL(`./lib/${f}`, import.meta.url));
copyFileSync(new URL("../LICENSE", import.meta.url), new URL("./LICENSE", import.meta.url));
