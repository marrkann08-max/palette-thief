// Types for palette-thief (docs/palette.js). Images are Float64Array RGB triples in [0, 1], row by row.

export type RGB = [number, number, number] | number[];
export type Palette = { colours: number[][]; shares: number[] };
export type Format = "hex" | "css" | "scss" | "tailwind" | "json" | "gpl" | "svg" | "tokens";

/** sRGB (flat triples in [0, 1]) to CIELAB (D65). */
export function rgbToLab(rgb: Float64Array): Float64Array;
/** CIELAB to sRGB in [0, 1]. "map" brings colours a screen can't show into range keeping hue and lightness (CSS Color 4). */
export function labToRgb(lab: Float64Array, gamut?: "clip" | "map"): Float64Array;
/** A seeded random number generator returning numbers in [0, 1). */
export function rng(seed?: number): () => number;
/** k-means++ then Lloyd iterations on flat 3-D points; `fixed` centres (flat) stay put. */
export function kmeans(x: Float64Array, k: number, options?: { iters?: number; seed?: number; fixed?: Float64Array | null; restarts?: number | "auto" }):
  { centres: Float64Array; labels: Int32Array; inertia: number };
/** Up to n random pixels; with alpha, mostly transparent pixels are skipped. */
export function samplePixels(rgb: Float64Array, n?: number, seed?: number, alpha?: Float64Array | null): Float64Array;
/** Dominant colours, most common first. k may be "auto". Locked colours are kept exactly. */
export function palette(rgb: Float64Array, k?: number | "auto", seed?: number, alpha?: Float64Array | null, vivid?: number,
  locked?: number[][]): Palette;
/** How many colours a person would tell apart (as Python's choose_k). */
export function chooseK(rgb: Float64Array, seed?: number, alpha?: Float64Array | null): number;
/** 1 near `colour`, 0 more than tolerance + softness away (CIELAB distance), smooth between. One value per pixel. */
export function colourMask(rgb: Float64Array, colour: RGB, tolerance?: number, softness?: number): Float64Array;
/** Every pixel replaced by its nearest palette colour (measured in Lab). */
export function posterise(rgb: Float64Array, colours: number[][]): Float64Array;
/** Mean over a (2r+1)^2 window of an (h, w, ch) array. */
export function boxMean(a: Float64Array, h: number, w: number, ch: number, r: number): Float64Array;
/** Exact optimal transport plan (flat n x m) between weights a and b for a flat n x m cost. */
export function transportPlan(a: number[], b: number[], cost: Float64Array, options?: { method?: "exact" | "sinkhorn"; reg?: number }): Float64Array;
/** Repaint an (h, w) image in another picture's colours, keeping its shading. */
export function transfer(rgb: Float64Array, h: number, w: number, colours: number[][], options?: {
  smooth?: boolean; seed?: number; alpha?: Float64Array | null; strength?: number; shares?: number[] | null;
  match?: "transport" | "sinkhorn" | "rank"; lightness?: number; gamut?: "clip" | "map"; mask?: Float64Array | null;
}): Float64Array;

export const AA: number;
export const AA_LARGE: number;
export const AAA: number;
/** WCAG relative luminance. */
export function luminance(c: RGB): number;
/** WCAG contrast ratio, 1 to 21. */
export function contrastRatio(a: RGB, b: RGB): number;
/** Black or white, whichever reads better on `bg`. */
export function bestTextColour(bg: RGB): number[];
/** Each channel rounded to 8 bits, as exported (e.g. by toHex), back in [0, 1]. */
export function round8(c: RGB): number[];
/** The highest contrast any colour can reach on `bg` (black's or white's). */
export function bestContrast(bg: RGB): number;
/**
 * The colour nearest `colour`, changed only in OKLCh lightness, that reaches `ratio` on `bg` after rounding to
 * 8 bits. A colour that already passes is returned unchanged; a found one is returned rounded. If no colour can
 * reach `ratio`, returns black or white (whichever reads better), or with `strict` throws an Error.
 */
export function readable(colour: RGB, bg: RGB, ratio?: number, options?: { strict?: boolean }): number[];
export const HARMONIES: Record<string, number[]>;
/** The colour and its partners around the OKLCh hue circle, at the same lightness. */
export function harmonies(colour: RGB): Record<string, number[][]>;

/** "#rrggbb". */
export function toHex(c: RGB): string;
export const FORMATS: Record<Format, (colours: number[][], shares: number[], name: string) => string>;
/** The palette as text in one of FORMATS. */
export function exportPalette(colours: number[][], shares?: number[] | null, fmt?: Format, name?: string): string;
/** Adobe Swatch Exchange (.ase) bytes. */
export function toAse(colours: number[][], name?: string): Uint8Array;

/** Which engine does the heavy lifting: WebAssembly with SIMD where the runtime has it, else plain JavaScript. */
export type Acceleration = "wasm-simd" | "js";
/** The engine in use (compiling the WebAssembly kernels on first call). */
export function acceleration(): Acceleration;
/** Use WebAssembly where available (true, the default) or always plain JavaScript (false); returns acceleration(). */
export function setAcceleration(enabled: boolean): Acceleration;
