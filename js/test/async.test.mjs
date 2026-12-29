// The promise API (palette-async.js) against the synchronous one, plus cancellation, superseding and crashes.
// Run from js/ after copy.mjs: node --test test/async.test.mjs (part of npm test).
import assert from "node:assert/strict";
import { test, after } from "node:test";
import * as P from "../palette.js";
import { createPaletteWorker, PaletteWorker } from "../palette-async.js";

const fixture = (name) => new URL(`./fixtures/${name}`, import.meta.url);

function picture(w, h, seed = 1) {
  const r = P.rng(seed), rgb = new Float64Array(w * h * 3);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = 3 * (y * w + x), band = Math.floor((4 * x) / w);
      const base = [[0.9, 0.3, 0.1], [0.1, 0.5, 0.8], [0.95, 0.85, 0.3], [0.2, 0.15, 0.3]][band];
      for (let c = 0; c < 3; c++) rgb[i + c] = Math.min(1, Math.max(0, base[c] + 0.1 * (r() - 0.5) + 0.2 * (y / h - 0.5)));
    }
  }
  return rgb;
}

const worker = createPaletteWorker();
after(() => worker.terminate());

test("results equal the synchronous API", async () => {
  const w = 64, h = 48, rgb = picture(w, h);
  const sync = P.palette(rgb, 5);
  assert.deepEqual(await worker.palette(rgb, 5), sync);
  assert.deepEqual(await worker.palette(rgb, "auto", 3), P.palette(rgb, "auto", 3));
  const options = { shares: sync.shares, strength: 0.8 };
  const out = await worker.transfer(rgb, h, w, sync.colours, options);
  assert.ok(out instanceof Float64Array);
  assert.deepEqual(out, P.transfer(rgb, h, w, sync.colours, options));
  assert.deepEqual(await worker.transfer(rgb, h, w, sync.colours, { smooth: false }), P.transfer(rgb, h, w, sync.colours, { smooth: false }));
  assert.deepEqual(await worker.posterise(rgb, sync.colours), P.posterise(rgb, sync.colours));
  assert.equal(await worker.exportPalette(sync.colours, sync.shares, "css", "x"), P.exportPalette(sync.colours, sync.shares, "css", "x"));
  assert.deepEqual(await worker.toAse(sync.colours), P.toAse(sync.colours));
  assert.deepEqual(await worker.call("rgbToLab", [rgb]), P.rgbToLab(rgb));
  const km = await worker.kmeans(P.rgbToLab(rgb), 4, { seed: 2 });
  const want = P.kmeans(P.rgbToLab(rgb), 4, { seed: 2 });
  assert.deepEqual(km.centres, Float64Array.from(want.centres));
  assert.deepEqual(km.labels, Int32Array.from(want.labels));
  assert.equal(km.inertia, want.inertia);
});

test("the plain JavaScript path in the worker gives the same answers", async () => {
  const js = new PaletteWorker();
  try {
    assert.equal(await js.setAcceleration(false), "js");
    const rgb = picture(40, 30);
    const c = P.palette(rgb, 4);
    P.setAcceleration(false);
    const want = P.transfer(rgb, 30, 40, c.colours);
    P.setAcceleration(true);
    assert.deepEqual(await js.transfer(rgb, 30, 40, c.colours), want);
  } finally {
    js.terminate();
  }
});

test("errors from palette.js reject and leave the worker working", async () => {
  await assert.rejects(worker.transfer(picture(8, 8), 8, 8, [[1, 0, 0]], { strength: 5 }), /strength must be between 0 and 1/);
  await assert.rejects(worker.call("noSuchFunction", []), { name: "TypeError" });
  assert.equal((await worker.palette(picture(16, 16), 2)).colours.length, 2);
});

test("progress goes queued, running, done", async () => {
  const stages = [];
  await worker.palette(picture(16, 16), 3, 0, null, 0, [], { onProgress: (p) => stages.push(p.stage) });
  assert.deepEqual(stages, ["queued", "running", "done"]);
});

