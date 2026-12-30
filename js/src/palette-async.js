// palette-thief/async: palette.js's functions as promises, run in a worker so a page (or a Node server) stays
// responsive. In browsers the work runs in a module Web Worker, in Node in a worker_threads Worker; the answers
// are the same as palette.js gives on the main thread.
//
//   import { createPaletteWorker } from "palette-thief/async";
//   const worker = createPaletteWorker();
//   const { colours, shares } = await worker.palette(rgb, 6);
//   const out = await worker.transfer(rgb, h, w, colours, { shares }, { signal, onProgress, key: "preview" });
//   worker.terminate();
//
// Each method takes the synchronous function's arguments, then optionally one more object of controls:
//   signal      an AbortSignal: aborting rejects the promise with an AbortError. A request still waiting its turn
//               is dropped; one already running is stopped by terminating the worker, and the next request
//               starts a fresh one.
//   onProgress  called with { stage } as the request moves: "queued", "running", then "done" (or "failed",
//               "aborted"). palette.js's functions run to the end once started, so there is no finer progress.
//   transfer    true to move the typed arrays among the arguments to the worker instead of copying them (the
//               caller's arrays are then detached: empty). Results always come back transferred, not copied.
//   key         a name for a stream of requests, such as "preview" while a slider moves: a new request with the
//               same key aborts the one before it, so a late answer never replaces a newer one.
// Requests run one at a time, in order. Every request has an id, and an answer is only accepted from the worker
// running it, under its id: answers from a stopped worker or for an abandoned request are ignored.

const NODE = typeof process !== "undefined" && !!process.versions?.node && typeof window === "undefined";

/** How many arguments each function takes before the trailing controls object. */
export const ARITY = Object.freeze({
  rgbToLab: 1, labToRgb: 2, kmeans: 3, samplePixels: 4, palette: 6, chooseK: 3, colourMask: 4, posterise: 2, boxMean: 5,
  transportPlan: 4, transfer: 5, exportPalette: 4, toAse: 2, harmonies: 1, readable: 4, contrastRatio: 2, bestContrast: 1,
  setAcceleration: 1, acceleration: 0,
});

function abortError(signal, message = "The operation was aborted.") {
  if (signal?.reason !== undefined) return signal.reason;
  return new DOMException(message, "AbortError");
}

function buffersOf(value, out = new Set(), depth = 0) {
  if (ArrayBuffer.isView(value)) {
    if (value.buffer instanceof ArrayBuffer) out.add(value.buffer);
  } else if (value instanceof ArrayBuffer) {
    out.add(value);
  } else if (value && typeof value === "object" && depth < 3) {
    for (const v of Array.isArray(value) ? value : Object.values(value)) buffersOf(v, out, depth + 1);
  }
  return out;
}

/** Start a worker running palette-worker-api.js (or `url`), and connect its events. */
async function spawn(url, handlers) {
  if (NODE) {
    const { Worker } = await import("node:worker_threads");
    const w = new Worker(url ?? new URL("./palette-worker-api.js", import.meta.url));
    w.on("message", handlers.message);
    w.on("error", (err) => handlers.crash(err));
    w.on("messageerror", (err) => handlers.crash(err));
    w.on("exit", (code) => handlers.crash(new Error(`the palette worker stopped (exit code ${code})`)));
    return { post: (m, t) => w.postMessage(m, t), stop: () => w.terminate(), ref: () => w.ref(), unref: () => w.unref() };
  }
  const w = url ? new Worker(url, { type: "module" }) : new Worker(new URL("./palette-worker-api.js", import.meta.url), { type: "module" });
  w.onmessage = (e) => handlers.message(e.data);
  w.onerror = (e) => { e.preventDefault?.(); handlers.crash(new Error(e.message || "the palette worker failed")); };
  w.onmessageerror = () => handlers.crash(new Error("a message from the palette worker could not be read"));
  return { post: (m, t) => w.postMessage(m, t), stop: () => w.terminate(), ref() {}, unref() {} };
}

export class PaletteWorker {
  #url;
  #worker = null;     // the current worker (a promise while it starts), or null: started on demand
  #queue = [];        // requests waiting their turn
  #running = null;    // the request the worker is working on
  #keys = new Map();  // key -> its latest request
  #nextId = 1;

  /** `url`: a worker script other than palette-worker-api.js (it must speak the same messages). */
  constructor({ url } = {}) {
    this.#url = url;
  }

