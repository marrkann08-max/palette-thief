// Runs the heavy work off the page's main thread, so the page stays responsive.
import { palette, posterise, transfer } from "./palette.js";

self.onmessage = ({ data }) => {
  const { id, job } = data;
  try {
    const rgb = new Float64Array(data.rgb), alpha = job.alpha || null;
    if (job.kind === "palette") {
      self.postMessage({ id, result: palette(rgb, job.k, 0, alpha) });
    } else {
      const out = job.kind === "posterise"
        ? posterise(rgb, job.colours)
        : transfer(rgb, job.h, job.w, job.colours, { smooth: job.smooth, alpha, strength: job.strength });
      self.postMessage({ id, result: out.buffer }, [out.buffer]);
    }
  } catch (err) {
    self.postMessage({ id, error: String(err.message || err) });
  }
};
