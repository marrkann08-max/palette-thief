// Types for palette-thief/async (docs/palette-async.js): palette.js's functions as promises, run in a worker.
import type * as P from "./palette.js";

/** What a request is doing: queued, then running, then done (or failed, or aborted). */
export type Stage = "queued" | "running" | "done" | "failed" | "aborted";
export interface Progress { id: number; stage: Stage }

/** The optional last argument of every method. */
export interface Controls {
  /** Aborting rejects with an AbortError; a running request is stopped by restarting the worker. */
  signal?: AbortSignal;
  onProgress?: (progress: Progress) => void;
  /** Move the arguments' typed arrays to the worker instead of copying them (they become detached here). */
  transfer?: boolean;
  /** A new request with the same key aborts the one before it, so a late answer never replaces a newer one. */
  key?: string;
}

type Async<F extends (...args: any[]) => any> = F extends (...args: infer A) => infer R
  ? (...args: [...A, Controls?]) => Promise<R>
  : never;

export interface PaletteWorkerOptions {
  /** A worker script other than palette-worker-api.js (it must answer the same messages). */
  url?: string | URL;
}

/** How many arguments each method takes before the controls object. */
export const ARITY: Readonly<Record<string, number>>;

export class PaletteWorker {
  constructor(options?: PaletteWorkerOptions);
  /** Run a palette.js function by name. */
  call<K extends keyof typeof P>(fn: K, args?: unknown[], controls?: Controls): Promise<any>;
  /** Stop the worker and reject every request not yet answered; the next call starts a new worker. */
  terminate(): void;
  /** How many requests are running or waiting. */
  readonly pending: number;

  rgbToLab: Async<typeof P.rgbToLab>;
  labToRgb: Async<typeof P.labToRgb>;
  kmeans: Async<typeof P.kmeans>;
  samplePixels: Async<typeof P.samplePixels>;
  palette: Async<typeof P.palette>;
  chooseK: Async<typeof P.chooseK>;
  colourMask: Async<typeof P.colourMask>;
  posterise: Async<typeof P.posterise>;
  boxMean: Async<typeof P.boxMean>;
  transportPlan: Async<typeof P.transportPlan>;
  transfer: Async<typeof P.transfer>;
  exportPalette: Async<typeof P.exportPalette>;
  toAse: Async<typeof P.toAse>;
  harmonies: Async<typeof P.harmonies>;
  readable: Async<typeof P.readable>;
  contrastRatio: Async<typeof P.contrastRatio>;
  bestContrast: Async<typeof P.bestContrast>;
  setAcceleration: Async<typeof P.setAcceleration>;
  acceleration: Async<typeof P.acceleration>;
}

/** A new worker-backed palette.js. Call terminate() when done. */
export function createPaletteWorker(options?: PaletteWorkerOptions): PaletteWorker;