  /** Run `fn` (a palette.js function name) with `args` in the worker. */
  call(fn, args = [], { signal, onProgress, transfer = false, key } = {}) {
    if (signal?.aborted) return Promise.reject(abortError(signal));
    return new Promise((resolve, reject) => {
      const job = { id: this.#nextId++, fn, args, onProgress, transfer, key, signal, resolve, reject, settled: false };
      if (key !== undefined) {
        const before = this.#keys.get(key);
        if (before) this.#abort(before, new DOMException(`superseded by a newer "${key}" request`, "AbortError"));
        this.#keys.set(key, job);
      }
      if (signal) {
        job.onAbort = () => this.#abort(job, abortError(signal));
        signal.addEventListener("abort", job.onAbort, { once: true });
      }
      this.#queue.push(job);
      this.#note(job, "queued");
      this.#pump();
    });
  }

  /** Stop the worker and reject every request not yet answered. The next call starts a new worker. */
  terminate() {
    const pending = [...(this.#running ? [this.#running] : []), ...this.#queue];
    this.#queue = [];
    this.#running = null;
    this.#stop();
    for (const job of pending) this.#settle(job, "aborted", null, new DOMException("the palette worker was terminated", "AbortError"));
  }

  /** How many requests are running or waiting. */
  get pending() {
    return this.#queue.length + (this.#running ? 1 : 0);
  }

  #note(job, stage) {
    try { job.onProgress?.({ id: job.id, stage }); } catch { /* a progress callback's error is the caller's own */ }
  }

  #settle(job, stage, value, error) {
    if (job.settled) return false;
    job.settled = true;
    if (job.signal && job.onAbort) job.signal.removeEventListener("abort", job.onAbort);
    if (job.key !== undefined && this.#keys.get(job.key) === job) this.#keys.delete(job.key);
    this.#note(job, stage);
    if (error) job.reject(error);
    else job.resolve(value);
    return true;
  }

  #abort(job, reason) {
    if (job.settled) return;
    const i = this.#queue.indexOf(job);
    if (i >= 0) this.#queue.splice(i, 1);
    if (this.#running === job) {   // its work can't be interrupted: stop the worker, and carry on with a new one
      this.#running = null;
      this.#stop();
      queueMicrotask(() => this.#pump());
    }
    this.#settle(job, "aborted", null, reason);
  }

  #stop() {
    const w = this.#worker;
    this.#worker = null;
    if (w) Promise.resolve(w).then((h) => h.stop(), () => {});
  }

  #start() {
    const handlers = {
      message: (msg) => this.#message(started, msg),
      crash: (err) => this.#crash(started, err),
    };
    const started = spawn(this.#url, handlers);
    this.#worker = started;
    return started;
  }

  async #pump() {
    if (this.#running || this.#queue.length === 0) {
      if (!this.#running && this.#worker) Promise.resolve(this.#worker).then((h) => h.unref(), () => {});   // idle: don't keep Node alive
      return;
    }
    const job = this.#queue.shift();
    this.#running = job;
    const started = this.#worker ?? this.#start();
    let handle;
    try {
      handle = await started;
    } catch (err) {
      if (this.#worker === started) this.#worker = null;
      if (this.#running === job) {
        this.#running = null;
        this.#settle(job, "failed", null, new Error(`could not start the palette worker: ${err?.message ?? err}`));
        this.#pump();
      }
      return;
    }
    if (this.#running !== job || this.#worker !== started) return;   // aborted while the worker started
    handle.ref();
    const transfer = job.transfer ? [...buffersOf(job.args)] : [];
    try {
      handle.post({ id: job.id, fn: job.fn, args: job.args }, transfer);
    } catch (err) {   // arguments that can't be sent to a worker (functions, say)
      this.#running = null;
      this.#settle(job, "failed", null, err);
      this.#pump();
    }
  }

  #message(from, msg) {
    const job = this.#running;
    if (from !== this.#worker || !job || !msg || msg.id !== job.id) return;   // a stale answer: ignore it
    if (msg.progress) { this.#note(job, msg.progress.stage); return; }
    this.#running = null;
    if (msg.error) {
      const err = new Error(msg.error.message);
      err.name = msg.error.name || "Error";
      this.#settle(job, "failed", null, err);
    } else {
      this.#settle(job, "done", msg.result, null);
    }
    this.#pump();
  }

  #crash(from, err) {
    if (from !== this.#worker) return;   // a worker already stopped on purpose
    this.#worker = null;
    Promise.resolve(from).then((h) => h.stop(), () => {});
    const job = this.#running;
    this.#running = null;
    if (job) {
      const e = new Error(`the palette worker crashed: ${err?.message ?? err}`, { cause: err });
      this.#settle(job, "failed", null, e);
    }
    this.#pump();
  }
}

for (const [name, n] of Object.entries(ARITY)) {
  Object.defineProperty(PaletteWorker.prototype, name, {
    value: function (...args) {
      return this.call(name, args.slice(0, n), args.length > n ? args[n] ?? {} : {});
    },
    writable: true,
    configurable: true,
  });
}

/** A new worker-backed palette.js. Call `terminate()` when done (in Node, an idle worker doesn't keep the program running). */
export function createPaletteWorker(options = {}) {
  return new PaletteWorker(options);
}
