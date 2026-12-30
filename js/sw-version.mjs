// Writes docs/sw.js's VERSION: a hash of the files its offline cache holds, so each release gets a new cache.
//   node js/sw-version.mjs           update it
//   node js/sw-version.mjs --check   fail if it is out of date (part of `npm test`)
// Text files are hashed with LF line endings, so a Windows checkout gives the same hash as CI.
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { SITE_FILES } from "./sync-docs.mjs";

const docs = (p) => fileURLToPath(new URL(`../docs/${p}`, import.meta.url));
const sw = readFileSync(docs("sw.js"), "utf8");
const shell = JSON.parse(`[${/const SHELL = \[([^\]]*)\]/.exec(sw)[1].replace(/,\s*$/, "")}]`.replace(/\s+/g, " "));
// The library's files the site imports (js/sync-docs.mjs copies them) must all be cached, or the app breaks offline.
const uncached = SITE_FILES.filter((f) => !shell.includes(f));
if (uncached.length) {
  console.error(`docs/sw.js SHELL is missing ${uncached.join(", ")}: add them, then run node js/sw-version.mjs`);
  process.exit(1);
}
const hash = createHash("sha256");
for (const f of shell.map((p) => (p === "./" ? "index.html" : p)).sort()) {
  let bytes = readFileSync(docs(f));
  if (/\.(html|js|mjs|json|webmanifest|svg|css)$/.test(f)) bytes = Buffer.from(bytes.toString("utf8").replace(/\r\n/g, "\n"));
  hash.update(f).update("\0").update(bytes).update("\0");
}
const version = hash.digest("hex").slice(0, 16);
const current = /const VERSION = "([0-9a-f]+)";/.exec(sw)[1];
if (process.argv.includes("--check")) {
  if (current !== version) {
    console.error(`docs/sw.js VERSION is ${current} but the cached files hash to ${version}: run node js/sw-version.mjs`);
    process.exit(1);
  }
  console.log(`ok: service worker version ${version} matches its files`);
} else if (current !== version) {
  writeFileSync(docs("sw.js"), sw.replace(`const VERSION = "${current}";`, `const VERSION = "${version}";`));
  console.log(`docs/sw.js VERSION ${current} -> ${version}`);
} else {
  console.log(`docs/sw.js VERSION ${version} is up to date`);
}
