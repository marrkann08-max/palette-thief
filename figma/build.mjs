// Builds the Figma plugin's ui.html: the interface (src/ui.html, src/ui.js) with the JavaScript engine (js/src/)
// inlined, because a Figma plugin's interface must be one HTML file and its engine must not be fetched from the
// network (the plugin works offline and never sends a picture anywhere).
//
//   node figma/build.mjs           write figma/ui.html and figma/code.js
//   node figma/build.mjs --check   fail if they are not what the sources give (run by the tests)
//
// The engine's modules use only named imports and `export function / const / class`, so they are bundled by
// wrapping each in a function scope, in dependency order, with its imports read from the modules before it.
// No bundler and no dependency: anything else in a module is an error here, not a silent miss.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..");
const ENTRY = resolve(ROOT, "js/src/palette.js");

const IDENT = /^[A-Za-z_$][\w$]*/;
// Read with Unix line endings: Git on Windows may check files out with CRLF, and the built files must not depend on it.
const read = (path) => readFileSync(path, "utf8").replace(/\r\n/g, "\n");

// The names a `const a = 1, b = (x, y) => x;` declaration declares: the identifier before each top-level comma.
function declared(src, start) {
  const names = [];
  let depth = 0, i = start, expectName = true, quote = null;
  for (; i < src.length; i++) {
    const c = src[i];
    if (quote) { if (c === "\\") i++; else if (c === quote) quote = null; continue; }
    if (expectName && /\S/.test(c)) {
      const m = IDENT.exec(src.slice(i));
      if (!m) throw new Error(`cannot read an exported name at ${src.slice(i, i + 40)}`);
      names.push(m[0]); i += m[0].length - 1; expectName = false; continue;
    }
    if (c === '"' || c === "'" || c === "`") quote = c;
    else if ("([{".includes(c)) depth++;
    else if (")]}".includes(c)) depth--;
    else if (depth === 0 && c === ",") expectName = true;
    else if (depth === 0 && c === ";") break;   // the engine ends every statement with one (the tests check the names)
  }
  return names;
}

function bundle(entry) {
  const modules = new Map();   // path -> { id, deps, body, exports: [[name, expression]] }
  const order = [];
  const id = (path) => "__m_" + relative(ROOT, path).replace(/[^A-Za-z0-9]/g, "_");
  const visit = (path, stack = []) => {
    if (modules.has(path)) return;
    if (stack.includes(path)) throw new Error(`import cycle: ${[...stack, path].map((p) => relative(ROOT, p)).join(" -> ")}`);
    let src = read(path);
    const deps = [], exports = [];
    const dep = (spec) => {
      if (!spec.startsWith(".")) throw new Error(`${relative(ROOT, path)}: only relative imports can be bundled, not ${spec}`);
      const p = resolve(dirname(path), spec);
      deps.push(p);
      return p;
    };
    src = src.replace(/^import\s*\{([^}]*)\}\s*from\s*"([^"]+)";?/gm, (_, names, spec) =>
      `const { ${names.replace(/\s+as\s+/g, ": ").trim()} } = ${id(dep(spec))};`);
    src = src.replace(/^export\s*\{([^}]*)\}\s*from\s*"([^"]+)";?/gm, (_, names, spec) => {
      const from = id(dep(spec));
      for (const part of names.split(",").map((s) => s.trim()).filter(Boolean)) {
        const [name, as = name] = part.split(/\s+as\s+/);
        exports.push([as, `${from}.${name}`]);
      }
      return "";
    });
    src = src.replace(/^export\s+((?:async\s+)?function\*?|class)\s+([A-Za-z_$][\w$]*)/gm, (_, kw, name) => {
      exports.push([name, name]);
      return `${kw} ${name}`;
    });
    src = src.replace(/^export\s+(const|let|var)\s+/gm, (m, kw, offset, whole) => {
      for (const name of declared(whole, offset + m.length)) exports.push([name, name]);
      return `${kw} `;
    });
    const left = /^\s*(import|export)\b.*$/m.exec(src);
    if (left) throw new Error(`${relative(ROOT, path)}: cannot bundle "${left[0].trim()}"`);
    modules.set(path, { id: id(path), deps, body: src, exports });
    for (const d of deps) visit(d, [...stack, path]);
    order.push(path);
  };
  visit(entry);
  const seen = new Set(), sorted = [];
  const place = (p) => { if (seen.has(p)) return; seen.add(p); modules.get(p).deps.forEach(place); sorted.push(p); };
  order.forEach(place);
  return sorted.map((p) => {
    const m = modules.get(p);
    return `// ---- ${relative(ROOT, p).replace(/\\/g, "/")}\nconst ${m.id} = (() => {\n${m.body}\nreturn { ${m.exports.map(([n, e]) => `${n}: ${e}`).join(", ")} };\n})();`;
  }).join("\n\n") + `\nconst PaletteThief = ${modules.get(entry).id};\n`;
}

function build() {
  const engine = bundle(ENTRY);
  const ui = read(resolve(HERE, "src/ui.js"));
  const template = read(resolve(HERE, "src/ui.html"));
  if (!template.includes("/*ENGINE_AND_UI*/")) throw new Error("src/ui.html has no /*ENGINE_AND_UI*/ placeholder");
  // A "</script" inside the inlined code would end the script element early.
  const code = (engine + "\n" + ui).replace(/<\/script/gi, "<\\/script");
  const note = "<!-- Built by figma/build.mjs from figma/src/ and js/src/: edit those, then run node figma/build.mjs. -->\n";
  return {
    "ui.html": note + template.replace("/*ENGINE_AND_UI*/", () => code),
    "code.js": "// Built by figma/build.mjs from figma/src/code.js: edit that, then run node figma/build.mjs.\n"
      + read(resolve(HERE, "src/code.js")),
  };
}

export { build, bundle, ENTRY, read };

// Run as a script (not when the tests import it).
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const out = build();
  if (process.argv.includes("--check")) {
    const stale = Object.entries(out).filter(([f, text]) => {
      try { return read(resolve(HERE, f)) !== text; } catch { return true; }
    }).map(([f]) => f);
    if (stale.length) {
      console.error(`figma/${stale.join(", figma/")} out of date: run node figma/build.mjs`);
      process.exit(1);
    }
    console.log("ok: figma/ui.html and figma/code.js match their sources");
  } else {
    for (const [f, text] of Object.entries(out)) writeFileSync(resolve(HERE, f), text);
    console.log(`wrote figma/ui.html (${Math.round(out["ui.html"].length / 1024)} KB) and figma/code.js`);
  }
}
