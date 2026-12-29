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
  full.close();
  return { rgba: rgba.buffer, w, h, preview };
}

self.onmessage = async ({ data }) => {
  const { id, job } = data;
  if (job.kind === "load") {
    try {
      const r = await load(job);
      self.postMessage({ id, result: r }, [r.rgba, r.preview]);
    } catch (err) {
      self.postMessage({ id, error: String(err.message || err) });
    }
    return;
  }
  try {
    const bytes = new Uint8ClampedArray(data.rgba);
    const [rgb, alpha] = unpack(bytes);
    if (job.kind === "palette") {
      self.postMessage({ id, result: palette(rgb, job.k, 0, alpha, job.vivid || 0, job.locked || []) });
    } else {
      const out = job.kind === "posterise"
        ? posterise(rgb, job.colours)
        : transfer(rgb, job.h, job.w, job.colours, {
          smooth: job.smooth, alpha, strength: job.strength, lightness: job.lightness, shares: job.shares, match: job.match,
          mask: job.pick ? colourMask(rgb, job.pick, job.tolerance) : null,
        });
      const packed = pack(out, bytes);
      self.postMessage({ id, result: packed.buffer }, [packed.buffer]);
    }
  } catch (err) {
    self.postMessage({ id, error: String(err.message || err) });
  }
};