test("transfer: true moves the input instead of copying it", async () => {
  const rgb = picture(32, 32), copy = rgb.slice();
  const res = await worker.palette(rgb, 3, 0, null, 0, [], { transfer: true });
  assert.equal(rgb.byteLength, 0, "the caller's array is detached");
  assert.deepEqual(res, P.palette(copy, 3));
  const kept = picture(32, 32);
  await worker.palette(kept, 3);
  assert.equal(kept.length, 32 * 32 * 3, "copied by default");
});

test("aborting a running request rejects it and restarts the worker", async () => {
  const big = picture(1600, 1200, 7), small = picture(20, 20);
  const ac = new AbortController();
  let started;
  const running = new Promise((resolve) => { started = resolve; });
  const slow = worker.transfer(big, 1200, 1600, [[1, 0, 0], [0, 0, 1], [0, 1, 0]], {}, {
    signal: ac.signal, onProgress: ({ stage }) => stage === "running" && started(),
  });
  await running;
  const t0 = performance.now();
  ac.abort();
  await assert.rejects(slow, { name: "AbortError" });
  assert.ok(performance.now() - t0 < 200, "the abort does not wait for the work to finish");
  assert.deepEqual(await worker.palette(small, 2), P.palette(small, 2));   // a fresh worker takes over
});

test("aborting a queued request drops it; an already-aborted signal rejects at once", async () => {
  const ac = new AbortController();
  const first = worker.palette(picture(64, 64), 4);
  const second = worker.palette(picture(64, 64), 4, 0, null, 0, [], { signal: ac.signal });
  ac.abort(new Error("changed my mind"));
  await assert.rejects(second, /changed my mind/);
  assert.equal((await first).colours.length, 4);
  await assert.rejects(worker.palette(picture(8, 8), 2, 0, null, 0, [], { signal: AbortSignal.abort() }), { name: "AbortError" });
});

test("a newer request with the same key supersedes the older one", async () => {
  const rgb = picture(200, 150);
  const seen = [];
  const requests = [0.2, 0.5, 0.9].map((strength) =>
    worker.transfer(rgb, 150, 200, [[1, 0, 0], [0, 0, 1]], { strength }, { key: "preview" }).then((r) => { seen.push(strength); return r; }));
  const results = await Promise.allSettled(requests);
  assert.deepEqual(results.map((r) => r.status), ["rejected", "rejected", "fulfilled"]);
  assert.equal(results[0].reason.name, "AbortError");
  assert.deepEqual(seen, [0.9]);
  assert.deepEqual(results[2].value, P.transfer(rgb, 150, 200, [[1, 0, 0], [0, 0, 1]], { strength: 0.9 }));
});

test("stale answers are ignored", async () => {
  const w = new PaletteWorker({ url: fixture("stale-worker.mjs") });
  try {
    assert.equal(await w.call("echo", ["fresh"]), "fresh");
    assert.equal(await w.call("echo", ["again"]), "again");
  } finally {
    w.terminate();
  }
});

test("a crashing worker rejects cleanly and the next request gets a new worker", async () => {
  const w = new PaletteWorker({ url: fixture("crash-worker.mjs") });
  try {
    await assert.rejects(w.call("throw", []), /palette worker crashed: boom/);
    await assert.rejects(w.call("exit", []), /palette worker crashed.*exit code 3/);
    const both = await Promise.allSettled([w.call("throw", []), w.call("exit", [])]);
    assert.deepEqual(both.map((r) => r.status), ["rejected", "rejected"]);
    assert.equal(w.pending, 0);
  } finally {
    w.terminate();
  }
});

test("terminate rejects everything pending", async () => {
  const w = new PaletteWorker();
  const a = w.palette(picture(300, 300), 6), b = w.palette(picture(10, 10), 2);
  w.terminate();
  await assert.rejects(a, { name: "AbortError" });
  await assert.rejects(b, { name: "AbortError" });
  assert.equal((await w.palette(picture(10, 10), 2)).colours.length, 2);   // usable again
  w.terminate();
});
