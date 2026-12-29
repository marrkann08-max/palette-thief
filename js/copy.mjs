// The package ships the same file the browser demo runs (docs/palette.js), which the Python tests check.
import { copyFileSync } from "node:fs";
copyFileSync(new URL("../docs/palette.js", import.meta.url), new URL("./palette.js", import.meta.url));
copyFileSync(new URL("../LICENSE", import.meta.url), new URL("./LICENSE", import.meta.url));
