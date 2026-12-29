// Unit tests for the browser app's plain modules (docs/pool.js, history.js, settings.js) and readable()'s guarantees.
// Run from a source checkout: node js/app.test.mjs (part of `npm test`).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as P from "./palette.js";   // copied from docs/ by copy.mjs

// docs/ has no package.json, so Node 18 would read its .js files as CommonJS: import them from their source instead.
const load = (name) => import("data:text/javascript;base64," +
  Buffer.from(readFileSync(new URL(`../docs/${name}`, import.meta.url))).toString("base64"));
const { Pool, Latest, AbortError } = await load("pool.js");
const { History } = await load("history.js");
const S = await load("settings.js");

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const tick = () => new Promise((r) => setTimeout(r, 0));

// ---------- a stand-in Worker ----------
class FakeWorker {
  static all = [];
  constructor() { this.sent = []; this.terminated = false; FakeWorker.all.push(this); }
  postMessage(msg) { if (this.terminated) throw new Error("posted to a terminated worker"); this.sent.push(msg); }
  terminate() { this.terminated = true; }
  reply(data) { this.onmessage?.({ data }); }
  last() { return this.sent[this.sent.length - 1]; }
}
const newPool = () => { FakeWorker.all = []; return new Pool(() => new FakeWorker()); };

test("one job at a time per lane, answers matched by id", async () => {
  const pool = newPool();
  const a = pool.run("x", { n: 1 }), b = pool.run("x", { n: 2 });
  const w = FakeWorker.all[0];
  assert.equal(w.sent.length, 1);
  w.reply({ id: w.last().id, result: "one" });
  assert.equal(await a, "one");
  assert.equal(w.sent.length, 2);
  w.reply({ id: w.last().id, result: "two" });
  assert.equal(await b, "two");
});

test("lanes run side by side on their own workers", async () => {
  const pool = newPool();
  pool.run("a", {}); pool.run("b", {});
  assert.equal(FakeWorker.all.length, 2);
});

test("pixels are copied, so the caller keeps them", async () => {
  const pool = newPool();
  const px = new Uint8ClampedArray([1, 2, 3, 4]);
  pool.run("x", {}, { rgba: px });
  const msg = FakeWorker.all[0].last();
  assert.notEqual(msg.rgba, px.buffer);
  assert.deepEqual([...new Uint8ClampedArray(msg.rgba)], [1, 2, 3, 4]);
});

test("a newer job with the same key drops queued ones and stops the running one", async () => {
  const pool = newPool();
  const old = pool.run("x", { n: 1 }, { key: "repaint" });
  const other = pool.run("x", { n: 2 }, { key: "palette" });
  const queued = pool.run("x", { n: 3 }, { key: "repaint" });   // drops nothing running yet? it supersedes `old`
  await assert.rejects(old, AbortError);
  assert.ok(FakeWorker.all[0].terminated, "the busy worker is stopped");
  const w2 = FakeWorker.all[1];
  assert.equal(w2.last().job.n, 2, "the other key's job still runs, on a fresh worker");
  w2.reply({ id: w2.last().id, result: "palette" });
  assert.equal(await other, "palette");
  w2.reply({ id: w2.last().id, result: "newest" });
  assert.equal(await queued, "newest");
});

test("a late answer from a stopped worker is ignored", async () => {
  const pool = newPool();
  const first = pool.run("x", {}, { key: "k" });
  const w1 = FakeWorker.all[0], id1 = w1.last().id;
  const second = pool.run("x", {}, { key: "k" });
  await assert.rejects(first, AbortError);
  w1.reply({ id: id1, result: "stale" });
  const w2 = FakeWorker.all[1];
  w2.reply({ id: w2.last().id, result: "fresh" });
  assert.equal(await second, "fresh");
});

test("cancel rejects running and queued jobs on the lanes named", async () => {
  const pool = newPool();
  const a = pool.run("x", {}), b = pool.run("x", {}), c = pool.run("y", {});
  pool.cancel("x");
  await assert.rejects(a, (e) => e.name === "AbortError" && e.message === "Cancelled.");
  await assert.rejects(b, AbortError);
  assert.equal(pool.busy("y"), true);
  const wy = FakeWorker.all[1];
  wy.reply({ id: wy.last().id, result: 1 });
  assert.equal(await c, 1);
});

