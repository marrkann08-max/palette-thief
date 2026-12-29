// Runs jobs on web workers, one worker per lane, one job at a time per lane.
//
// - A job given a `key` supersedes every older job with the same key: queued ones are dropped and a running one is
//   stopped by terminating its worker (a worker busy in a long synchronous loop can't be interrupted any other way).
//   Superseded and cancelled jobs reject with an AbortError.
// - If a worker crashes (an uncaught error, a script that fails to load, a message that can't be read), the job it
//   was running and everything queued on its lane reject with a clear error, and the next job gets a fresh worker.
// - Workers report progress as { id, progress: { stage, value } }; it is passed to the job's onProgress.
//
// No DOM here, so Node can test it with a stand-in Worker.

export class AbortError extends Error {
  constructor(message = "Cancelled.") { super(message); this.name = "AbortError"; }
}

export class WorkerError extends Error {
  constructor(message) { super(message); this.name = "WorkerError"; }
}

export class Pool {
  /** @param {() => Worker} spawn makes a new worker */
  constructor(spawn) {
    this.spawn = spawn;
    this.lanes = new Map();
    this.nextId = 0;
  }

  lane(name) {
    let lane = this.lanes.get(name);
    if (!lane) this.lanes.set(name, lane = { name, worker: null, queue: [], running: null });
    return lane;
  }

  /**
   * Run a job on a lane. rgba (a typed array) is copied and its copy transferred, so the caller keeps its pixels.
   * @returns {Promise<any>} the worker's result
   */
  run(laneName, job, { rgba = null, key = null, onProgress = null } = {}) {
    const lane = this.lane(laneName);
    if (key !== null) this.supersede(key);
    return new Promise((resolve, reject) => {
      lane.queue.push({ id: ++this.nextId, job, rgba: rgba && rgba.slice(), key, onProgress, resolve, reject });
      this.pump(lane);
    });
  }

  /** Stop every job with this key, queued or running, on any lane. */
  supersede(key, reason = "Superseded by a newer request.") {
    for (const lane of this.lanes.values()) {
      const dropped = lane.queue.filter((t) => t.key === key);
      lane.queue = lane.queue.filter((t) => t.key !== key);
      dropped.forEach((t) => t.reject(new AbortError(reason)));
      if (lane.running && lane.running.key === key) this.stop(lane, new AbortError(reason), false);
    }
  }

  /** Stop everything on these lanes (all lanes if none are named). */
  cancel(...names) {
    for (const lane of this.lanes.values()) {
      if (names.length && !names.includes(lane.name)) continue;
      const dropped = lane.queue;
      lane.queue = [];
      dropped.forEach((t) => t.reject(new AbortError()));
      if (lane.running) this.stop(lane, new AbortError(), false);
    }
  }

  /** Is anything running or waiting on these lanes? */
  busy(...names) {
    return [...this.lanes.values()].some((l) => (!names.length || names.includes(l.name)) && (l.running || l.queue.length));
  }

  /** Terminate the lane's worker, reject its running job (and, after a crash, its queue), and carry on. */
  stop(lane, err, dropQueue) {
    const running = lane.running;
    lane.running = null;
    if (lane.worker) { lane.worker.terminate(); lane.worker = null; }
    if (running) running.reject(err);
    if (dropQueue) {
      const dropped = lane.queue;
      lane.queue = [];
      dropped.forEach((t) => t.reject(err));
    }
    this.pump(lane);
  }

  worker(lane) {
    if (lane.worker) return lane.worker;
    const w = this.spawn();
    const crash = (detail) => {
      if (lane.worker !== w) return;   // an old worker we've already let go
      this.stop(lane, new WorkerError(`The image worker stopped unexpectedly${detail ? ` (${detail})` : ""}. Try again.`), true);
    };
    w.onmessage = ({ data }) => {
      const t = lane.running;
      if (lane.worker !== w || !t) return;
      if (data && data.fatal) { crash(data.fatal); return; }
      if (!data || data.id !== t.id) return;
      if (data.progress) { t.onProgress?.(data.progress); return; }
      lane.running = null;
      if (data.error) t.reject(new Error(data.error)); else t.resolve(data.result);
      this.pump(lane);
    };
    w.onerror = (e) => { e.preventDefault?.(); crash(e.message || "it couldn't start or hit an error"); };
    w.onmessageerror = () => crash("a message couldn't be read");
    return lane.worker = w;
  }

  pump(lane) {
    if (lane.running || !lane.queue.length) return;
    const t = lane.running = lane.queue.shift();
    let w;
    try {
      w = this.worker(lane);
      const buf = t.rgba && t.rgba.buffer;
      t.rgba = null;   // transferred: the worker owns it now
      w.postMessage({ id: t.id, job: t.job, rgba: buf }, buf ? [buf] : []);
    } catch (err) {
      lane.running = null;
      if (lane.worker) { lane.worker.terminate(); lane.worker = null; }
      t.reject(err instanceof Error ? err : new WorkerError(String(err)));
      this.pump(lane);
    }
  }
}

/** Generation counters: `const fresh = latest.claim("palette")` ... later `if (!fresh()) return;`. */
export class Latest {
  constructor() { this.gen = new Map(); }
  claim(key) {
    const g = (this.gen.get(key) || 0) + 1;
    this.gen.set(key, g);
    return () => this.gen.get(key) === g;
  }
}
