// Runs the heavy work off the page's main thread, so the page stays responsive.
// The page sends raw RGBA bytes; conversion to and from numbers happens here too.
import { colourMask, palette, posterise, transfer } from "./palette.js";

function unpack(bytes) {
  const n = bytes.length / 4, rgb = new Float64Array(3 * n), alpha = new Float64Array(n);
  let transparent = false;
  for (let i = 0, j = 0, p = 0; i < bytes.length; i += 4, j += 3, p++) {
    rgb[j] = bytes[i] / 255; rgb[j + 1] = bytes[i + 1] / 255; rgb[j + 2] = bytes[i + 2] / 255;
    alpha[p] = bytes[i + 3] / 255;
    if (bytes[i + 3] < 255) transparent = true;
  }
  return [rgb, transparent ? alpha : null];
}

function pack(rgb, bytesIn) {
  const out = new Uint8ClampedArray(bytesIn.length);
  for (let i = 0, j = 0; i < out.length; i += 4, j += 3) {
    out[i] = Math.round(rgb[j] * 255); out[i + 1] = Math.round(rgb[j + 1] * 255);
    out[i + 2] = Math.round(rgb[j + 2] * 255); out[i + 3] = bytesIn[i + 3];
  }
  return out;
}

const progress = (id, stage, value) => self.postMessage({ id, progress: { stage, value } });

/** Decode a picture and shrink it here, so a 48-megapixel photo never blocks the page. */
async function load({ blob, maxSide, previewSide }) {
  const full = await createImageBitmap(blob).catch(() => { throw new Error("That file couldn't be read as a picture."); });
  const fit = (side) => {
    const s = Math.min(1, side / Math.max(full.width, full.height));
    return [Math.max(1, Math.round(full.width * s)), Math.max(1, Math.round(full.height * s))];
  };
  const [w, h] = fit(maxSide), [pw, ph] = fit(previewSide);
  const draw = (cw, ch) => {
    const c = new OffscreenCanvas(cw, ch), ctx = c.getContext("2d");
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(full, 0, 0, cw, ch);
    return [c, ctx];
  };
  const [, ctx] = draw(w, h);
  const rgba = ctx.getImageData(0, 0, w, h).data;
  const preview = draw(pw, ph)[0].transferToImageBitmap();
  const original = [full.width, full.height];
  full.close();
  return { rgba: rgba.buffer, w, h, preview, original };
}

function paint(id, job, bytes) {
  progress(id, "Reading the pixels", 0.1);
  const [rgb, alpha] = unpack(bytes);
  progress(id, job.kind === "posterise" ? "Posterising" : "Matching and moving the colours", 0.25);
  const out = job.kind === "posterise"
    ? posterise(rgb, job.colours)
    : transfer(rgb, job.h, job.w, job.colours, {
      smooth: job.smooth, alpha, strength: job.strength, lightness: job.lightness, shares: job.shares, match: job.match,
      mask: job.pick ? colourMask(rgb, job.pick, job.tolerance) : null,
    });
  progress(id, "Finishing", 0.9);
  return pack(out, bytes);
}

/** Repaint the picture at export size: decode it again from the file, then paint. */
async function exportImage(id, job) {
  progress(id, "Decoding the original", 0.02);
  const pic = await load({ blob: job.blob, maxSide: job.maxSide, previewSide: 1 });
  pic.preview.close();
  const out = paint(id, { ...job, kind: job.paint, w: pic.w, h: pic.h }, new Uint8ClampedArray(pic.rgba));
  return { rgba: out.buffer, w: pic.w, h: pic.h };
}

async function handle({ id, job, rgba }) {
  if (job.kind === "load") {
    const r = await load(job);
    self.postMessage({ id, result: r }, [r.rgba, r.preview]);
  } else if (job.kind === "export") {
    const r = await exportImage(id, job);
    self.postMessage({ id, result: r }, [r.rgba]);
  } else if (job.kind === "palette") {
    const [rgb, alpha] = unpack(new Uint8ClampedArray(rgba));
    self.postMessage({ id, result: palette(rgb, job.k, 0, alpha, job.vivid || 0, job.locked || []) });
  } else {
    const packed = paint(id, job, new Uint8ClampedArray(rgba));
    self.postMessage({ id, result: packed.buffer }, [packed.buffer]);
  }
}

self.onmessage = async ({ data }) => {
  try {
    await handle(data);
  } catch (err) {
    const message = err instanceof RangeError && /memory|allocat|Array buffer|Invalid array length/i.test(err.message)
      ? "Not enough memory for a picture this large. Choose a smaller output size."
      : String((err && err.message) || err);
    self.postMessage({ id: data && data.id, error: message });
  }
};
// A message the worker can't read would otherwise leave the page waiting for an answer forever.
self.onmessageerror = () => self.postMessage({ fatal: "a message couldn't be read" });