for (const [name, crash] of [
  ["an error event", (w) => w.onerror({ message: "Uncaught Error: boom", preventDefault() {} })],
  ["a message error", (w) => w.onmessageerror({})],
  ["a fatal message from the worker", (w) => w.reply({ fatal: "a message couldn't be read" })],
]) {
  test(`${name} rejects every pending job and the next job gets a new worker`, async () => {
    const pool = newPool();
    const a = pool.run("x", {}), b = pool.run("x", {});
    const w1 = FakeWorker.all[0];
    crash(w1);
    await assert.rejects(a, (e) => e.name === "WorkerError" && /stopped unexpectedly/.test(e.message));
    await assert.rejects(b, (e) => e.name === "WorkerError");
    assert.ok(w1.terminated);
    const c = pool.run("x", {});
    const w2 = FakeWorker.all[1];
    assert.ok(w2 && w2 !== w1);
    w2.reply({ id: w2.last().id, result: "ok" });
    assert.equal(await c, "ok");
  });
}

test("a worker that can't be created rejects the job instead of hanging", async () => {
  const pool = new Pool(() => { throw new Error("no workers here"); });
  await assert.rejects(pool.run("x", {}), /no workers here/);
});

test("errors reported by the worker reject only that job", async () => {
  const pool = newPool();
  const a = pool.run("x", {}), b = pool.run("x", {});
  const w = FakeWorker.all[0];
  w.reply({ id: w.last().id, error: "That file couldn't be read as a picture." });
  await assert.rejects(a, /couldn't be read/);
  w.reply({ id: w.last().id, result: 2 });
  assert.equal(await b, 2);
});

test("progress goes to the job's onProgress", async () => {
  const pool = newPool(), seen = [];
  const a = pool.run("x", {}, { onProgress: (p) => seen.push(p.stage) });
  const w = FakeWorker.all[0], id = w.last().id;
  w.reply({ id, progress: { stage: "Reading", value: 0.1 } });
  w.reply({ id, progress: { stage: "Painting", value: 0.5 } });
  w.reply({ id, result: "done" });
  assert.equal(await a, "done");
  assert.deepEqual(seen, ["Reading", "Painting"]);
});

test("Latest: only the newest claim is fresh", () => {
  const l = new Latest();
  const a = l.claim("p"), b = l.claim("p"), c = l.claim("q");
  assert.equal(a(), false);
  assert.equal(b(), true);
  assert.equal(c(), true);
});

// ---------- history ----------
test("undo and redo walk the snapshots; a new step drops the redo branch", () => {
  const h = new History();
  h.push({ label: "a", v: 1 }); h.push({ label: "b", v: 2 }); h.push({ label: "c", v: 3 });
  assert.equal(h.push({ label: "same", v: 3 }), false, "unchanged state is not a step");
  assert.equal(h.undoLabel, "c");
  assert.deepEqual(h.undo(), { v: 2 });
  assert.deepEqual(h.undo(), { v: 1 });
  assert.equal(h.undo(), null);
  assert.deepEqual(h.redo(), { v: 2 });
  h.push({ label: "d", v: 4 });
  assert.equal(h.canRedo, false);
  assert.deepEqual(h.undo(), { v: 2 });
});

test("history keeps at most its limit", () => {
  const h = new History(3);
  for (let v = 0; v < 10; v++) h.push({ v });
  let n = 0;
  while (h.undo()) n++;
  assert.equal(n, 2);
});

// ---------- settings ----------
const pal = { colours: [[1, 0, 0], [0.2, 0.4, 0.6]], shares: [0.75, 0.25], locked: [true, false] };
const opts = { k: 6, auto: false, vivid: 25, mode: "transfer", strength: 80, lightness: 50, match: "sinkhorn", smooth: true,
  region: "pick", tolerance: 20, pick: [0, 1, 0] };

test("settings survive a round trip through JSON", () => {
  const text = JSON.stringify(S.settingsToJSON(pal, opts));
  const got = S.parseImport(text, "x.json");
  assert.equal(got.kind, "settings");
  assert.deepEqual(got.palette.colours, pal.colours);
  assert.deepEqual(got.palette.shares, pal.shares);
  assert.deepEqual(got.palette.locked, pal.locked);
  assert.deepEqual(got.options, opts);
});

test("the app's own palette exports can be loaded back", () => {
  const colours = [[0.1, 0.2, 0.3], [0.9, 0.8, 0.1], [0, 0, 0]], shares = [0.5, 0.3, 0.2];
  const hexes = colours.map(P.toHex);
  for (const fmt of ["json", "gpl", "hex", "css", "scss", "tailwind", "tokens"]) {
    const got = S.parseImport(P.exportPalette(colours, shares, fmt, "brand"), `brand.${fmt}`);
    assert.equal(got.kind, "palette", fmt);
    assert.deepEqual(got.palette.colours.map(P.toHex), hexes, fmt);
  }
  const json = S.parseImport(P.exportPalette(colours, shares, "json", "brand"));
  assert.deepEqual(json.palette.shares.map((s) => Math.round(s * 100) / 100), shares);
  assert.equal(S.parseImport(P.exportPalette(colours, shares, "gpl", "brand")).name, "brand");
});

test("bad files are refused with a reason", () => {
  const bad = [
    ["", /empty/],
    ["{not json", /valid JSON/],
    ["hello", /No colours/],
    [JSON.stringify({ format: "palette-thief-settings", version: 99, palette: [] }), /newer version/],
    [JSON.stringify({ format: "palette-thief-settings", version: 1, palette: [] }), /No colours/],
    [JSON.stringify({ format: "palette-thief-settings", version: 1, palette: [{ rgb: [2, 0, 0] }] }), /0 to 1/],
    [JSON.stringify({ format: "palette-thief-settings", version: 1, palette: [{ rgb: [0, null, 0] }] }), /0 to 1/],
    [JSON.stringify({ format: "palette-thief-settings", version: 1, palette: [{ hex: "#000000", share: -1 }] }), /Shares/],
    [JSON.stringify({ format: "palette-thief-settings", version: 1, palette: [{ hex: "#000000" }], options: { k: 99 } }), /Option "k"/],
    [JSON.stringify({ format: "palette-thief-settings", version: 1, palette: [{ hex: "#000000" }], options: { mode: "x" } }), /Option "mode"/],
    [JSON.stringify({ colours: [{ hex: "#zzzzzz" }] }), /isn't a hex colour/],
    ["GIMP Palette\nName: x\n300 0 0\tbad", /Unreadable/],
    [JSON.stringify({ colours: Array(65).fill({ hex: "#000000" }) }), /Too many/],
  ];
  for (const [text, msg] of bad) assert.throws(() => S.parseImport(text), msg, text.slice(0, 60));
  assert.throws(() => S.checkPalette([[0, 0, 0]], [1, 2]), /1 colours but 2 shares/);
  assert.throws(() => S.checkPalette([[0, 0, 0]], [Infinity]), /finite/);
});

test("unknown options from a newer app are ignored, shares are normalised", () => {
  const got = S.parseImport(JSON.stringify({ format: "palette-thief-settings", version: 1,
    palette: [{ hex: "#ff0000", share: 3 }, { hex: "#00f", share: 1 }], options: { sparkle: true, k: 4 } }));
  assert.deepEqual(got.options, { k: 4 });
  assert.deepEqual(got.palette.shares, [0.75, 0.25]);
  assert.deepEqual(got.palette.colours[1], [0, 0, 1]);
});

// ---------- readable(): checked as exported ----------
test("readable() colours reach the ratio once rounded to hex", () => {
  let seed = 7;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  let impossible = 0;
  for (let n = 0; n < 400; n++) {
    const fg = [rand(), rand(), rand()], bg = [rand(), rand(), rand()];
    for (const ratio of [P.AA_LARGE, P.AA, P.AAA]) {
      const out = P.readable(fg, bg, ratio), hexed = P.round8(out);
      if (P.bestContrast(bg) >= ratio + 0.05) {
        assert.ok(P.contrastRatio(hexed, bg) >= ratio, `${P.toHex(fg)} on ${P.toHex(bg)} at ${ratio}: ${P.contrastRatio(hexed, bg)}`);
      } else if (P.bestContrast(bg) < ratio) {
        impossible++;
        assert.throws(() => P.readable(fg, bg, ratio, { strict: true }), /most any can is/);
        assert.ok(P.contrastRatio(hexed, bg) < ratio);
      }
    }
  }
  assert.ok(impossible > 0, "some targets are impossible");
});

test("a colour that already passes as hex comes back unchanged", () => {
  const c = [0.1234567, 0.2, 0.3];
  assert.deepEqual(P.readable(c, [1, 1, 1], 4.5), c);
});

test("bestContrast is black's or white's contrast", () => {
  assert.equal(P.bestContrast([1, 1, 1]), 21);
  assert.equal(P.bestContrast([0, 0, 0]), 21);
  const grey = [0.47, 0.47, 0.47];
  assert.ok(P.bestContrast(grey) < 7);
  assert.throws(() => P.readable([0.5, 0.5, 0.5], grey, 7, { strict: true }), /no colour reaches 7:1 on this background; the most any can is/);
  assert.throws(() => P.readable([0, 0, 0], grey, 22), /between 1 and 21/);
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; } catch (err) { console.error(`FAIL ${name}\n`, err); process.exitCode = 1; }
  await tick();
}
console.log(`${process.exitCode ? "FAILED" : "ok"}: ${passed} of ${tests.length} app tests passed`);
