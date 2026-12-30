// Version of this page's trial logic and answer format. Bump it when either changes; the analysis
// (benchmarks/study_analysis.py) reads it, and docs/study/PROTOCOL.md describes the format.
const PAGE_VERSION = 3;
const COMPARISONS = 12, ATTENTION = 2, STORE = "palette-thief-study-v3";
// Where a finished run's answers are sent: a Google Form with one long-answer question, and that
// question's field name (entry.<number>, from the form's pre-filled link). Empty: nothing is sent, and the
// page offers the answers to download or copy, as before.
const FORM = { action: "", field: "" };
const $ = (id) => document.getElementById(id);
const data = await (await fetch("study.json")).json();
const ours = data.methods[0], others = data.methods.slice(1);
const rand = (n) => crypto.getRandomValues(new Uint32Array(1))[0] % n;
function shuffle(a) { for (let i = a.length - 1; i > 0; i--) { const j = rand(i + 1); [a[i], a[j]] = [a[j], a[i]]; } return a; }

// A fresh random order each time: each comparison is one photo pair, Palette Thief against one
// other method, on a random side. Every (pair, method) appears at most once. Two attention checks
// (a repaint against the same repaint with its colours inverted) go in at random places after the
// first three comparisons; the expected answer is the one that is not inverted.
function plan() {
  const all = shuffle(data.items.flatMap((item) => others.map((other) => ({ item, other }))));
  const out = all.slice(0, COMPARISONS).map(({ item, other }) => ({
    kind: "comparison", item, pair: rand(2) ? [ours, other] : [other, ours], inverted: null,
  }));
  for (let k = 0; k < ATTENTION; k++) {
    const item = data.items[rand(data.items.length)], m = data.methods[rand(data.methods.length)];
    const at = 3 + rand(out.length - 3 + 1);
    out.splice(at, 0, { kind: "attention", item, pair: [m, m], inverted: rand(2) ? "left" : "right" });
  }
  return out;
}

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join(""));
let trials = [], answers = [], shownAt = 0, ready = false, participant = "", started = "";

async function show(i) {
  ready = false;
  const { item, pair, inverted } = trials[i];
  $("source").src = item.source; $("target").src = item.target;
  $("left").src = item.results[pair[0]]; $("right").src = item.results[pair[1]];
  $("left").classList.toggle("inverted", inverted === "left");
  $("right").classList.toggle("inverted", inverted === "right");
  $("count").textContent = `Comparison ${i + 1} of ${trials.length}`;
  $("bar").style.width = `${(100 * i) / trials.length}%`;
  $("credits").innerHTML = `Photos: ${item.credits.map((c, k) => `<a href="${item.pages[k]}">${c}</a>`).join("; ")}.`;
  // Time from when both repaints are on screen, not from when they were asked for.
  await Promise.all(["left", "right", "source", "target"].map((id) => $(id).decode().catch(() => {})));
  shownAt = performance.now(); ready = true;
  const next = trials[i + 1];   // load the next comparison's pictures early, so it appears at once
  if (next) for (const f of [next.item.source, next.item.target, ...next.pair.map((m) => next.item.results[m])]) new Image().src = f;
}

function answer(choice) {
  if (!ready) return;
  ready = false;
  const i = answers.length, t = trials[i];
  const [a, b] = [...t.pair].sort();
  answers.push({
    trial: i,
    kind: t.kind,
    item: t.item.id,
    trial_id: t.kind === "comparison" ? `${t.item.id}:${a}|${b}` : `${t.item.id}:attention`,
    left: t.pair[0], right: t.pair[1],
    inverted: t.inverted,                                       // attention checks only: the wrong side
    choice,                                                     // "left", "right" or "same"
    chosen: choice === "same" ? null : t.pair[choice === "left" ? 0 : 1],
    rt_ms: Math.round(performance.now() - shownAt),
  });
  localStorage.setItem(STORE, JSON.stringify({ participant, started, answers }));
  if (answers.length < trials.length) show(answers.length); else finish();
}

function exportText() {
  return JSON.stringify({
    study: "palette-thief", format: 2, page_version: PAGE_VERSION, study_version: data.version,
    participant, started, finished: new Date().toISOString(), n_trials: trials.length, answers,
  }, null, 1);
}

function offer(text) {
  $("answers").textContent = text;
  $("download").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    a.download = `palette-thief-study-${JSON.parse(text).participant.slice(0, 8)}.json`; a.click();
  };
  $("copy").onclick = () => navigator.clipboard.writeText(text);
}

// Sends the answers to the form. The form's site does not say whether it worked (a cross-site
// request gets no readable reply), so a run counts as sent once the request has gone out without a
// network error; until then the page tries again each time it is opened.
async function send(text) {
  if (!FORM.action || !FORM.field) { $("sending").hidden = true; $("manual").hidden = false; return; }
  $("sending").textContent = "Sending your answers…";
  try {
    const body = new URLSearchParams({ [FORM.field]: JSON.stringify(JSON.parse(text)) });
    await fetch(FORM.action, { method: "POST", mode: "no-cors", body });
    localStorage.setItem(STORE + "-sent", "1");
    $("sending").textContent = "Your answers have been sent. Thank you, that's everything.";
  } catch {
    $("sending").textContent = "Your answers couldn't be sent just now (no connection?). They'll be sent when you open this page again, or you can download them below.";
    $("manual").hidden = false;
  }
}

function finish() {
  $("trial").hidden = true; $("done").hidden = false;
  const text = exportText();
  localStorage.setItem(STORE + "-done", text);
  offer(text);
  send(text);
}

// One go per browser: someone who has finished gets their answers back instead of a second run, and
// answers that could not be sent are sent now.
const previous = localStorage.getItem(STORE + "-done");
if (previous) {
  $("intro").hidden = true; $("done").hidden = false; offer(previous);
  if (localStorage.getItem(STORE + "-sent")) $("sending").textContent = "Your answers have been sent. Thank you!";
  else send(previous);
}

$("start").onclick = () => {
  participant = newId(); started = new Date().toISOString();
  trials = plan(); answers = []; $("intro").hidden = true; $("trial").hidden = false; show(0);
};
document.querySelectorAll("[data-choice]").forEach((b) => b.addEventListener("click", () => answer(b.dataset.choice)));
document.addEventListener("keydown", (e) => {
  if ($("trial").hidden || e.repeat) return;
  const choice = { 1: "left", 2: "right", 3: "same" }[e.key];
  if (choice) answer(choice);
});
