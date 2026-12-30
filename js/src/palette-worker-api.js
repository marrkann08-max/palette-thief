// The worker side of palette-async.js: runs palette.js's functions off the main thread, in a browser Web Worker
// (a module worker) or a Node worker_threads Worker. Each request is { id, fn, args }; the answer is
// { id, result } or { id, error }, after a { id, progress } note when the work starts. Typed arrays in a result
// are transferred back, not copied. Not meant to be used on its own: see palette-async.js.
import * as P from "./palette.js";

const FUNCTIONS = new Set(Object.keys(P).filter((k) => typeof P[k] === "function"));

const node = typeof process !== "undefined" && !!process.versions?.node && typeof WorkerGlobalScope === "undefined";
let post, listen;
if (node) {
  const { parentPort } = await import("node:worker_threads");
  post = (msg, transfer) => parentPort.postMessage(msg, transfer);
  listen = (fn) => parentPort.on("message", fn);
} else {
  post = (msg, transfer) => self.postMessage(msg, transfer);
  listen = (fn) => self.addEventListener("message", (e) => fn(e.data));
}

/** Every typed array in a result, each given a buffer of its own (so it can be transferred whole). */
function ownBuffers(value, out, depth = 0) {
  if (ArrayBuffer.isView(value)) {
    const own = value.byteOffset === 0 && value.byteLength === value.buffer.byteLength && value.buffer instanceof ArrayBuffer;
    const v = own ? value : value.slice();   // a view into a larger buffer (WebAssembly memory) is copied out of it
    out.add(v.buffer);
    return v;
  }
  if (depth > 3 || value === null || typeof value !== "object") return value;
  if (Array.isArray(value)) return value.map((x) => ownBuffers(x, out, depth + 1));
  if (Object.getPrototypeOf(value) !== Object.prototype) return value;
  const copy = {};
  for (const [k, v] of Object.entries(value)) copy[k] = ownBuffers(v, out, depth + 1);
  return copy;
}

function reply(id, result) {
  const buffers = new Set();
  const out = ownBuffers(result, buffers);
  try {
    post({ id, result: out }, [...buffers]);
  } catch {
    post({ id, result: out });   // a buffer that cannot be detached is copied instead
  }
}

listen((msg) => {
  const { id, fn, args } = msg || {};
  if (typeof id !== "number") return;
  if (!FUNCTIONS.has(fn)) {
    post({ id, error: { name: "TypeError", message: `palette.js has no function ${JSON.stringify(fn)}` } });
    return;
  }
  post({ id, progress: { stage: "running" } });
  let result;
  try {
    result = P[fn](...(args || []));
  } catch (err) {
    post({ id, error: { name: err?.name || "Error", message: String(err?.message ?? err) } });
    return;
  }
  reply(id, result);
});
